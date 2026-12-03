'use client';
/* oxlint-disable next/no-html-link-for-pages -- preserve established vinext navigation */

import { useLanguage } from '@/components/language-provider';
import { LayoutCoordinatesDownload } from '@/components/layout-export-menu';
import { SavedLayoutContent } from '@/components/saved-layout-details';
import { SiteHeader } from '@/components/site-header';
import { buttonVariants } from '@/components/ui/button';
import { firstLayoutExampleHref } from '@/lib/first-layout-example';
import { SHOWCASE } from '@/lib/showcase';
import { firstLayoutExampleRecord as record } from './first-layout-example-record';

export function FirstLayoutExample({ ar }: { ar: number }) {
  const { tx } = useLanguage();
  const here = firstLayoutExampleHref(ar);
  const request = record.request;
  const draft = new URLSearchParams({
    draft: '1',
    mode: request.mode,
    r: String(request.region_count),
    masks: request.mask_codes.join(','),
    electrodes: String(request.electrode_count),
    radius: String(request.radius_mm),
    ar: String(ar),
  });

  return <main className="lab-page">
    <SiteHeader current="layout" arPercent={ar} returnHref={here} />
    <div className="lab-container space-y-5 pb-10">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-border pt-7 pb-5">
        <div>
          <h1 className="text-2xl font-semibold tracking-[-0.028em] sm:text-[1.65rem]">{tx('双耳周 8 导布局示例')}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{tx('每侧 4 个电极，每区半径上限 35 mm。')}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <LayoutCoordinatesDownload record={record} />
          {!SHOWCASE && <a className={buttonVariants({ variant: 'outline' })} href={'/design?' + draft}>{tx('用这个设置新建布局')}</a>}
        </div>
      </header>
      <SavedLayoutContent record={record} ar={ar} returnHref={here} example />
    </div>
  </main>;
}
