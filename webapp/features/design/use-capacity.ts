'use client';
import { useEffect, useState } from 'react';
import { readCapacity } from '@/client/capacity';
import { requestKey, type CapacityState, type ComputeRequest } from '@/lib/local-compute';

/**
 * The capacity of a search request before it runs (plan 0005 slice 9): only at a spacing other than 4 mm, debounced,
 * and only for the current request; a 4 mm request asks nothing and shows nothing.
 */
export function useCapacity(request: ComputeRequest | null): CapacityState {
  const key = request?.min_spacing_mm ? requestKey(request) : '';
  const [answer, setAnswer] = useState<{ key: string; state: CapacityState }>({ key: '', state: { phase: 'idle' } });
  useEffect(() => {
    if (!key) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      readCapacity(JSON.parse(key) as ComputeRequest, controller.signal)
        .then((state) => { if (!controller.signal.aborted) setAnswer({ key, state }); })
        .catch(() => { /* Aborted: a newer request replaced this one. */ });
    }, 300);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [key]);
  if (!key) return { phase: 'idle' };
  return answer.key === key ? answer.state : { phase: 'checking' };
}
