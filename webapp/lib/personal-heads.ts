/**
 * Personal heads from MRI (plan 0005 slice 14, decisions P1–P3, J1–J4, M1, U1, L1): a subject's own head package, built
 * on this Mac from an uploaded T1 (T2 optional) into the workspace's `heads/personal-<12 hex>/` folder by the service
 * (`/api/personal-heads`, src/eeglayoutlab/server/personal_heads.py). This module reads what the service answers and
 * says how the interface shows it. Pure: no React, no fetch.
 *
 * A ready personal head is evaluated like any other head (`head_id` in a design evaluation, or a case of a `heads`
 * study). Its label is display-only and lives in the workspace (L1): no request, record, export or delivery carries
 * it, so the study options and the study detail show it only beside the id the requests name.
 */
import type { HeadMeasurements } from './nearest-heads.ts';

/** The one test for "personal" (spec C1a), the service's `PERSONAL_HEAD_ID`, fullmatched. */
export const PERSONAL_HEAD_ID = /^personal-[0-9a-f]{12}$/;
export const isPersonalHeadId = (value: unknown): value is string => typeof value === 'string' && PERSONAL_HEAD_ID.test(value);
export const PERSONAL_HEADS_SCHEMA = 'eeglayoutlab-personal-heads/1';

export const PERSONAL_HEAD_STATUSES = ['draft', 'running', 'cancelling', 'failed', 'cancelled', 'ready'] as const;
/** A record's status, or `unreadable` for a folder whose record fails validation (listed so that it can be deleted). */
export type PersonalHeadStatus = (typeof PERSONAL_HEAD_STATUSES)[number] | 'unreadable';
export type ScanRole = 't1' | 't2';
export const SCAN_ROLES: readonly ScanRole[] = ['t1', 't2'];
export const BUILD_STAGES = ['check', 'charm', 'package', 'table', 'verify'] as const;
export type BuildStage = (typeof BUILD_STAGES)[number];
/** The weight of each stage in the build's progress (spec C7b). */
export const STAGE_WEIGHTS: Record<BuildStage, number> = { check: 0.01, charm: 0.82, package: 0.07, table: 0.09, verify: 0.01 };
/** The longest label the service accepts (S11). */
export const PERSONAL_HEAD_LABEL_LIMIT = 80;
/** Polling while a build runs or is being cancelled. */
export const PERSONAL_HEAD_POLL_MS = 2000;

/** A stored scan: the uploaded bytes' digest and the header the upload check read. `name` is the uploaded file's name. */
export type PersonalScan = {
  file: string;
  name: string;
  bytes: number | null;
  sha256: string;
  format: string;
  gzip: boolean;
  shape: number[];
  voxel_mm: number[];
  datatype: string;
};
export type StageTiming = { seconds: number | null; finished_at: string | null };
export type PersonalBuild = {
  attempt: number | null;
  stage: string | null;
  step: string | null;
  /** The table step's solved nodes over all shards. */
  step_detail: { completed: number; total: number } | null;
  stage_progress: number | null;
  progress: number | null;
  started_at: string | null;
  stage_started_at: string | null;
  forceqform: boolean | null;
  stages: Record<string, StageTiming>;
};
export type PersonalHeadError = { stage: string | null; code: string | null; message: string; detail: string | null; log: string | null };
export type PersonalPackage = {
  package_sha256: string | null;
  table_id: string | null;
  gauge_node_one_based: number | null;
  eligible_vertices: number | null;
  vertices: number | null;
  table_rows: number | null;
  source_qa_fallback_max_mm: number | null;
  reference_projection_max_mm: number | null;
  reference_minimum_spacing_mm: number | null;
  same_subject_as_ernie: boolean | null;
  charm_forceqform: boolean | null;
  simnibs: string | null;
};
/** A personal head as the service shows it: its record without `revision` and `build.process` (spec C8). */
export type PersonalHeadView = {
  id: string;
  label: string;
  status: PersonalHeadStatus;
  created_at: string | null;
  updated_at: string | null;
  finished_at: string | null;
  scans: Record<ScanRole, PersonalScan | null>;
  build: PersonalBuild | null;
  error: PersonalHeadError | null;
  package: PersonalPackage | null;
  measurements: HeadMeasurements | null;
  disk_bytes: number | null;
};
/** One build requirement (spec C5): `value` is GiB for memory and disk; `message` is the refusal when not `ok`. */
export type RequirementRow = { id: string; ok: boolean; value: number | null; message: string | null };
export type PersonalHeadsListing = {
  schema: typeof PERSONAL_HEADS_SCHEMA;
  requirements: RequirementRow[];
  /** The head being built or cancelled in this workspace, if any. */
  active: string | null;
  /** Newest first. */
  heads: PersonalHeadView[];
};

