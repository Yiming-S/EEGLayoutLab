import { ApiError, apiFailure, apiFetch, apiJson, serviceUnreachable, sessionToken, type ApiOptions } from './task-client.ts';

/**
 * Research projects of the open workspace (`W/projects`). The local user owns every project: requests carry the
 * session cookie and, for writes, the CSRF token, and no project credential.
 */
export type ProjectEntryKind = 'layout' | 'editor' | 'source';
export type ProjectEntry = {
  id: string; kind: ProjectEntryKind; title: string; notes: string; record_id: string;
  annotation_id?: string;
  created_at: string; snapshot_sha256: string;
  summary?: { protocol?: string; electrode_count?: number; region_count?: number; parent_id?: string; mode?: string;
    brain_region?: string; brain_regions?: string[]; source_index?: number; seed?: number; simulation?: boolean };
};
export type ResearchProject = {
  id: string; title: string; owner_name: string; notes: string; revision: number;
  created_at: string; updated_at: string; entries: ProjectEntry[];
  workflow?: ProjectWorkflow;
};
export type ProjectWorkflow = { reference_entry_id: string | null; candidate_entry_id: string | null; comparison_href: string | null };
export type ProjectResponse = { project: ResearchProject };
/** One row of `GET /api/projects`, most recently updated first. */
export type ProjectSummary = {
  id: string; title: string; owner_name: string; revision: number; created_at: string; updated_at: string; entry_count: number;
};
const projectId = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/;
export const isProjectId = (value: unknown): value is string => typeof value === 'string' && projectId.test(value);
const object = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === 'object' && !Array.isArray(value));

/** The rows of a project directory that name a project; others are skipped. */
export function readProjectDirectory(value: unknown): ProjectSummary[] {
  if (!object(value) || !Array.isArray(value.projects)) throw new Error('项目目录格式无效');
  return value.projects.filter((row): row is ProjectSummary => object(row) && isProjectId(row.id) && typeof row.title === 'string'
    && typeof row.owner_name === 'string' && Number.isSafeInteger(row.revision) && typeof row.updated_at === 'string'
    && typeof row.created_at === 'string' && Number.isSafeInteger(row.entry_count));
}

/** The directory row of a project the service has just answered with. */
export const projectSummary = (project: ResearchProject): ProjectSummary => ({
  id: project.id, title: project.title, owner_name: project.owner_name, revision: project.revision,
  created_at: project.created_at, updated_at: project.updated_at, entry_count: project.entries.length,
});

export async function listProjects(signal?: AbortSignal) {
  return readProjectDirectory(await apiJson<unknown>('/api/projects', { signal, errorMessage: '项目目录未载入，请重新读取。' }));
}

export async function projectRequest<T>(id: string, suffix = '', options: ApiOptions = {}) {
  if (!isProjectId(id)) throw new Error('项目编号无效');
  if (suffix && !/^\/(?:entries(?:\/[a-f0-9-]+)?|export)$/.test(suffix)) throw new Error('项目接口路径无效');
  const headers = new Headers(options.headers);
  const write = Boolean(options.method && options.method !== 'GET');
  if (write) headers.set('Content-Type', 'application/json');
  const token = write ? await sessionToken(options.signal ?? undefined) : undefined;
  return apiJson<T>(`/api/projects/${id}${suffix}`, { ...options, headers, token });
}

/**
 * Splits a canonical ``{"entry":{...},"snapshot":{...}}`` response into parsed ``entry`` metadata (~500 B) and the raw
 * ``snapshot_json`` string (up to 16 MiB) without materializing the unpacked ``snapshot`` object tree until the viewer
 * packs its waveforms into ``Float32Array``. Falls back to ``JSON.parse`` for any non-canonical envelope layout.
 */
export function splitProjectEntryResponse(rawText: string): { entry: ProjectEntry; snapshot_json: string } {
  if (rawText.startsWith('{"entry":{') && rawText.endsWith('}')) {
    let depth = 0;
    let inString = false;
    let escaped = false;
    let entryEnd = -1;
    for (let i = 9; i < rawText.length; i++) {
      const ch = rawText.charCodeAt(i);
      if (inString) {
        if (escaped) escaped = false;
        else if (ch === 0x5c) escaped = true;
        else if (ch === 0x22) inString = false;
        continue;
      }
      if (ch === 0x22) inString = true;
      else if (ch === 0x7b) depth++;
      else if (ch === 0x7d) {
        depth--;
        if (depth === 0) {
          entryEnd = i;
          break;
        }
      }
    }
    if (entryEnd > 9 && rawText.slice(entryEnd + 1, entryEnd + 13) === ',"snapshot":') {
      const entry = JSON.parse(rawText.slice(9, entryEnd + 1)) as ProjectEntry;
      const snapshot_json = rawText.slice(entryEnd + 13, -1);
      if (snapshot_json.startsWith('{') && snapshot_json.endsWith('}')) {
        return { entry, snapshot_json };
      }
    }
  }
  const parsed = JSON.parse(rawText) as { entry?: ProjectEntry; snapshot?: unknown };
  if (!object(parsed) || !object(parsed.entry) || !('snapshot' in parsed)) {
    throw new Error('项目科学副本格式无效');
  }
  return { entry: parsed.entry as ProjectEntry, snapshot_json: JSON.stringify(parsed.snapshot) };
}

export async function readProjectEntrySnapshot(id: string, entryId: string, options: ApiOptions = {}) {
  if (!isProjectId(id)) throw new Error('项目编号无效');
  if (!isProjectId(entryId)) throw new Error('项目实验编号无效');
  const { errorMessage = '任务连接中断', timeoutMs = 15000, signal, ...init } = options;
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
  signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, timeoutMs);
  try {
    let response: Response;
    try {
      response = await apiFetch(`/api/projects/${id}/entries/${entryId}`, {
        cache: 'no-store',
        ...init,
        signal: controller.signal,
      });
    } catch (error) {
      if (error instanceof TypeError && !controller.signal.aborted) throw serviceUnreachable();
      throw error;
    }
    const apiVersion = response.headers?.get('X-EEG-API-Version');
    if (apiVersion && apiVersion !== '1') {
      throw new ApiError('The application was updated. Reload this page to reconnect.', 426);
    }
    if (!response.ok) {
      let data: unknown = null;
      try {
        data = typeof response.json === 'function' ? await response.json() : JSON.parse(await response.text());
      } catch {
        throw new ApiError(errorMessage, response.status);
      }
      throw apiFailure(response.status, data, errorMessage);
    }
    let rawText: string;
    try {
      rawText = typeof response.text === 'function' ? await response.text() : JSON.stringify(await response.json());
    } catch {
      throw new ApiError(errorMessage, 502);
    }
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    if (controller.signal.aborted) throw new ApiError(errorMessage);
    try {
      return splitProjectEntryResponse(rawText);
    } catch {
      throw new ApiError(errorMessage, 502);
    }
  } catch (error) {
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    if (error instanceof ApiError) throw error;
    throw new ApiError(errorMessage);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', abort);
  }
}

export async function createProject(input: { title: string; owner_name: string; notes?: string }) {
  const token = await sessionToken();
  return apiJson<ProjectResponse>('/api/projects', {
    method: 'POST', token, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(input),
  });
}
