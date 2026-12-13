import type { ProjectEntry } from '../../client/projects';
import type { SavedRecord, ElectrodeAnnotation } from '../../lib/local-library';
import type { EditorResult } from '../../lib/electrode-editor';
import type { SourceResult } from '../../lib/source-reception';
import { RESULT_SCHEMAS as RECEPTION_SCHEMAS } from '../../contracts/source-reception.mjs';
import { ANNOTATION_SCHEMAS, EDITOR_RESULT_SCHEMAS, SNAPSHOT_SCHEMAS, annotationNameCount } from './research-delivery-format.mjs';

const object = (value: unknown): value is Record<string, unknown> => Boolean(value && typeof value === 'object' && !Array.isArray(value));
export type ProjectSnapshotView = { kind: 'layout'; record: SavedRecord } | { kind: 'editor'; result: EditorResult } | { kind: 'source'; result: SourceResult };

/** The server validates scientific data and its checksum. Keep its arrays intact. */
export function projectSnapshotView(entry: ProjectEntry, snapshot: unknown): ProjectSnapshotView {
  if (!object(snapshot) || !SNAPSHOT_SCHEMAS.includes(String(snapshot.schema)) || snapshot.kind !== entry.kind || snapshot.record_id !== entry.record_id || !object(snapshot.payload))
    throw new Error('项目科学副本与记录不匹配');
  const payload = snapshot.payload;
  if (entry.kind === 'source' && RECEPTION_SCHEMAS.includes(String(payload.schema_version)) && object(payload.waveforms) && Array.isArray(payload.waveforms.time_s) && Array.isArray(payload.conditions))
    return { kind: 'source', result: payload as unknown as SourceResult };
  if (entry.kind === 'layout' && object(payload.record) && payload.record.id === entry.record_id && object(payload.record.layout) && Array.isArray(payload.record.layout.xyzMm)) {
    // One name per point of a layout of 8 to 63 points (plan 0005 slice 4), else 64, as the service counts them.
    const annotation = snapshot.electrode_annotation, names = annotationNameCount(payload.record.layout.xyzMm.length);
    if (annotation !== undefined && (!object(annotation) || !ANNOTATION_SCHEMAS.includes(String(annotation.schema)) || annotation.record_id !== entry.record_id || annotation.id !== entry.annotation_id ||
        !Array.isArray(annotation.electrode_names) || annotation.electrode_names.length !== names || annotation.electrode_names.some(name => typeof name !== 'string'))) throw new Error('项目电极名称与记录不匹配');
    return { kind: 'layout', record: annotation ? { ...payload.record, electrode_annotation: annotation as ElectrodeAnnotation } as SavedRecord : payload.record as SavedRecord };
  }
  if (entry.kind === 'editor' && object(payload.cache) && object(payload.cache.result) && EDITOR_RESULT_SCHEMAS.includes(String(payload.cache.result.schema)) && Array.isArray(payload.cache.result.evaluated_xyz_mm))
    return { kind: 'editor', result: payload.cache.result as EditorResult };
  throw new Error('项目科学副本格式无效');
}
