'use client';
import { useState, type InputHTMLAttributes } from 'react';
import { parseBoundedNumber } from '@/lib/number-draft';

type Props = Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'value' | 'onChange' | 'min' | 'max'> & {
  value: number;
  min: number;
  max: number;
  integer?: boolean;
  /** Called with each value in bounds as it is typed. */
  onCommit: (value: number) => void;
};

/**
 * A number field that keeps what is typed while it is no value yet (an emptied field, "5" on the way to "560", "0."
 * on the way to "0.5"), as `TimeLimitField` does: a value in bounds is committed as it is typed, other text is marked
 * invalid and the last value stays; leaving the field shows the value again. A value changed elsewhere replaces the
 * typed text.
 */
export function NumberDraftInput({ value, min, max, integer = false, onCommit, onBlur, ...props }: Props) {
  const [draft, setDraft] = useState<{ text: string; value: number } | null>(null);
  const bounds = { min, max, integer };
  const text = draft && draft.value === value ? draft.text : String(value);
  return (
    <input
      {...props}
      type="number"
      min={min}
      max={max}
      value={text}
      aria-invalid={parseBoundedNumber(text, bounds) === null ? true : undefined}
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
