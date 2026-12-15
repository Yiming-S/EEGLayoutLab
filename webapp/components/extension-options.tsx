'use client';
import { useId } from 'react';
import { useLanguage } from '@/components/language-provider';
import { Button } from '@/components/ui/button';
import { declaredText } from '@/lib/extension-records';
import { isolateText, type Locale } from '@/lib/i18n/core';
import { optionCheck, optionField, optionProblem, optionRangeHint, optionStep, optionValue, type OptionInput } from '@/lib/plugin-conditions';
import type { OptionSpec, OptionValue } from '@/lib/plugin-options';

/** A plugin's own text with its unit, plain text and never a translation key; both isolated, so that neither reorders
 * the host's parentheses. */
function withUnit(text: string, unit: string | undefined, locale: Locale) {
  return unit ? `${isolateText(text)}${locale === 'en' ? ` (${isolateText(unit)})` : `（${isolateText(unit)}）`}` : text;
}

/** An enum value as the select shows it: a string's declared label, a number with its unit (isolated). */
function enumText(spec: OptionSpec, value: OptionValue, locale: Locale) {
  if (typeof value === 'string') return declaredText(spec.enumLabels?.[value], locale) || value;
  return spec.unit ? `${String(value)} ${isolateText(spec.unit)}` : String(value);
}

/**
 * A plugin's options, rendered from its checked declaration (plan 0006, slice 9; design 0006, section 4), on slice 2's
 * checks (`lib/plugin-options.ts`): a number field with its range, step and unit for a number or an integer, a select
 * for an `enum`, a checkbox for a boolean. A number field keeps the text as typed and says why a value is refused; the
 * evaluation is blocked meanwhile (`pluginRequest`). Labels, descriptions, units and enum labels are the plugin's plain
 * text, never HTML and never translation keys, in the page's language when the plugin gave one, else in English. The
 * fields are a group named by the plugin (`labelledBy`), so that two plugins' fields of one label are told apart, laid
 * out in as many columns as fit. Options the draft holds that the declaration no longer has (`stale`) are listed, with
 * a button that removes them. No component is written per plugin.
 */
export function ExtensionOptions({ name, labelledBy, options, values, onChange, stale = [], onDropStale, disabled = false }: {
  /** The plugin's name, which names the fields' group. */
  name: string;
  /** The id of the element that names the plugin. */
  labelledBy?: string;
  options: readonly OptionSpec[];
  /** What the fields hold; an option not given shows its default. */
  values: Readonly<Record<string, OptionInput>>;
  onChange: (option: string, value: OptionInput) => void;
  /** The options of `values` the declaration no longer has, by name. */
  stale?: readonly string[];
  onDropStale?: () => void;
  disabled?: boolean;
}) {
  const { tx, locale } = useLanguage();
  if (!options.length && !stale.length) return null;
  return (
    <fieldset aria-labelledby={labelledBy} className="grid min-w-0 gap-2.5" data-extension-options={name}>
      {options.length > 0 && <div className="grid min-w-0 grid-cols-[repeat(auto-fill,minmax(min(100%,11rem),1fr))] gap-2.5">
        {options.map((spec) => (
          <OptionField key={spec.name} spec={spec} input={values[spec.name]} disabled={disabled}
            onChange={(value) => onChange(spec.name, value)} />
        ))}
      </div>}
      {stale.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs leading-5 text-danger" data-stale-options={stale.join(' ')}>
          <span className="min-w-0 [overflow-wrap:anywhere]">
            {tx('插件当前的声明中已没有这些选项，它们会阻止评价')}{locale === 'en' ? ': ' : '：'}
            <code className="font-mono">{stale.join(locale === 'en' ? ', ' : '、')}</code>
          </span>
          {onDropStale && <Button type="button" size="xs" variant="outline" disabled={disabled} onClick={onDropStale}>{tx('移除这些选项')}</Button>}
        </div>
      )}
    </fieldset>
  );
}

function OptionField({ spec, input, onChange, disabled }: {
  spec: OptionSpec; input: OptionInput | undefined; onChange: (value: OptionInput) => void; disabled: boolean;
}) {
  const { tx, locale } = useLanguage();
  const id = useId();
  const label = declaredText(spec.label, locale);
  const description = declaredText(spec.description, locale);
  const check = optionCheck(spec, input);
  const describedBy = [description ? id + '-description' : '', check.ok ? '' : id + '-problem'].filter(Boolean).join(' ') || undefined;
  const help = <>
    {description && <span id={id + '-description'} className="mt-1 block whitespace-pre-line text-xs font-normal leading-5 text-muted-foreground">{description}</span>}
    {!check.ok && <span id={id + '-problem'} role="alert" className="mt-1 block text-xs font-normal text-danger">{tx(optionProblem(spec, check.code))}</span>}
  </>;
  if (spec.type === 'boolean') {
    return (
      <label className="flex min-w-0 items-start gap-2 text-sm [overflow-wrap:anywhere]" data-plugin-option={spec.name}>
        <input type="checkbox" className="mt-1 shrink-0" checked={optionValue(spec, input) === true} disabled={disabled}
          aria-describedby={describedBy} onChange={(event) => onChange(event.target.checked)} />
        <span className="min-w-0">{label}{help}</span>
      </label>
    );
  }
  if (spec.enum) {
    const current = optionValue(spec, input);
    const index = spec.enum.findIndex((item) => item === current);
    return (
      <label className="lab-label min-w-0 [overflow-wrap:anywhere]" data-plugin-option={spec.name}>
        {withUnit(label, typeof spec.enum[0] === 'number' ? undefined : spec.unit, locale)}
        <select className="lab-select mt-2" value={index < 0 ? '' : String(index)} disabled={disabled} aria-invalid={check.ok ? undefined : true}
          aria-describedby={describedBy} onChange={(event) => { const value = spec.enum![Number(event.target.value)]; if (value !== undefined) onChange(value); }}>
          {index < 0 && <option value="" disabled>{String(input)}</option>}
          {spec.enum.map((item, i) => <option key={i} value={String(i)}>{enumText(spec, item, locale)}</option>)}
        </select>
        {help}
      </label>
    );
  }
  const text = input === undefined ? String(spec.default) : String(input);
  const { range, rule } = optionRangeHint(spec);
  // A value that may be negative is typed into a text field (the numeric keypads have no minus sign).
  const field = optionField(spec);
  return (
    <label className="lab-label min-w-0 [overflow-wrap:anywhere]" data-plugin-option={spec.name}>
      {withUnit(label, spec.unit, locale)}
      <input type={field.type} inputMode={field.inputMode} pattern={field.pattern} className="lab-select mt-2 font-mono tabular-nums aria-invalid:border-danger"
        min={field.type === 'number' ? spec.minimum : undefined} max={field.type === 'number' ? spec.maximum : undefined}
        step={field.type === 'number' ? optionStep(spec) : undefined} value={text} disabled={disabled}
        aria-invalid={check.ok ? undefined : true} aria-describedby={describedBy}
        onChange={(event) => onChange(event.target.value)} />
      {(range || rule) && <span className="mt-1 block text-xs font-normal text-muted-foreground" data-plugin-option-range>
        {range && <>{tx('取值范围')}{locale === 'en' ? ': ' : '：'}<span className="font-mono tabular-nums">{range}</span>{spec.unit ? <> <bdi>{spec.unit}</bdi></> : ''}</>}
        {range && rule ? (locale === 'en' ? '; ' : '，') : ''}{rule && tx(rule)}
      </span>}
      {help}
    </label>
  );
}
