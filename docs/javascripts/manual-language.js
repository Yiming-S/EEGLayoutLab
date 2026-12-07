/* The two manuals use translated headings. Keep the reader in the same chapter
 * or walkthrough step when they switch languages. Other pages keep the site's
 * usual language links. */
(() => {
  const page = location.pathname.split('/').filter(Boolean).at(-1);
  if (page !== 'user-manual' && page !== 'user-manual.zh-CN') return;

  const anchors = [
    ['1-overview-and-end-to-end-research-workflow', '1-软件定位与端到端科研工作流'],
    ['2-interface-tour-top-bar-navigation-and-workspace-sessions', '2-界面导航顶栏五大板块与本地会话机制'],
    ['top-bar-areas-and-routes', '顶栏五大功能板块速览'],
    ['global-controls-that-never-trigger-recomputation', '三个高频全局交互机制'],
    ['3-scalp-placement-regions-scenario-simulation-profile-and-reference-line-τ', '3-头皮解剖分区代码场景效能画像与参考线对照'],
    ['placement-domains-and-anatomical-region-codes', '布置范围模式与九大预设区域代码'],
    ['core-evaluation-metrics', '核心评分指标'],
    ['4-exploring-findings-the-layout-list-and-the-3d-head-viewer', '4-浏览研究结果布局列表与三维头模详情页'],
    ['findings-findings', '研究结果研究结果--总面积研究findings'],
    ['layout-list-library-and-layout-page-layout', '布局列表library与布局详情页layout'],
    ['5-designing-regional-layouts-layout--region-design', '5-局部区域布局优化设计布局--区域设计design'],
    ['cognitive-scenario-presets-and-fmri-cortical-priors', '认知范式预设与-fmri-脑功能先验'],
    ['layout-sweeps-bottom-of-design', '布局扫描design-页面底部'],
    ['search-on-another-head-design', '在其他头模上搜索design'],
    ['6-importing-custom-coordinates-and-editing-electrodes', '6-外部坐标导入评价与单颗电极微调'],
    ['coordinate-import-layout--coordinate-import-coordinates', '坐标导入布局--坐标导入coordinates'],
    ['electrode-editor-layout--electrode-editor-electrodes', '电极编辑布局--电极编辑electrodes'],
    ['7-comparing-layouts-robustness-studies-and-wearable-sml-hardware-sizing', '7-双方案并排对比稳健性研究与硬件-sml-尺码公差'],
    ['side-by-side-comparison-analysis--compare-layouts-decision', '方案对比分析--方案对比decision'],
    ['compare-simulation-and-geometric-coverage', '比较仿真与几何覆盖排名'],
    ['8-channel-around-ear-walkthrough', '双耳周-8-导图文案例'],
    ['1-search-for-two-layouts-with-the-same-limits', '1-用同样的限制搜索两套布局'],
    ['2-evaluate-the-saved-positions-under-the-same-conditions', '2-固定坐标用相同条件复评'],
    ['3-read-the-side-by-side-plots-and-scores', '3-看并排图再读分数'],
    ['4-save-the-project-and-reopen-the-comparison', '4-保存项目并重新打开'],
    ['5-export-files-and-open-them-again', '5-导出文件并检查能否打开'],
    ['multi-case-batch-studies--wearable-sml-sizing-analysis--robustness-studies-robustness', '稳健性批量研究与穿戴硬件分尺码公差分析--稳健性研究robustness'],
    ['personal-head-from-mri-robustness', '由-mri-构建个人头模robustness'],
    ['8-simulating-cortical-signals-analysis--signal-simulation-reception', '8-皮层信号接收仿真分析--信号仿真reception'],
    ['9-using-recorded-eeg-priors-and-channel-subsets', '9-结合真实采集脑电经验源先验与通道子集筛选'],
    ['step-1--summarize-recordings-locally-eeg-summary', '第一步就地提取频带通道协方差摘要eeg-summary'],
    ['step-2a--fit-a-regional-cortical-prior-prior-for-layout-design', '第二步-a拟合七脑区经验源先验prior用于布局搜索或评价'],
    ['step-2b--select-optimal-k-channel-subsets-analysis--channel-subsets-or-channels', '第二步-b筛选-k-导通道子集分析--通道子集-或-channels'],
    ['10-research-projects-and-reproducible-deliveries-projects--deliveries', '10-研究项目管理与可复现离线交付包projects-与-deliveries'],
    ['11-command-line-automation-quick-reference', '11-命令行全功能速查与自动化脚本示例'],
    ['8-electrode-cli-recipe-example-4', '8-导命令行示例示例-4'],
    ['12-frequently-asked-questions-faq', '12-常见问题解答faq'],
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
