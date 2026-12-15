/**
 * The coordinate-format routes (plan 0006, slice 10): `POST /api/coordinates/read` and `/api/coordinates/export`, with
 * the session token (`X-EEG-Compute-Token`), through the task client. Neither is retried: a conversion that did not
 * answer is asked for again by the person. The service admits one at a time through the evaluation slot and answers
 * `409` while it is busy; its message is the error's.
 */
import { ApiError, apiJson, sessionToken } from './task-client.ts';
import {
  FORMAT_EXPORT_PATH, FORMAT_READ_PATH, FORMAT_TIMEOUT_MS, exportBody, readBody, writerFiles, type FormatInputFile, type WrittenFile,
} from '../lib/coordinate-plugins.ts';

export const FORMAT_READ_FAILED = '格式插件读取失败';
export const FORMAT_EXPORT_FAILED = '格式插件导出失败';
export const FORMAT_ANSWER_INVALID = '格式插件的答复无效';

async function post(url: string, body: unknown, errorMessage: string, signal?: AbortSignal): Promise<unknown> {
  const token = await sessionToken(signal);
  return apiJson<unknown>(url, {
    method: 'POST', token, signal, errorMessage, timeoutMs: FORMAT_TIMEOUT_MS,
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  });
}

/** The design `reader` reads from `files` (its `source_metadata` an `electrode-coordinate-source/4`), unchecked: the
 * page checks it as every import (`validateDesign`). */
export async function readWithFormat(reader: string, options: Readonly<Record<string, unknown>>, files: readonly FormatInputFile[],
  regionCount: number | undefined, signal?: AbortSignal): Promise<unknown> {
  const answer = await post(FORMAT_READ_PATH, readBody(reader, options, files, regionCount), FORMAT_READ_FAILED, signal);
  const design = (answer as { design?: unknown } | null)?.design;
  if (typeof design !== 'object' || design === null) throw new ApiError(FORMAT_ANSWER_INVALID, 502);
  return design;
}

/** The files `writer` writes of `design`, checked again before any is offered. */
export async function exportWithFormat(writer: string, options: Readonly<Record<string, unknown>>, design: unknown,
  signal?: AbortSignal): Promise<WrittenFile[]> {
  const checked = writerFiles(await post(FORMAT_EXPORT_PATH, exportBody(writer, options, design), FORMAT_EXPORT_FAILED, signal));
  if (!checked.ok) throw new ApiError(checked.message, 502);
  return checked.files;
}
