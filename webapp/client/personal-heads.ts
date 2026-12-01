/**
 * The personal-head endpoints (plan 0005 slice 14): `/api/personal-heads`. Reads and writes go through the task
 * client; every write carries the session token (`X-EEG-Compute-Token`), and no write is retried (an unknown outcome is
 * recovered by reading the list again). A scan is uploaded as the file's raw bytes; the service stores them in the
 * workspace and never reads a path of this Mac.
 */
import { ApiError, apiJson, sessionToken } from './task-client.ts';
import {
  isPersonalHeadId, parsePersonalHead, parsePersonalHeads, type PersonalHeadsListing, type PersonalHeadView, type ScanRole,
} from '../lib/personal-heads.ts';

export const PERSONAL_HEADS_BASE = '/api/personal-heads';
export const PERSONAL_HEAD_ID_INVALID = '个人头模编号无效';
export const PERSONAL_HEADS_UNREADABLE = '个人头模列表读取失败';
export const PERSONAL_HEAD_UNREADABLE = '个人头模无法读取';
export const PERSONAL_HEAD_FORMAT_INVALID = '个人头模记录格式无效';
export const PERSONAL_HEAD_WRITE_FAILED = '个人头模操作失败';
export const SCAN_UPLOAD_FAILED = '影像上传失败';
/** A local upload of up to 1 GiB, checked by the service (decompressed once) before it answers. */
export const SCAN_UPLOAD_TIMEOUT_MS = 10 * 60 * 1000;

const path = (id: string) => {
  if (!isPersonalHeadId(id)) throw new ApiError(PERSONAL_HEAD_ID_INVALID, 400);
  return `${PERSONAL_HEADS_BASE}/${id}`;
};
function headOf(data: unknown, id?: string): PersonalHeadView {
  const head = parsePersonalHead((data as { head?: unknown } | null)?.head, id);
  if (!head) throw new ApiError(PERSONAL_HEAD_FORMAT_INVALID, 502);
  return head;
}
async function write(url: string, method: 'POST' | 'PATCH' | 'DELETE', body: unknown, signal?: AbortSignal) {
  const token = await sessionToken(signal);
  return apiJson<unknown>(url, {
    method, token, signal, errorMessage: PERSONAL_HEAD_WRITE_FAILED,
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
}

/** The requirements of a build on this Mac, the head being built, and every head of the workspace, newest first. */
export async function listPersonalHeads(signal?: AbortSignal): Promise<PersonalHeadsListing> {
  const listing = parsePersonalHeads(await apiJson<unknown>(PERSONAL_HEADS_BASE, { signal, errorMessage: PERSONAL_HEADS_UNREADABLE }));
  if (!listing) throw new ApiError(PERSONAL_HEADS_UNREADABLE, 502);
  return listing;
}
/** One head and the end of its last step's log (English, at most 40 lines), read on demand. */
export async function readPersonalHead(id: string, signal?: AbortSignal): Promise<{ head: PersonalHeadView; log_tail: string | null }> {
  const data = await apiJson<unknown>(path(id), { signal, errorMessage: PERSONAL_HEAD_UNREADABLE });
  const tail = (data as { log_tail?: unknown } | null)?.log_tail;
  return { head: headOf(data, id), log_tail: typeof tail === 'string' ? tail : null };
}
/** A new draft head with this label (kept in the workspace only). */
export async function createPersonalHead(label: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(PERSONAL_HEADS_BASE, 'POST', { label }, signal));
}
export async function renamePersonalHead(id: string, label: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(path(id), 'PATCH', { label }, signal), id);
}
/**
 * Uploads a scan of a draft as its raw bytes (`application/octet-stream`; the browser sets `Content-Length`), with
 * the file's name, percent-encoded, in `X-EEG-File-Name`. A scan of the same role is replaced.
 */
export async function uploadScan(id: string, role: ScanRole, file: Blob & { name: string }, signal?: AbortSignal): Promise<PersonalHeadView> {
  if (role !== 't1' && role !== 't2') throw new ApiError(SCAN_UPLOAD_FAILED, 400);
  const url = `${path(id)}/scans/${role}`;
  const token = await sessionToken(signal);
  return headOf(await apiJson<unknown>(url, {
    method: 'PUT', token, signal, errorMessage: SCAN_UPLOAD_FAILED, timeoutMs: SCAN_UPLOAD_TIMEOUT_MS,
    headers: { 'Content-Type': 'application/octet-stream', 'X-EEG-File-Name': encodeURIComponent(file.name) },
    body: file,
  }), id);
}
export async function removeT2(id: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(`${path(id)}/scans/t2`, 'DELETE', undefined, signal), id);
}
/** Starts the build of a draft with a T1 (one at a time per workspace and per Mac). */
export async function buildPersonalHead(id: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(`${path(id)}/build`, 'POST', {}, signal), id);
}
export async function cancelPersonalHead(id: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(`${path(id)}/cancel`, 'POST', {}, signal), id);
}
/** Resumes a failed or cancelled build from the files it kept. */
export async function resumePersonalHead(id: string, signal?: AbortSignal): Promise<PersonalHeadView> {
  return headOf(await write(`${path(id)}/resume`, 'POST', {}, signal), id);
}
/** Deletes the head and every file of it; evaluation records in the result library stay. */
export async function deletePersonalHead(id: string, signal?: AbortSignal): Promise<string> {
  const data = await write(path(id), 'DELETE', undefined, signal);
  if ((data as { deleted?: unknown } | null)?.deleted !== id) throw new ApiError(PERSONAL_HEAD_WRITE_FAILED, 502);
  return id;
}