const isObject = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value);
const text = (value: unknown) => (typeof value === 'string' ? value : null);
const finite = (value: unknown) => (typeof value === 'number' && Number.isFinite(value) ? value : null);
const flag = (value: unknown) => (typeof value === 'boolean' ? value : null);
const numbers = (value: unknown) => (Array.isArray(value) && value.every((item) => finite(item) !== null) ? (value as number[]) : []);

function scan(value: unknown): PersonalScan | null {
  if (!isObject(value) || typeof value.file !== 'string' || typeof value.sha256 !== 'string') return null;
  return {
    file: value.file, name: text(value.name) ?? value.file, bytes: finite(value.bytes), sha256: value.sha256,
    format: text(value.format) ?? '', gzip: value.gzip === true, shape: numbers(value.shape), voxel_mm: numbers(value.voxel_mm),
    datatype: text(value.datatype) ?? (finite(value.datatype) !== null ? String(value.datatype) : ''),
  };
}
function build(value: unknown): PersonalBuild | null {
  if (!isObject(value)) return null;
  const detail = isObject(value.step_detail) && finite(value.step_detail.completed) !== null && finite(value.step_detail.total) !== null
    ? { completed: value.step_detail.completed as number, total: value.step_detail.total as number } : null;
  const stages: Record<string, StageTiming> = {};
  if (isObject(value.stages)) for (const [name, timing] of Object.entries(value.stages))
    if (isObject(timing)) stages[name] = { seconds: finite(timing.seconds), finished_at: text(timing.finished_at) };
  return {
    attempt: finite(value.attempt), stage: text(value.stage), step: text(value.step), step_detail: detail, stage_progress: finite(value.stage_progress),
    progress: finite(value.progress), started_at: text(value.started_at), stage_started_at: text(value.stage_started_at), forceqform: flag(value.forceqform), stages,
  };
}
function failure(value: unknown): PersonalHeadError | null {
  if (!isObject(value) || typeof value.message !== 'string') return null;
  return { stage: text(value.stage), code: text(value.code), message: value.message, detail: text(value.detail), log: text(value.log) };
}
function headPackage(value: unknown): PersonalPackage | null {
  if (!isObject(value)) return null;
  return {
    package_sha256: text(value.package_sha256), table_id: text(value.table_id), gauge_node_one_based: finite(value.gauge_node_one_based),
    eligible_vertices: finite(value.eligible_vertices), vertices: finite(value.vertices), table_rows: finite(value.table_rows),
    source_qa_fallback_max_mm: finite(value.source_qa_fallback_max_mm), reference_projection_max_mm: finite(value.reference_projection_max_mm),
    reference_minimum_spacing_mm: finite(value.reference_minimum_spacing_mm), same_subject_as_ernie: flag(value.same_subject_as_ernie),
    charm_forceqform: flag(value.charm_forceqform), simnibs: text(value.simnibs),
  };
}
function measurements(value: unknown): HeadMeasurements | null {
  if (!isObject(value)) return null;
  const { circumference_mm, cephalic_index, length_mm, breadth_mm } = value;
  const all = [circumference_mm, cephalic_index, length_mm, breadth_mm];
  return all.every((item) => finite(item) !== null && (item as number) > 0)
    ? { circumference_mm: circumference_mm as number, cephalic_index: cephalic_index as number, length_mm: length_mm as number, breadth_mm: breadth_mm as number }
    : null;
}
const unreadable = (id: string, label: string): PersonalHeadView => ({
  id, label, status: 'unreadable', created_at: null, updated_at: null, finished_at: null, scans: { t1: null, t2: null },
  build: null, error: null, package: null, measurements: null, disk_bytes: null,
});

/**
 * A head of the service's answer, or null when it names no personal head id. A row with an id whose status is not one
 * of the record's, or that has no label, is shown as unreadable (the service lists a damaged record that way too).
 */
