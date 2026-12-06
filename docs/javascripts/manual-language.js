/* The two manuals use translated headings. Keep the reader in the same part of
 * the around-ear case when they switch languages. Other chapters keep the
 * manual's usual language links. */
(() => {
  const page = location.pathname.split('/').filter(Boolean).at(-1);
  if (page !== 'user-manual' && page !== 'user-manual.zh-CN') return;

  const anchors = [
    ['8-channel-around-ear-walkthrough', '双耳周-8-导图文案例'],
    ['1-search-for-two-layouts-with-the-same-limits', '1-用同样的限制搜索两套布局'],
    ['2-evaluate-the-saved-positions-under-the-same-conditions', '2-固定坐标用相同条件复评'],
    ['3-read-the-side-by-side-plots-and-scores', '3-看并排图再读分数'],
    ['4-save-the-project-and-reopen-the-comparison', '4-保存项目并重新打开'],
    ['5-export-files-and-open-them-again', '5-导出文件并检查能否打开'],
  ];
  const current = page === 'user-manual' ? 0 : 1;
  const links = document.querySelectorAll('.md-header .md-select__link[hreflang]');

  function matchLocation() {
    let fragment = location.hash.slice(1);
    try {
      fragment = decodeURIComponent(fragment);
    } catch {
      // An invalid escape cannot match either heading.
    }
    const pair = anchors.find(headings => headings[current] === fragment);
    for (const link of links) {
      const target = link.hreflang === 'en' ? 0 : 1;
      const url = new URL(link.href);
      url.hash = pair ? pair[target] : target === current ? location.hash : '';
      link.href = url.href;
      // Use the translated heading directly instead of the theme's sitemap redirect.
      link.target = '_self';
    }
  }

  matchLocation();
  window.addEventListener('hashchange', matchLocation);
})();
