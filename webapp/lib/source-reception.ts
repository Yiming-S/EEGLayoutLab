import { SOURCE_REGIONS, canonicalSourceRegions, type SourceRegionId } from './source-regions.ts';
export const BRAIN_REGIONS = SOURCE_REGIONS.map(r => [r.id, r.label] as const);
export const CONDITION_LABELS = {
  clean: '仅脑源＋测量噪声',
  ecg: '加入模拟心电干扰',
  eog: '加入模拟眼电干扰',
  mixed: '加入模拟心电＋眼电',
};
export type SourceCondition = keyof typeof CONDITION_LABELS;

/**
 * Zero-copy Float64Array row view over a contiguous waveform slab. Float64 holds every value a JSON number parses to,
 * so `JSON.stringify` writes back exactly the digits it read: an export of a packed result is the saved result.
 */
export class PackedWaveformRow extends Float64Array {
  toJSON(): number[] {
    return Array.from(this);
  }
}

export type WaveformVector = number[] | PackedWaveformRow;

export const COMPONENT_KEYS = [
  'brain_uv',
  'ecg_uv',
  'eog_uv',
  'noise_uv',
  'reconstructed_brain_uv',
  'reconstructed_ecg_uv',
  'reconstructed_eog_uv',
  'reconstructed_noise_uv',
] as const;

export type ComponentKey = (typeof COMPONENT_KEYS)[number];

export type SourceRequest = {
  record_id: string;
  waveform: 'burst' | 'rhythm';
  artifact_scale: number;
  seed: number;
  region_definition?: 'dk40-six-roi-v1';
} & ({ mode?: undefined; brain_region: string; source_index?: never; brain_regions?: never } | { mode: 'multi_source'; brain_region: string; source_index?: never; brain_regions?: never } | { mode: 'single_source'; source_index: number; brain_region?: never; brain_regions?: never } | { mode: 'cross_region'; brain_regions: SourceRegionId[]; brain_region?: never; source_index?: never });
export type SourceCatalog = { schema_version: 'source-catalog/1'; region_definition?: string; sources: { id: number; xyz_mm: [number, number, number]; normal: [number, number, number]; roi_id?: SourceRegionId | null; parcel_names?: string[] }[]; cross_region_representatives?: { source_region: SourceRegionId; generation_source_index: number; xyz_mm: [number, number, number]; normal: [number, number, number] }[]; provenance: Record<string, unknown> };
export type SourceMetrics = {
  nmse: number;
  explained_energy: number;
  brain_artifact_ratio_db: number | null;
  brain_noise_ratio_db: number | null;
};
export type SourceScore = {
  condition: SourceCondition;
  artifact_scale: number;
  baseline: SourceMetrics;
  candidate: SourceMetrics;
  field_retention: number | null;
};
export type Components = Record<ComponentKey, WaveformVector[]>;
export type SourceResult = {
  status: 'completed';
  /** 0.x: `source-reception/1` (v1) and `/2` (v2); 1.0: `source-reception-v1/2` and `source-reception-v2/2`. */
  schema_version: 'source-reception/1' | 'source-reception/2' | 'source-reception-v1/2' | 'source-reception-v2/2';
  request: SourceRequest;
  source: {
    region: string;
    selection_method: string;
    xyz_mm: [number, number, number][];
    bank_source_indices: number[];
    patch_count: number;
    normals_mri?: [number, number, number][];
    source_regions?: (SourceRegionId | null)[];
    region_definition?: string;
    source_parcels?: string[][];
    generation_source_indices?: number[];
  };
  layout: {
    xyzMm: [number, number, number][];
    referenceXyzMm: [number, number, number][];
    regionIndices: number[];
  };
  conditions: SourceScore[];
  strength_curve: SourceScore[];
  waveforms: {
    time_s: number[];
    source_nam: WaveformVector[];
    ecg_latent: WaveformVector;
    eog_latent: WaveformVector;
    baseline: Components;
    candidate: Components;
  };
  metrics: { pure_brain_amplitude_ratio: number | null };
  protocol: Record<string, unknown>;
  provenance: Record<string, unknown>;
};
export type SourceJob = {
  id: string;
  /** Server FIFO position while queued; 1 means next to start. */
  queue_position?: number;
  key: string;
  request: SourceRequest;
  status:
    | 'queued'
    | 'running'
    | 'cancelling'
    | 'completed'
    | 'failed'
    | 'timeout'
    | 'cancelled';
  progress: number;
  message: string;
  result: SourceResult | null;
  cached: boolean;
};

export function isPackedSourceResult(result: SourceResult | null | undefined): boolean {
  return Boolean(result?.waveforms?.baseline?.brain_uv?.[0] instanceof PackedWaveformRow);
}

/**
 * Packs all preview waveform matrices and latent vectors of `waveforms` into a single contiguous
 * `ArrayBuffer` / `Float64Array` slab (~3.1 MiB for 64 channels × 400 samples), replacing ~410k
 * boxed V8 array elements (~20+ MiB heap) with zero-copy `PackedWaveformRow` views. Values stay exact
 * float64, and every member keeps its key and place, so `JSON.stringify` of the packed result writes
 * the same text as that of the unpacked one. `time_s` and any other member stay as they were.
 */
