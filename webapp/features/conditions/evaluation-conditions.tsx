'use client';
import { useId, useState } from 'react';
import { ExtensionOptions } from '@/components/extension-options';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { DataPriorPicker } from '@/features/data/data-prior-picker';
import { CONDUCTIVITY_SCENARIOS } from '../../contracts/scientific-options.mjs';
import { conditionChoices, type ConditionAction, type ConditionValues, type StudyProtocol } from '@/lib/evaluation-conditions';
import { METRIC_GROUP, NOISE_GROUP, PLUGIN_NOISE_CHANGES_POWER, PLUGIN_NOISE_SCOPE, declaredText } from '@/lib/extension-records';
import { isolateText, type Locale } from '@/lib/i18n/core';
import {
  LOADING_OFFER, NO_PLUGINS, PLUGINS_CHOSEN_NOTE, PLUGINS_EXCLUDED_NOTE, PLUGINS_READING, PLUGINS_UNLISTED, PLUGIN_METRICS_LIMIT,
  PLUGIN_NOISE_PREFIX, chooseMetric, chooseNoise, dropStaleOptions, editPluginOption, fitsElectrodes, missingNoiseOption,
  pluginNoiseOption, setOtherCondition, staleOptions, type FormChange, type OfferedPlugin, type OfferStatus, type OptionInput,
  type PluginChoice, type PluginOffer, type PluginPick,
} from '@/lib/plugin-conditions';
import { cn } from '@/lib/utils';

/** A plugin's label in the page's language, else English: the plugin's own plain text. */
const pluginLabel = (plugin: OfferedPlugin, locale: Locale) => declaredText(plugin.label, locale) || plugin.name;
/** Plugin text in a flex or grid cell: it may shrink, and a long word without spaces wraps. */
const PLUGIN_TEXT = 'min-w-0 [overflow-wrap:anywhere]';

/**
 * The evaluation conditions of one action — a search, an evaluation, a position-offset
 * test or a study protocol. Values, labels and the combinations offered all come from
 * the scientific-options contract; a page passes only the conditions it manages.
 *
 * A page that manages plugins (`values.plugins`, plan 0006, slice 9) gets, for a design evaluation, the ready plugins
 * of `offer` after the built-ins: noise plugins in the noise select, each with its name and the statement that it
 * changes the localization scores only, and metric plugins as up to `PLUGIN_METRICS_LIMIT` checkboxes, each with its
 * options (`ExtensionOptions`, grouped under the plugin's name). A plugin outside the design's electrode bounds cannot
 * be chosen; a chosen plugin that is not offered shows as unavailable, or, when the plugins could not be listed, says
 * so with a retry (`onReloadOffer`). Plugins and a conductivity scenario, robustness or a data prior exclude each
 * other, each side disabled with its reason while the other is set, and every change goes through the transitions of
 * lib/plugin-conditions.ts, which refuse a write that would combine them (a data prior whose file finishes loading
 * after a plugin was chosen) and say why. The plugin parts take whole rows of the form. Without an offered or chosen
 * plugin the form is as before.
 */