export function parsePersonalHead(value: unknown, expectedId?: string): PersonalHeadView | null {
  if (!isObject(value) || !isPersonalHeadId(value.id) || (expectedId !== undefined && value.id !== expectedId)) return null;
  const label = text(value.label) ?? '';
  const status = (PERSONAL_HEAD_STATUSES as readonly string[]).includes(value.status as string) ? (value.status as PersonalHeadStatus) : null;
  if (!status || !label) return unreadable(value.id, label);
  const scans = isObject(value.scans) ? value.scans : {};
  return {
    id: value.id, label, status, created_at: text(value.created_at), updated_at: text(value.updated_at), finished_at: text(value.finished_at),
    scans: { t1: scan(scans.t1), t2: scan(scans.t2) }, build: build(value.build), error: failure(value.error), package: headPackage(value.package),
    measurements: measurements(value.measurements), disk_bytes: finite(value.disk_bytes),
  };
}

function requirement(value: unknown): RequirementRow | null {
  if (!isObject(value) || typeof value.id !== 'string' || !value.id || typeof value.ok !== 'boolean') return null;
  return { id: value.id, ok: value.ok, value: finite(value.value), message: text(value.message) || null };
}

/**
 * `GET /api/personal-heads`, or null when it is not one: another schema, requirements that are not rows, an active id
 * that is no personal id, or a head row without a personal id.
 */
export function parsePersonalHeads(data: unknown): PersonalHeadsListing | null {
  if (!isObject(data) || data.schema !== PERSONAL_HEADS_SCHEMA || !Array.isArray(data.requirements) || !Array.isArray(data.heads)) return null;
  if (data.active !== null && data.active !== undefined && !isPersonalHeadId(data.active)) return null;
  const requirements: RequirementRow[] = [];
  for (const row of data.requirements) {
    const parsed = requirement(row);
    if (!parsed) return null;
    requirements.push(parsed);
  }
  const heads: PersonalHeadView[] = [];
  for (const row of data.heads) {
    const parsed = parsePersonalHead(row);
    if (!parsed) return null;
    heads.push(parsed);
  }
  return { schema: PERSONAL_HEADS_SCHEMA, requirements, active: (data.active as string | null | undefined) ?? null, heads };
}

// --- Head lists of evaluations and studies --------------------------------------------------------------------------

/** A head a study case may name: a package of the scientific root (`/api/design-evaluation/heads`) or a ready personal head. */
export type HeadListEntry = { head_id: string; dataset: string; subject: string; personal?: true; label?: string };
const byCreation = (a: PersonalHeadView, b: PersonalHeadView) =>
  (a.created_at ?? '').localeCompare(b.created_at ?? '') || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

/** The ready personal heads, oldest first, as head-list entries with their label. */
export function readyHeadEntries(heads: readonly PersonalHeadView[]): HeadListEntry[] {
  return heads.filter((head) => head.status === 'ready').sort(byCreation)
    .map((head) => ({ head_id: head.id, dataset: '', subject: '', personal: true as const, label: head.label }));
}

/** The packages first, in the service's order, then the ready personal heads, oldest first; each id once. */
export function mergeHeadLists(packages: readonly { head_id: string; dataset: string; subject: string }[], personal: readonly PersonalHeadView[]): HeadListEntry[] {
  const seen = new Set<string>(), merged: HeadListEntry[] = [];
  for (const entry of [...packages, ...readyHeadEntries(personal)]) {
    if (!entry.head_id || seen.has(entry.head_id)) continue;
    seen.add(entry.head_id);
    merged.push(entry);
  }
  return merged;
}

/** The tag after a personal head's label in a head option. */
export const PERSONAL_HEAD_TAG = '个人头模';
/**
 * A head option's text: `label · 个人头模` for a personal head (the label is the user's own text, never translated),
 * else the package's `head_id · dataset` as before.
 */
export function headOptionText(entry: HeadListEntry, tx: (value: string) => string): string {
  if (entry.personal) return `${entry.label || entry.head_id} · ${tx(PERSONAL_HEAD_TAG)}`;
  return entry.dataset ? `${entry.head_id} · ${entry.dataset}` : entry.head_id;
}
/** The labels of the listed personal heads by id, for the study detail; a damaged record has none. */
export function personalHeadLabels(heads: readonly PersonalHeadView[]): Map<string, string> {
  return new Map(heads.filter((head) => head.status !== 'unreadable' && head.label).map((head) => [head.id, head.label]));
}