export function packSourceWaveforms(
  waveforms: SourceResult['waveforms'],
): SourceResult['waveforms'] {
  if (!waveforms?.baseline || !waveforms?.candidate) return waveforms;
  if (waveforms.baseline.brain_uv?.[0] instanceof PackedWaveformRow) return waveforms;

  // One walk lays out the slab: the first pass only counts, the second packs in the same order.
  const walk = (
    vector: (vec: WaveformVector) => PackedWaveformRow | undefined,
  ): Record<string, unknown> => {
    const matrix = (rows: unknown) =>
      Array.isArray(rows) ? (rows as WaveformVector[]).map(vector) : rows;
    const out: Record<string, unknown> = {};
    for (const [key, value] of Object.entries(waveforms)) {
      if (key === 'baseline' || key === 'candidate') {
        const side: Record<string, unknown> = {};
        for (const [component, rows] of Object.entries(value as Components))
          side[component] = (COMPONENT_KEYS as readonly string[]).includes(component) ? matrix(rows) : rows;
        out[key] = side;
      } else if (key === 'source_nam') out[key] = matrix(value);
      else if ((key === 'ecg_latent' || key === 'eog_latent') && value) out[key] = vector(value as WaveformVector);
      else out[key] = value;
    }
    return out;
  };

  let totalFloats = 0;
  walk((vec) => {
    totalFloats += vec?.length ?? 0;
    return undefined;
  });
  const buffer = new ArrayBuffer(totalFloats * Float64Array.BYTES_PER_ELEMENT);
  const slab = new Float64Array(buffer);
  let offset = 0;
  return walk((vec) => {
    const len = vec?.length ?? 0;
    for (let i = 0; i < len; i++) slab[offset + i] = vec[i];
    const view = new PackedWaveformRow(buffer, offset * Float64Array.BYTES_PER_ELEMENT, len);
    offset += len;
    return view;
  }) as SourceResult['waveforms'];
}

export function packSourceResult<T extends SourceResult | null | undefined>(result: T): T {
  if (!result?.waveforms?.baseline || !result?.waveforms?.candidate) return result;
  if (isPackedSourceResult(result)) return result;
  return { ...result, waveforms: packSourceWaveforms(result.waveforms) } as T;
}

export function packSourceJob<T extends SourceJob | null | undefined>(job: T): T {
  if (!job?.result?.waveforms?.baseline || !job?.result?.waveforms?.candidate) return job;
  const packed = packSourceResult(job.result);
  return packed === job.result ? job : ({ ...job, result: packed } as T);
}

export function sourceKey(r: SourceRequest) {
  if (r.mode) return JSON.stringify({ record_id: r.record_id, waveform: r.waveform, artifact_scale: r.artifact_scale, seed: r.seed, mode: r.mode,
    ...(r.region_definition ? { region_definition: r.region_definition } : {}),
    ...(r.mode === 'single_source' ? { source_index: r.source_index } : r.mode === 'cross_region' ? { brain_regions: canonicalSourceRegions(r.brain_regions) } : { brain_region: r.brain_region }) });
  return JSON.stringify({
    record_id: r.record_id,
    brain_region: r.brain_region,
    waveform: r.waveform,
    artifact_scale: r.artifact_scale,
    seed: r.seed,
  });
}
export function sourcePass(value: number | null | undefined, ar: number) {
  return value == null || !Number.isFinite(value)
    ? 'undefined'
    : value >= ar / 100
      ? 'pass'
      : 'fail';
}
export function combinedTrace(
  components: Components,
  channel: number,
  condition: SourceCondition,
  reconstructed = false,
) {
  const p = reconstructed ? 'reconstructed_' : '';
  const brainRow = components[`${p}brain_uv`][channel],
    ecgRow = components[`${p}ecg_uv`][channel],
    eogRow = components[`${p}eog_uv`][channel],
    noiseRow = components[`${p}noise_uv`][channel];
  const includeEcg = condition === 'ecg' || condition === 'mixed',
    includeEog = condition === 'eog' || condition === 'mixed';
  const out: { brain: number; artifact: number; mixed: number }[] = [];
  for (let t = 0; t < brainRow.length; t++) {
    const b = brainRow[t];
    const artifact = (includeEcg ? ecgRow[t] : 0) + (includeEog ? eogRow[t] : 0);
    out.push({ brain: b, artifact, mixed: b + artifact + noiseRow[t] });
  }
  return out;
}
/**
 * The reception page's address for a record read with saved electrode names (`annotation_id`): only a layout of 8 to
 * 63 electrodes carries them (plan 0005 slice 8), and the page names its candidate channels with them; a 64-point
 * layout keeps its link.
 */
export const receptionNamesParameter = (count: number, annotation: string | null | undefined) =>
  count < 64 && annotation && /^[a-f0-9]{64}$/.test(annotation) ? '&annotation_id=' + annotation : '';
export function sourceExperimentLink(id: string, ar: number, returnTo: string, names = '') {
  return `/reception?record=${id}&ar=${ar}${names}&returnTo=${encodeURIComponent(returnTo)}`;
}
export function sourceBackLink(back: string, ar: number) {
  const url = new URL(back, 'http://localhost');
  url.searchParams.set('ar', String(ar));
  return url.pathname + url.search;
}