export function EvaluationConditions({ action, protocol, values, onChange, disabled = false, className, hints = {}, offer, electrodes = null, onReloadOffer }: {
  action: ConditionAction;
  protocol?: StudyProtocol;
  values: ConditionValues;
  onChange: (patch: Partial<ConditionValues>) => void;
  disabled?: boolean;
  className?: string;
  /** Page-specific explanations shown under a control. */
  hints?: { noise?: string; scenario?: string; robustness?: string; robustnessBlocked?: string };
  /** The plugins `GET /api/extensions` offers, for a page that manages `values.plugins`. */
  offer?: PluginOffer;
  /** The design's electrode count, which a plugin's capabilities may bound; null before a design. */
  electrodes?: number | null;
  /** Reads `GET /api/extensions` again, after the plugins could not be listed. */
  onReloadOffer?: () => void;
}) {
  const { tx, locale } = useLanguage();
  const id = useId();
  // Why the last change was refused (a transition of lib/plugin-conditions.ts), until a change is accepted.
  const [refusal, setRefusal] = useState('');
  const choices = conditionChoices(action, values, protocol, { offer });
  const prior = values.dataPrior ?? null;
  const plugins: PluginChoice = values.plugins ?? NO_PLUGINS;
  const context = { presets: choices.noisePresets.map(preset => preset.id), offer: offer ?? LOADING_OFFER, electrodes };
  const apply = (change: FormChange) => {
    if (!change.ok) { if (change.reason) setRefusal(change.reason); return; }
    setRefusal('');
    if (Object.keys(change.patch).length) onChange(change.patch);
  };
  const noisePlugin = plugins.noise && choices.pluginNoise.find(plugin => plugin.name === plugins.noise!.id);
  const status: OfferStatus = offer?.status ?? 'loading';
  // Another condition can be taken away while plugins are chosen, but not added.
  const otherLocked = choices.pluginsChosen;
  // The data prior picker spans two columns (`col-span-2`), which gives this grid a second, implicit column; the
  // plugin parts then span both, as it does, so that none is placed beside another control. Without the picker the
  // grid has one column and the built-in controls keep their places.
  const wholeRow = choices.dataPriorOffered ? 'col-span-2' : '';
  const excludedNote = `${id}-plugins-excluded`, chosenNote = `${id}-plugins-chosen`, noiseTitle = `${id}-plugin-noise`;
  const excludedShown = choices.pluginsOffered && choices.pluginsExcluded;
  const chosenShown = otherLocked && (choices.dataPriorOffered || choices.scenarioOffered || choices.robustnessOffered);
  return <div className={cn('grid gap-3', className)} data-evaluation-conditions={action}>
    {/* A plugin's name and id are longer than a preset's: with one chosen, the select takes the whole row too. */}
    <label className={cn('lab-label', plugins.noise && wholeRow)}>
      {tx('噪声模型')}
      <select className="lab-select mt-2" aria-label={tx('噪声模型')} disabled={disabled || choices.noiseLocked}
        aria-describedby={excludedShown ? excludedNote : undefined}
        value={plugins.noise && choices.pluginsOffered ? PLUGIN_NOISE_PREFIX + plugins.noise.id : values.noiseModelId}
        onChange={event => apply(chooseNoise(values, event.target.value, context))}>
        {choices.noisePresets.map(preset => <option key={preset.id} value={preset.id}>{tx(preset.label)}</option>)}
        {choices.pluginsOffered && choices.pluginNoise.length > 0 && <optgroup label={tx('插件噪声模型（仅定位）')}>
          {choices.pluginNoise.map(plugin => {
            const blocked = plugins.noise?.id !== plugin.name && (choices.pluginsExcluded || !fitsElectrodes(plugin, electrodes));
            return <option key={plugin.name} value={PLUGIN_NOISE_PREFIX + plugin.name} disabled={blocked}
              aria-describedby={blocked && choices.pluginsExcluded ? excludedNote : undefined}>
              {pluginNoiseOption(plugin, electrodes, locale)}
            </option>;
          })}
        </optgroup>}
        {choices.pluginsOffered && plugins.noise && !noisePlugin && <option value={PLUGIN_NOISE_PREFIX + plugins.noise.id} disabled>
          {missingNoiseOption(plugins.noise.id, offer ?? LOADING_OFFER, locale)}
        </option>}
      </select>
      {(choices.noiseLocked || hints.noise) && <span className="mt-1 block text-xs font-normal leading-5 text-muted-foreground">
        {tx(choices.noiseLocked ? '已载入数据先验，噪声结构由数据先验给出。' : hints.noise!)}
      </span>}
    </label>
    {/* The plugins could not be listed: a chosen plugin is kept, and the list can be read again. */}
    {choices.pluginsOffered && status === 'failed' && <div className={cn('flex flex-wrap items-center gap-2 text-xs leading-5 text-muted-foreground', wholeRow)}
      data-plugins-unlisted>
      <output className={PLUGIN_TEXT}>{tx(PLUGINS_UNLISTED)}</output>
      {onReloadOffer && <Button type="button" size="xs" variant="outline" onClick={onReloadOffer}>{tx('重新读取插件列表')}</Button>}
    </div>}
    {choices.pluginsOffered && plugins.noise && <div className={cn('grid min-w-0 gap-2.5 rounded-xl border border-border/75 bg-muted/25 p-3', wholeRow)}
      data-plugin-noise={plugins.noise.id}>
      <p id={noiseTitle} className={cn('text-sm', PLUGIN_TEXT)}>
        <span className="font-medium"><bdi>{noisePlugin ? pluginLabel(noisePlugin, locale) : plugins.noise.id}</bdi></span>{' '}
        <code className="font-mono text-xs text-muted-foreground">{plugins.noise.id}</code>
      </p>
      <p className="text-xs leading-5 text-muted-foreground" data-plugin-noise-scope>{tx(PLUGIN_NOISE_SCOPE)}</p>
      {noisePlugin?.calibration === 'changes_power' && <p className="text-xs leading-5 text-warning" data-changes-power>{tx(PLUGIN_NOISE_CHANGES_POWER)}</p>}
      {noisePlugin ? <>
        <p className={cn('whitespace-pre-line text-xs leading-5 text-muted-foreground', PLUGIN_TEXT)}>{declaredText(noisePlugin.description, locale)}</p>
        <ExtensionOptions name={noisePlugin.name} labelledBy={noiseTitle} options={noisePlugin.declaration.options} values={plugins.noise.options}
          disabled={disabled} stale={staleOptions(noisePlugin, plugins.noise)}
          onChange={(option, value) => apply(editPluginOption(values, NOISE_GROUP, noisePlugin.name, option, value))}
          onDropStale={() => apply(dropStaleOptions(values, NOISE_GROUP, noisePlugin.name, context.offer))} />
      </> : <MissingPlugin status={status} text="所选噪声插件在计算解释器中不可用（未安装、未启用或未通过检查）；请选择其他噪声模型。" />}
    </div>}
    {choices.pluginsOffered && (choices.pluginMetrics.length > 0 || plugins.metrics.length > 0) &&
      <PluginMetrics className={wholeRow} offered={choices.pluginMetrics} chosen={plugins.metrics} excluded={choices.pluginsExcluded}
        excludedNote={excludedShown ? excludedNote : ''} electrodes={electrodes} status={status} disabled={disabled}
        onToggle={(name, checked) => apply(chooseMetric(values, name, checked, context))}
        onOption={(name, option, value) => apply(editPluginOption(values, METRIC_GROUP, name, option, value))}
        onDropStale={name => apply(dropStaleOptions(values, METRIC_GROUP, name, context.offer))} />}
    {/* One reason for each side, right before the controls it disables. */}
    {excludedShown && <p id={excludedNote} role="note" className={cn('text-xs leading-5 text-muted-foreground', wholeRow)} data-plugins-excluded>{tx(PLUGINS_EXCLUDED_NOTE)}</p>}
    {chosenShown && <p id={chosenNote} role="note" className={cn('text-xs leading-5 text-muted-foreground', wholeRow)} data-plugins-chosen>{tx(PLUGINS_CHOSEN_NOTE)}</p>}
    {refusal && <p role="alert" className={cn('text-xs leading-5 text-danger', wholeRow)} data-condition-refused>{tx(refusal)}</p>}
    {choices.dataPriorOffered && <DataPriorPicker value={prior} source={values.dataPriorSource ?? ''} disabled={disabled || (otherLocked && !prior)}
      onChange={(value, source) => apply(setOtherCondition(values, { dataPrior: value, dataPriorSource: source ?? '' }))} />}
    {choices.scenarioOffered && <label className="lab-label">
      {tx('数据生成头模电导率')}
      <select className="lab-select mt-2" aria-label={tx('数据生成头模电导率')} value={values.scenarioId ?? ''} disabled={disabled || (otherLocked && !values.scenarioId)}
        aria-describedby={chosenShown && !values.scenarioId ? chosenNote : undefined}
        onChange={event => { if (CONDUCTIVITY_SCENARIOS.some(item => item.id === event.target.value)) apply(setOtherCondition(values, { scenarioId: event.target.value })); }}>
        {CONDUCTIVITY_SCENARIOS.map(item => <option key={item.id} value={item.id}>{tx(item.label)}</option>)}
      </select>
      {hints.scenario && <span className="mt-1 block text-xs font-normal leading-5 text-muted-foreground">{tx(hints.scenario)}</span>}
    </label>}
    {choices.robustnessOffered && <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-1" checked={!!values.robustness && choices.robustnessAllowed}
        disabled={disabled || !choices.robustnessAllowed || (otherLocked && !values.robustness)}
        aria-describedby={chosenShown && !values.robustness ? chosenNote : undefined}
        onChange={event => apply(setOtherCondition(values, { robustness: event.target.checked }))} />
      <span>{tx('同时评价跨会话稳健性（电极脱落、电极噪声不均、重新佩戴）')}
        {(hints.robustness || hints.robustnessBlocked) && <span className="mt-1 block text-xs leading-5 text-muted-foreground">
          {tx(!choices.robustnessAllowed && hints.robustnessBlocked ? hints.robustnessBlocked : hints.robustness ?? '')}
        </span>}
      </span>
    </label>}
  </div>;
}

