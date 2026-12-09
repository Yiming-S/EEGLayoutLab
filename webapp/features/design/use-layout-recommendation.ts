'use client';

import { useEffect, useRef, useState } from 'react';
import {
  runLayoutRecommendation, type LayoutRecommendationPlan, type LayoutRecommendationResult, type RecommendationProgress,
} from '@/client/layout-recommendation';
import { readTimeLimit } from '@/lib/local-compute';

export function useLayoutRecommendation() {
  const active = useRef<AbortController | null>(null);
  const [isRunning, setRunning] = useState(false);
  const [progress, setProgress] = useState<RecommendationProgress | null>(null);
  const [result, setResult] = useState<LayoutRecommendationResult | null>(null);
  const [error, setError] = useState('');

  useEffect(() => () => {
    active.current?.abort();
    active.current = null;
  }, []);

  async function run(plan: LayoutRecommendationPlan) {
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setRunning(true);
    setError('');
    setResult(null);
    setProgress(null);
    try {
      const finished = await runLayoutRecommendation(plan, {
        signal: controller.signal, onProgress: setProgress, timeLimitSeconds: readTimeLimit(),
      });
      if (active.current === controller) setResult(finished);
    } catch (failure) {
      if (active.current === controller) setError(failure instanceof Error ? failure.message : String(failure));
    } finally {
      if (active.current === controller) {
        active.current = null;
        setRunning(false);
      }
    }
  }

  function stop() {
    active.current?.abort();
    active.current = null;
    setRunning(false);
    setProgress(null);
  }

  return { run, stop, isRunning, progress, result, error };
}
