/**
 * The sweep endpoints (plan 0005 slice 11): `/api/radius-sweeps`. Reads and writes go through the task client; every
 * write carries the session token, and no write is retried (an unknown outcome is recovered by reading the list).
 */
import { ApiError, apiJson, sessionToken } from './task-client.ts';
import { isSweepList, isSweepPreview, isSweepView, SWEEP_ID, type SweepInput, type SweepListEntry, type SweepPreview, type SweepView } from '../lib/sweeps.ts';

export const SWEEP_BASE = '/api/radius-sweeps';
export const SWEEP_ID_INVALID = '扫描编号无效';
const path = (id: string) => {
  if (!SWEEP_ID.test(id)) throw new ApiError(SWEEP_ID_INVALID, 400);
  return `${SWEEP_BASE}/${id}`;
};

async function write(url: string, method: 'POST' | 'DELETE', body: unknown, signal: AbortSignal | undefined, errorMessage: string) {
  const token = await sessionToken(signal);
  return apiJson<unknown>(url, {
    method, token, signal, errorMessage,
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
}
function sweepOf(data: unknown, id?: string): SweepView {
  const sweep = (data as { sweep?: unknown } | null)?.sweep;
  if (!isSweepView(sweep, id)) throw new ApiError('扫描记录格式无效', 502);
  return sweep;
}

export async function listSweeps(signal?: AbortSignal): Promise<SweepListEntry[]> {
  const data = await apiJson<unknown>(SWEEP_BASE, { signal, errorMessage: '扫描列表无法读取' });
  if (!isSweepList(data)) throw new ApiError('扫描列表无法读取', 502);
  return data.sweeps;
}
export async function readSweep(id: string, signal?: AbortSignal): Promise<SweepView> {
  return sweepOf(await apiJson<unknown>(path(id), { signal, errorMessage: '扫描无法读取' }), id);
}
/** The runs a sweep would have, with their keys, capacity and whether a result is stored; nothing is written. */
export async function previewSweep(input: SweepInput, signal?: AbortSignal): Promise<SweepPreview> {
  const data = await write(`${SWEEP_BASE}/preview`, 'POST', input, signal, '扫描预览无法读取');
  const preview = (data as { preview?: unknown } | null)?.preview;
  if (!isSweepPreview(preview)) throw new ApiError('扫描预览无法读取', 502);
  return preview;
}
/** A new sweep, which starts at once (one at a time per workspace). */
export async function createSweep(input: SweepInput, signal?: AbortSignal): Promise<SweepView> {
  return sweepOf(await write(SWEEP_BASE, 'POST', input, signal, '扫描无法创建'));
}
export async function cancelSweep(id: string, signal?: AbortSignal): Promise<SweepView> {
  return sweepOf(await write(`${path(id)}/cancel`, 'POST', {}, signal, '扫描无法取消'), id);
}
export async function resumeSweep(id: string, signal?: AbortSignal): Promise<SweepView> {
  return sweepOf(await write(`${path(id)}/resume`, 'POST', {}, signal, '扫描无法继续'), id);
}
/** Deletes the sweep's record; the results it computed stay in the library. */
export async function deleteSweep(id: string, signal?: AbortSignal): Promise<string> {
  const data = await write(path(id), 'DELETE', undefined, signal, '扫描无法删除');
  if ((data as { deleted?: unknown } | null)?.deleted !== id) throw new ApiError('扫描无法删除', 502);
  return id;
}
