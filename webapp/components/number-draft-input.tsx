'use client';
import { useEffect, useRef, useState, type InputHTMLAttributes } from 'react';
import { parseBoundedNumber } from '@/lib/number-draft';
import { cn } from '@/lib/utils';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'onChange' | 'min' | 'max'> & {
  value: number;
  min: number;
  max: number;
  integer?: boolean;
  /** Called with each value in bounds as it is typed. */
  onCommit: (value: number) => void;
  /**
   * Whether the field shows its value (true) or text that is none (false), on each change and once more (true) when
   * it unmounts: the actions that use the value are disabled while it is false, so none runs on the last value while
   * the field shows other text (a browser that leaves the field focused when a button is clicked).
   */
  onValidityChange?: (valid: boolean) => void;
};

/**
 * A number field that keeps what is typed while it is no value yet (an emptied field, "5" on the way to "560", "0."
 * on the way to "0.5"), as `TimeLimitField` does: a value in bounds is committed as it is typed, other text is marked
 * invalid (a red border) and the last value stays; leaving the field shows the value again. A value changed elsewhere
 * replaces the typed text.
 */
export function NumberDraftInput({ value, min, max, integer = false, onCommit, onValidityChange, onBlur, className, ...props }: Props) {
  const [draft, setDraft] = useState<{ text: string; value: number } | null>(null);
  const bounds = { min, max, integer };
  const text = draft && draft.value === value ? draft.text : String(value);
  const valid = parseBoundedNumber(text, bounds) !== null;
  const report = useRef(onValidityChange);
  useEffect(() => {
    report.current = onValidityChange;
  });
  useEffect(() => {
    report.current?.(valid);
  }, [valid]);
  useEffect(() => () => report.current?.(true), []);
  return (
    <input
      {...props}
      type="number"
      className={cn(className, 'aria-invalid:border-danger')}
      min={min}
      max={max}
      value={text}
      aria-invalid={valid ? undefined : true}
      onChange={(event) => {
        const next = event.target.value;
        const parsed = parseBoundedNumber(next, bounds);
        if (parsed !== null && parsed !== value) onCommit(parsed);
        setDraft({ text: next, value: parsed ?? value });
      }}
      onBlur={(event) => {
        setDraft(null);
        onBlur?.(event);
      }}
    />
  );
}