/** Why a chosen plugin is not offered: the list is being read (a status), could not be read (said once above, with
 * the retry), or it does not hold the plugin (`unavailable`, which blocks the evaluation). */
function MissingPlugin({ status, text }: { status: OfferStatus; text: string }) {
  const { tx } = useLanguage();
  if (status === 'loading') return <output className="text-xs leading-5 text-muted-foreground">{tx(PLUGINS_READING)}</output>;
  if (status === 'failed') return <span className="text-xs leading-5 text-muted-foreground">{tx('插件列表无法读取')}</span>;
  return <span role="alert" className="text-xs leading-5 text-danger">{tx(text)}</span>;
}

/** The metric plugins: a checkbox for each, at most `PLUGIN_METRICS_LIMIT` chosen, each chosen one with its options. */
function PluginMetrics({ className, offered, chosen, excluded, excludedNote, electrodes, status, disabled, onToggle, onOption, onDropStale }: {
  className: string; offered: readonly OfferedPlugin[]; chosen: readonly PluginPick[]; excluded: boolean; excludedNote: string;
  electrodes: number | null; status: OfferStatus; disabled: boolean;
  onToggle: (name: string, checked: boolean) => void;
  onOption: (name: string, option: string, value: OptionInput) => void;
  onDropStale: (name: string) => void;
}) {
  const { tx, locale } = useLanguage();
  const id = useId();
  const full = chosen.length >= PLUGIN_METRICS_LIMIT;
  const missing = chosen.filter(pick => !offered.some(plugin => plugin.name === pick.id));
  const count = `${id}-count`;
  return <fieldset className={cn('grid min-w-0 gap-2.5 rounded-xl border border-border/75 p-3', className)} data-plugin-metrics>
    <legend className="px-1 text-sm font-semibold">{tx('插件指标')}</legend>
    <p className="text-xs leading-5 text-muted-foreground">
      {tx(`每次评价最多选择${PLUGIN_METRICS_LIMIT}个插件指标。插件指标只增加输出，不改变名义分数，也不参与帕累托排序。`)}
    </p>
    {offered.map((plugin, index) => {
      const pick = chosen.find(item => item.id === plugin.name);
      const fits = fitsElectrodes(plugin, electrodes);
      const title = `${id}-${index}-title`, bounds = `${id}-${index}-bounds`;
      // The plugin's text, each piece isolated, in the host's list.
      const outputs = Object.entries(plugin.outputs ?? {}).map(([name, output]) =>
        isolateText(declaredText(output.label, locale) || name) + (output.unit ? ` (${isolateText(output.unit)})` : '')).join(locale === 'en' ? ', ' : '、');
      // A checkbox that cannot be ticked names its reason: another condition, the limit, the electrode bounds.
      const reasons = pick ? [] : [excluded ? excludedNote : '', full ? count : '', fits ? '' : bounds].filter(Boolean);
      return <div key={plugin.name} className="grid min-w-0 gap-2" data-plugin-metric={plugin.name}>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1 shrink-0" checked={!!pick} disabled={disabled || (!pick && (excluded || full || !fits))}
            aria-describedby={reasons.length ? reasons.join(' ') : undefined}
            onChange={event => onToggle(plugin.name, event.target.checked)} />
          <span className={PLUGIN_TEXT}>
            <span id={title}><span className="font-medium"><bdi>{pluginLabel(plugin, locale)}</bdi></span>{' '}
              <code className="font-mono text-xs text-muted-foreground">{plugin.name}</code></span>
            {!fits && <span id={bounds} className="block text-xs text-muted-foreground">{tx(`只用于${plugin.electrodes.minimum}–${plugin.electrodes.maximum}个电极`)}</span>}
            <span className="mt-0.5 block whitespace-pre-line text-xs leading-5 text-muted-foreground">{declaredText(plugin.description, locale)}</span>
            {outputs && <span className="block text-xs leading-5 text-muted-foreground">{tx('插件输出')}{locale === 'en' ? ': ' : '：'}{outputs}</span>}
          </span>
        </label>
        {pick && <div className="min-w-0 pl-6"><ExtensionOptions name={plugin.name} labelledBy={title} options={plugin.declaration.options} values={pick.options}
          disabled={disabled} stale={staleOptions(plugin, pick)} onChange={(option, value) => onOption(plugin.name, option, value)}
          onDropStale={() => onDropStale(plugin.name)} /></div>}
      </div>;
    })}
    {missing.map(pick => <label key={pick.id} className="flex items-start gap-2 text-sm" data-plugin-metric-missing={pick.id}>
      <input type="checkbox" className="mt-1 shrink-0" checked disabled={disabled} onChange={() => onToggle(pick.id, false)} />
      <span className={PLUGIN_TEXT}><code className="font-mono text-xs">{pick.id}</code>{' '}
        <MissingPlugin status={status} text="此插件指标在计算解释器中不可用；取消勾选后才能评价。" /></span>
    </label>)}
    <p id={count} className="text-xs leading-5 text-muted-foreground" data-plugin-metric-count={chosen.length}>
      {tx(full ? `已选择${chosen.length}个插件指标，达到上限；取消一个后才能选择其他指标。` : `已选择${chosen.length}个插件指标（最多${PLUGIN_METRICS_LIMIT}个）。`)}
    </p>
  </fieldset>;
}