// --- Labels ---------------------------------------------------------------------------------------------------------

export const STATUS_LABELS: Record<PersonalHeadStatus, string> = {
  draft: '草稿', running: '构建中', cancelling: '正在取消', failed: '失败', cancelled: '已取消', ready: '可用', unreadable: '记录损坏',
};
export const statusLabel = (status: PersonalHeadStatus) => STATUS_LABELS[status];
/** The build stages' names; the service sends the same Chinese names inside its F7 message. */
export const STAGE_LABELS: Record<BuildStage, string> = {
  check: '检查影像', charm: 'charm 分割与网格', package: '头模包', table: '头皮节点表', verify: '核对',
};
/** A stage's name, or the stage id as given when it is unknown; null without a stage. */
export function stageLabel(stage: string | null | undefined): string | null {
  if (!stage) return null;
  return (STAGE_LABELS as Record<string, string>)[stage] ?? stage;
}
/** The steps within the charm and package stages (charm.log markers and the builder's emits). */
export const STEP_LABELS: Record<string, string> = {
  registration: '配准', segmentation: '分割', surfaces: '皮层表面', mesh: '网格', mesh_postprocess: '网格后处理',
  scalp: '头皮', admissibility: '可放置区域', sources: '皮层源点', source_qa: '源点检查', mapping: '参考布局映射',
};
export const nodesLabel = (completed: number, total: number) => `求解节点 ${completed}/${total}`;
export const sourcesLabel = (completed: number, total: number) => `求解源点 ${completed}/${total}`;
/**
 * The step now running, or null: the table's `source_solves` (one solve per cortical source, how the service builds
 * the table) or `nodes` (a node-load build) with its solved and total count, a package emit's stage (`…_start` names
 * the stage it starts), else a step id that has no name is left out.
 */
export function stepLabel(build: Pick<PersonalBuild, 'step' | 'step_detail'> | null | undefined): string | null {
  const step = build?.step;
  if (!step) return null;
  if (step === 'source_solves') return build.step_detail ? sourcesLabel(build.step_detail.completed, build.step_detail.total) : null;
  if (step === 'nodes') return build.step_detail ? nodesLabel(build.step_detail.completed, build.step_detail.total) : null;
  return STEP_LABELS[step] ?? STEP_LABELS[step.replace(/_start$/, '')] ?? null;
}
/** The build's progress in whole percent (0–100), 100 for a ready head, null without a build. */
export function progressPercent(head: Pick<PersonalHeadView, 'status' | 'build'>): number | null {
  if (head.status === 'ready') return 100;
  const progress = head.build?.progress;
  if (typeof progress !== 'number' || !Number.isFinite(progress)) return head.build ? 0 : null;
  return Math.max(0, Math.min(100, Math.floor(progress * 100)));
}
/** Elapsed time as h:mm:ss from an ISO time to `now` (ms); '—' when the start is unknown. */
export function elapsedText(startedAt: string | null | undefined, now: number): string {
  const start = startedAt ? Date.parse(startedAt) : Number.NaN;
  if (!Number.isFinite(start)) return '—';
  const seconds = Math.max(0, Math.floor((now - start) / 1000));
  const pad = (value: number) => String(value).padStart(2, '0');
  return `${Math.floor(seconds / 3600)}:${pad(Math.floor(seconds / 60) % 60)}:${pad(seconds % 60)}`;
}
/** Bytes as GiB (or MiB below one GiB), binary units. */
export function formatBytes(bytes: number | null | undefined): string {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '—';
  return bytes >= 2 ** 30 ? `${(bytes / 2 ** 30).toFixed(2)} GiB` : `${(bytes / 2 ** 20).toFixed(1)} MiB`;
}
/** A scan's header in one line: voxels, voxel size and data type. */
export function scanSummary(scan: PersonalScan): string {
  const shape = scan.shape.length ? scan.shape.join('×') : '—';
  const voxels = scan.voxel_mm.length ? `${scan.voxel_mm.map((value) => Number(value.toFixed(4))).join('×')} mm` : '—';
  return [shape, voxels, scan.datatype].filter(Boolean).join(' · ');
}

// --- Requirements ---------------------------------------------------------------------------------------------------

