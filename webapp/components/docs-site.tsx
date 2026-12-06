'use client';
import { useEffect, useState } from 'react';
import { docsRoot, type DocsSite } from '@/lib/method-index';
import type { Locale } from '@/lib/i18n/core';
import { apiFetch } from '@/client/task-client';

/**
 * Whether this host serves documentation in the selected language: the local service
 * does once `mkdocs build` has run, and the website publishes it beside the showcase
 * (.github/workflows/pages.yml). Otherwise links go to GitHub.
 */
export function useDocsSite(locale: Locale): DocsSite {
  const [available, setAvailable] = useState<Locale | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    apiFetch(docsRoot(locale), { method: 'HEAD', cache: 'no-store', signal: controller.signal })
      .then(response => {
        if (!controller.signal.aborted) {
          setAvailable(response.ok && (response.headers.get('content-type') ?? '').startsWith('text/html') ? locale : null);
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, [locale]);
  return available === locale ? 'local' : 'github';
}
