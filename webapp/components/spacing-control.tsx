'use client';
import { useLanguage } from '@/components/language-provider';
import { cn } from '@/lib/utils';
import {
  DEFAULT_SPACING_MM,
  MAX_SPACING_MM,
  presetFieldsLabel,
  SPACING_FIELD_STEP_MM,
  SPACING_PRESET_NOTE,
  SPACING_PRESETS,
  type SpacingChoice,
  type SpacingFields,
} from '@/lib/spacing';

/** The minimum spacing a request asks for, shown on its own line (plan 0005 slice 9). */
export function spacingResultText(choice: SpacingChoice) {
  if (!choice.ok) return null;
  if (choice.spacing === DEFAULT_SPACING_MM) return '最小电极间距：4 mm（默认）';
  return choice.sum !== null && choice.sum !== choice.spacing
    ? `直径与间隙之和${choice.sum} mm，向上取到最小电极间距${choice.spacing} mm。`
    : `最小电极间距：${choice.spacing} mm`;
}

/**
 * Electrode diameter plus edge gap, which give the minimum spacing (plan 0005 slice 9): the smallest of 4, 6, 8, 10 and
 * 12 mm not below their sum. Empty fields are the default 4 mm; a sum above 12 mm is refused and blocks running. The
 * presets are labelled by the spacing they give and fill in example dry-electrode diameters with a 2 mm gap.
 */
export function SpacingControl({ fields, choice, onChange, disabled = false, className }: {
  fields: SpacingFields;
  choice: SpacingChoice;
  onChange: (fields: SpacingFields) => void;
  disabled?: boolean;
  className?: string;
}) {
  const { tx } = useLanguage();
  const result = spacingResultText(choice);
  const input = (key: keyof SpacingFields, label: string) => (
    <label className="lab-label text-xs">
      {tx(label)}
      <input
        className="lab-select mt-1 font-mono tabular-nums aria-invalid:border-danger"
        type="number"
        inputMode="decimal"
        min={0}
        max={MAX_SPACING_MM}
        step={SPACING_FIELD_STEP_MM}
        placeholder="—"
        value={fields[key]}
        disabled={disabled}
        aria-invalid={!choice.ok || undefined}
        data-spacing-field={key}
        onChange={(event) => onChange({ ...fields, [key]: event.target.value })}
      />
    </label>
  );
  return (
    <fieldset className={cn('space-y-1.5', className)} data-spacing-control data-spacing={choice.ok ? choice.spacing : 'invalid'}>
      <legend className="block text-xs font-medium text-foreground">{tx('电极直径与最小间距')}</legend>
      <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        {SPACING_PRESETS.map((preset) => {
          const active = fields.diameter === preset.fields.diameter && fields.gap === preset.fields.gap;
          return (
            <button
              key={preset.id}
              type="button"
              disabled={disabled}
              aria-pressed={active}
              data-spacing-preset={preset.spacing}
              onClick={() => onChange({ ...preset.fields })}
              className={cn(
                'rounded-lg border px-1.5 py-1.5 text-center text-xs font-medium transition-colors',
                active ? 'border-primary bg-primary/10 text-primary' : 'border-border bg-card text-ink-soft hover:border-foreground/30',
              )}
            >
              <span className="block">{tx(preset.label)}</span>
              {preset.fields.diameter && <span className="block font-mono text-[10px] font-normal text-muted-foreground tabular-nums">{tx(presetFieldsLabel(preset.fields))}</span>}
            </button>
          );
        })}
      </div>
      <div className="grid grid-cols-2 gap-2">
        {input('diameter', '电极直径 (mm)')}
        {input('gap', '边缘间隙 (mm)')}
      </div>
      {result && <p className="text-xs font-medium text-foreground" data-spacing-result aria-live="polite">{tx(result)}</p>}
      {!choice.ok && <p role="alert" className="text-xs text-danger">{tx(choice.message)}</p>}
      <p className="text-[11px] leading-4 text-muted-foreground">
        {tx('最小电极间距指电极中心之间的直线距离，取不小于“直径＋间隙”的最小可选值（4、6、8、10、12 mm）；两项留空为默认4 mm。')} {tx(SPACING_PRESET_NOTE)}
      </p>
    </fieldset>
  );
}
