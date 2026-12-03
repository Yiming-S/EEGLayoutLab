'use client';

import { ArrowUpRight } from 'lucide-react';
import { useLanguage } from '@/components/language-provider';
import { buttonVariants } from '@/components/ui/button';
import { firstLayoutExampleHref } from '@/lib/first-layout-example';

export function FirstLayoutExampleLink({ ar }: { ar: number }) {
  const { tx } = useLanguage();
  return <a href={firstLayoutExampleHref(ar)} className={buttonVariants({ size: 'sm' })}>
    {tx('查看双耳周 8 导示例')}
    <ArrowUpRight aria-hidden className="size-4" />
  </a>;
}