export const MEMORY_REQUIRED_GIB = 48;
export const DISK_REQUIRED_GIB = 6;
const REQUIREMENT_LABELS: Record<string, string> = {
  platform: 'macOS', rosetta: 'Rosetta 2', runtime: 'SimNIBS 4.6.0 运行环境', ernie: 'Ernie 的 MNI 变换', paths: '路径不含空格',
};
const gib = (value: number | null) => (value === null ? '—' : value.toFixed(1));
export const memoryRequirementLabel = (value: number | null) => `可用内存 ${gib(value)} GiB（需要 ≥ ${MEMORY_REQUIRED_GIB} GiB）`;
export const diskRequirementLabel = (value: number | null) => `磁盘剩余 ${gib(value)} GiB（需要 ≥ ${DISK_REQUIRED_GIB} GiB）`;
/** A requirement's untranslated label: its name, with the measured value for memory and disk; another row is named by its message or id. */
export function requirementLabel(row: RequirementRow): string {
  if (row.id === 'memory') return memoryRequirementLabel(row.value);
  if (row.id === 'disk') return diskRequirementLabel(row.value);
  return REQUIREMENT_LABELS[row.id] ?? row.message ?? row.id;
}
export type RequirementView = { id: string; ok: boolean; label: string; message: string | null };
/** The rows as the section shows them, translated with `tx`: the name (with the value) and, when failing, the refusal. */
export function requirementRows(requirements: readonly RequirementRow[], tx: (value: string) => string): RequirementView[] {
  return requirements.map((row) => {
    const label = requirementLabel(row);
    return { id: row.id, ok: row.ok, label: tx(label), message: !row.ok && row.message && row.message !== label ? tx(row.message) : null };
  });
}
/** The first failing requirement's refusal (as the service gives it when a build or resume starts), or null. */
export function requirementRefusal(requirements: readonly RequirementRow[]): string | null {
  const failing = requirements.find((row) => !row.ok);
  return failing ? failing.message ?? requirementLabel(failing) : null;
}

/** The service's refusals that the section shows before it asks (spec C11a S1, S10). */
export const ANOTHER_BUILD = '另一个个人头模正在构建；请等待它完成或取消后再开始';
export const T1_MISSING = '请先上传 T1 影像';
/** Why a draft cannot be built now, or null: no T1, another head being built, or a failing requirement. */
export function buildRefusal(head: PersonalHeadView, listing: Pick<PersonalHeadsListing, 'requirements' | 'active'>): string | null {
  if (head.status !== 'draft') return null;
  if (!head.scans.t1) return T1_MISSING;
  if (listing.active && listing.active !== head.id) return ANOTHER_BUILD;
  return requirementRefusal(listing.requirements);
}
/** Why a failed or cancelled build cannot be resumed now, or null. */
export function resumeRefusal(head: PersonalHeadView, listing: Pick<PersonalHeadsListing, 'requirements' | 'active'>): string | null {
  if (head.status !== 'failed' && head.status !== 'cancelled') return null;
  if (listing.active && listing.active !== head.id) return ANOTHER_BUILD;
  return requirementRefusal(listing.requirements);
}

/**
 * Which end of a build a log tail belongs to: the attempt, its end time and the failed step's log. A tail read for
 * another end (an earlier failure, before a resume) is not shown and is read again.
 */
export function failureKey(head: Pick<PersonalHeadView, 'status' | 'build' | 'finished_at' | 'error'>): string {
  return JSON.stringify([head.status, head.build?.attempt ?? null, head.finished_at, head.error?.code ?? null, head.error?.log ?? null]);
}

export const isBuilding = (status: PersonalHeadStatus) => status === 'running' || status === 'cancelling';
/** Poll every 2 s while any head is being built or cancelled; otherwise not at all (null). */
export function pollInterval(heads: readonly Pick<PersonalHeadView, 'status'>[]): number | null {
  return heads.some((head) => isBuilding(head.status)) ? PERSONAL_HEAD_POLL_MS : null;
}
/** A label as the service takes it (S11): trimmed, 1–80 characters, no control characters. */
export function validLabel(value: string): string | null {
  const label = value.trim();
  // eslint-disable-next-line no-control-regex
  return label && Array.from(label).length <= PERSONAL_HEAD_LABEL_LIMIT && !/[\u0000-\u001f\u007f-\u009f]/.test(label) ? label : null;
}
