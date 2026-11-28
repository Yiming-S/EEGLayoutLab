import type { DataPrior } from './local-compute';

/**
 * The experimental scenario presets of the design page, light enough for every page that names a record.
 * `prior` is the `data_prior` a preset submits: `scoresToRegionGains(scores, floor)` of lib/fmri-prior.ts, written
 * out so that titles need not load the source atlas; check-personalization-and-sizing.mjs recomputes it.
 */
export type ScenarioPriorPreset = {
  id: string;
  label: string;
  description: string;
  scores: readonly number[];
  floor: number;
  prior: DataPrior;
};

export const SCENARIO_PRIOR_PRESETS: readonly ScenarioPriorPreset[] = [
  {
    id: 'ssvep_occipital',
    label: '稳态视觉诱发 SSVEP（枕区主导）',
    description: '强化初级与外侧枕叶视觉皮层权重，适用于枕部头带或AR/VR视觉脑机接口布局寻优。',
    scores: [0.08, 0.1, 0.35, 1.0, 0.08, 0.08, 0.05], floor: 0.18,
    prior: { region_gain: [0.645, 0.6881, 1.227, 2.626, 0.645, 0.645, 0.5804], rho: 0.25, length_mm: 20 },
  },
  {
    id: 'motor_imagery_smr',
    label: '运动想象与感觉运动节律 SMR',
    description: '聚焦中央前/后回与旁中央小叶感觉运动皮层，适用于运动康复与肢体意图解码头环。',
    scores: [0.28, 1.0, 0.38, 0.08, 0.1, 0.1, 0.06], floor: 0.18,
    prior: { region_gain: [0.9251, 2.259, 1.11, 0.5547, 0.5918, 0.5918, 0.5177], rho: 0.25, length_mm: 20 },
  },
  {
    id: 'frontal_cognitive',
    label: '前额工作记忆、注意与情绪评估',
    description: '聚焦背外侧与眶额前额叶皮层，适用于无发区前额贴片、专注度与情绪监测穿戴设备。',
    scores: [1.0, 0.2, 0.18, 0.08, 0.25, 0.25, 0.15], floor: 0.18,
    prior: { region_gain: [1.893, 0.6513, 0.6203, 0.465, 0.729, 0.729, 0.5737], rho: 0.3, length_mm: 20 },
  },
  {
    id: 'auditory_sleep_ear',
    label: '双侧听觉诱发与耳周睡眠监测',
    description: '强化左右颞上回与颞叶听觉皮层权重，适用于双侧耳周/耳后紧凑贴片布局设计。',
    scores: [0.15, 0.22, 0.15, 0.1, 1.0, 1.0, 0.12], floor: 0.18,
    prior: { region_gain: [0.699, 0.8314, 0.699, 0.6044, 2.307, 2.307, 0.6423], rho: 0.2, length_mm: 15 },
  },
];

const samePrior = (a: DataPrior, b: DataPrior) => a.rho === b.rho && (a.length_mm ?? null) === (b.length_mm ?? null) &&
  a.region_gain.length === b.region_gain.length && a.region_gain.every((gain, i) => gain === b.region_gain[i]);

/**
 * The preset of a request's data prior: the one its record label names (what was chosen when it was submitted),
 * else the one whose prior it equals.
 */
export function scenarioPresetFor(prior: DataPrior | null | undefined, presetId?: string): ScenarioPriorPreset | undefined {
  if (!prior) return undefined;
  return SCENARIO_PRIOR_PRESETS.find((preset) => preset.id === presetId) ??
    SCENARIO_PRIOR_PRESETS.find((preset) => samePrior(preset.prior, prior));
}

/** The preset whose prior a request carries exactly (the design page labels a search with it). */
export function exactScenarioPreset(prior: DataPrior | null | undefined, presetId: string): ScenarioPriorPreset | undefined {
  const preset = SCENARIO_PRIOR_PRESETS.find((item) => item.id === presetId);
  return preset && prior && samePrior(preset.prior, prior) ? preset : undefined;
}
