import {
  PackedWaveformRow,
  type SourceCondition,
  type SourceResult,
} from './source-reception';
export type FieldLayer =
  | 'brain'
  | 'artifact'
  | 'mixed'
  | 'reconstruction'
  | 'residual';
export const FIELD_LAYERS: [FieldLayer, string][] = [
  ['brain', '脑源电位'],
  ['artifact', '心眼伪迹电位'],
  ['mixed', '混合接收电位'],
  ['reconstruction', '重建电位（标准64目标）'],
  ['residual', '重建残差（重建−真值）'],
];
/**
 * Each side's electrode values over the preview, on its own channels (the standard64 side's 64, the candidate's K of
 * 8 to 64, plan 0005 slice 8), or for the reconstruction and its residual on the 64 standard target positions; one
 * colour limit spans both sides. Packed into a single contiguous Float64Array slab with zero intermediate objects.
 */
export function fieldFrames(
  result: SourceResult,
  condition: SourceCondition,
  layer: FieldLayer,
) {
  const target = layer === 'reconstruction' || layer === 'residual';
  const prefix = target ? 'reconstructed_' : '';
  const includeEcg = condition === 'ecg' || condition === 'mixed';
  const includeEog = condition === 'eog' || condition === 'mixed';
  const baselineChannels = target ? 64 : result.waveforms.baseline.brain_uv.length;
  const candidateChannels = target ? 64 : result.waveforms.candidate.brain_uv.length;
  const sampleCount =
    result.waveforms.time_s?.length ??
    result.waveforms.baseline.brain_uv[0]?.length ??
    0;

  const totalFloats = (baselineChannels + candidateChannels) * sampleCount;
  const buffer = new ArrayBuffer(totalFloats * Float64Array.BYTES_PER_ELEMENT);
  const slab = new Float64Array(buffer);
  const truthRows = result.waveforms.baseline.brain_uv;

  let offset = 0;
  let limit = 0;
  const sideNames = ['baseline', 'candidate'] as const;
  const sideCounts = [baselineChannels, candidateChannels];
  const sides = sideNames.map((side, sideIndex) => {
    const comp = result.waveforms[side];
    const brainMat = comp[`${prefix}brain_uv`];
    const ecgMat = comp[`${prefix}ecg_uv`];
    const eogMat = comp[`${prefix}eog_uv`];
    const noiseMat = comp[`${prefix}noise_uv`];
    const channelCount = sideCounts[sideIndex];
    const rows: PackedWaveformRow[] = [];

    for (let ch = 0; ch < channelCount; ch++) {
      const brainRow = brainMat[ch];
      const ecgRow = ecgMat[ch];
      const eogRow = eogMat[ch];
      const noiseRow = noiseMat[ch];
      const truthRow = truthRows[ch];

      for (let t = 0; t < sampleCount; t++) {
        const b = brainRow[t];
        const artifact = (includeEcg ? ecgRow[t] : 0) + (includeEog ? eogRow[t] : 0);
        let val: number;
        if (layer === 'brain') val = b;
        else if (layer === 'artifact') val = artifact;
        else if (layer === 'residual') val = b + artifact + noiseRow[t] - truthRow[t];
        else val = b + artifact + noiseRow[t];

        slab[offset + t] = val;
        const abs = Math.abs(val);
        if (abs > limit) limit = abs;
      }

      rows.push(
        new PackedWaveformRow(
          buffer,
          offset * Float64Array.BYTES_PER_ELEMENT,
          sampleCount,
        ),
      );
      offset += sampleCount;
    }
    return rows;
  });

  return { sides, limit: Math.max(limit, 1e-9), target };
}
