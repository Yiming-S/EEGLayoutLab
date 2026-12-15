import {
  CONDUCTIVITY_SCENARIOS,
  NOISE_MODEL_PRESETS,
  ROBUSTNESS_PROTOCOL,
  normalizeConductivityScenario,
  normalizeDataPrior,
  normalizeHeadId,
  normalizeNoiseModel,
  normalizeRobustness,
} from '../contracts/scientific-options.mjs';
import type { DataPrior } from './local-compute';
import { NO_PLUGINS, choosesPlugins, type OfferedPlugin, type PluginChoice, type PluginOffer } from './plugin-conditions.ts';

/**
 * The action the conditions are for. A study protocol names the requests it sends:
 * noise seeds evaluate on Ernie, heads evaluate with one head per case, grid
 * displacements run `perturb`.
 */
export type ConditionAction = 'search' | 'evaluate' | 'perturb' | 'study';
export type StudyProtocol = 'noise_seeds' | 'grid_displacements' | 'heads';
export type ConditionValues = {
  noiseModelId: string;
  /** Present when the caller manages the conductivity scenario ('' is the default). */
  scenarioId?: string;
  /** Present when the caller manages cross-session robustness. */
  robustness?: boolean;
  /** Present when the caller manages a data prior. */
  dataPrior?: DataPrior | null;
  dataPriorSource?: string;
  /**
   * Present when the caller manages plugins (plan 0006, slice 9): a noise plugin, which replaces the preset of
   * `noiseModelId` while chosen, and metric plugins.
   */
  plugins?: PluginChoice;
};
/** What the condition form may offer of plugins: `GET /api/extensions`'s offer (lib/plugin-conditions.ts). */
export type PluginOfferContext = { offer?: PluginOffer };
const NOTHING: readonly OfferedPlugin[] = Object.freeze([]);

const accepts = (check: () => unknown) => { try { check(); return true; } catch { return false; } };
/** Any valid head id: only whether one is set matters to the rules. */
const SOME_HEAD = 'head';
const SPATIAL = NOISE_MODEL_PRESETS.find(preset => preset.id !== 'iid' && preset.value)!.value;

function requestShape(action: ConditionAction, protocol?: StudyProtocol) {
  if (action !== 'study') return { action, head: undefined as string | undefined };
  return protocol === 'grid_displacements' ? { action: 'perturb' as const, head: undefined }
    : { action: 'evaluate' as const, head: protocol === 'heads' ? SOME_HEAD : undefined };
}

/**
 * What the condition form may offer for one action, decided by the contract's own
 * normalizers so the form adds no rule of its own: it offers exactly the combinations
 * the service accepts.
 *
 * Plugins (plan 0006, slice 9) are offered only to a design evaluation (`action` `evaluate`, not a study's cases) of
 * a page that manages them (`values.plugins`), after the built-ins: the noise plugins and metric plugins of `offer`
 * (`lib/plugin-conditions.ts`, which keeps those usable on Ernie with `evaluate`). The service refuses a plugin with
 * a conductivity scenario, robustness or a data prior, so while one of those is set no plugin may be added
 * (`pluginsExcluded`), and while a plugin is chosen none of those may be added (`pluginsChosen`); what is set can
 * always be taken away.
 */
export function conditionChoices(action: ConditionAction, values: ConditionValues, protocol?: StudyProtocol,
  { offer }: PluginOfferContext = {}) {
  const { action: sent, head } = requestShape(action, protocol);
  const prior = values.dataPrior ?? undefined;
  const scenario = values.scenarioId || undefined;
  const noisePresets = NOISE_MODEL_PRESETS.filter(preset =>
    accepts(() => normalizeNoiseModel(preset.value, { allowBrainBackground: action !== 'search' })));
  const scenarioOffered = 'scenarioId' in values && CONDUCTIVITY_SCENARIOS.some(item => item.id && accepts(() => {
    const value = normalizeConductivityScenario(item.id, sent);
    normalizeHeadId(head, sent, value);
  }));
  // A study sends neither a robustness block nor a data prior.
  const robustnessOffered = 'robustness' in values && action !== 'study' && accepts(() => normalizeRobustness(ROBUSTNESS_PROTOCOL, sent, undefined, head));
  const robustnessAllowed = robustnessOffered && accepts(() => normalizeRobustness(ROBUSTNESS_PROTOCOL, sent, scenario, head));
  const dataPriorOffered = 'dataPrior' in values && action !== 'study' && !head;
  const managesPlugins = 'plugins' in values && action === 'evaluate' && !!offer;
  const chosen = values.plugins ?? NO_PLUGINS;
  const pluginNoise = managesPlugins ? offer.noise : NOTHING, pluginMetrics = managesPlugins ? offer.metrics : NOTHING;
  const pluginsChosen = managesPlugins && choosesPlugins(chosen);
  return {
    noisePresets,
    /** A data prior carries its own noise structure, so no noise model goes with it. */
    noiseLocked: !!prior && !accepts(() => normalizeDataPrior(prior, { noiseModel: SPATIAL })),
    scenarioOffered,
    robustnessOffered,
    robustnessAllowed,
    dataPriorOffered,
    /** Plugins are shown: offered here, or chosen (a restored choice shows even when its plugin is not offered). */
    pluginsOffered: managesPlugins && (pluginNoise.length > 0 || pluginMetrics.length > 0 || pluginsChosen),
    pluginNoise,
    pluginMetrics,
    /** A conductivity scenario, robustness or a data prior is set: no plugin may be added. */
    pluginsExcluded: managesPlugins && (!!scenario || !!values.robustness || !!prior),
    /** A plugin is chosen: no conductivity scenario, robustness or data prior may be added. */
    pluginsChosen,
  };
}
