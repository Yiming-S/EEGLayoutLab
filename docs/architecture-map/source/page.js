const D = JSON.parse(document.getElementById('data').textContent);
let lang = 'en';
try { lang = localStorage.getItem('arch-lang') || (/^zh/i.test(navigator.language || '') ? 'zh' : 'en'); } catch (e) {}
const L = pair => pair[lang === 'zh' ? 0 : 1];
const fmt = n => n.toLocaleString('en-US');

const TEXT = {
  title: ['EEGLayoutLab 结构框图', 'EEGLayoutLab architecture map'],
  lede: ['EEGLayoutLab 帮研究者设计集中在头皮小区域里、也可以用更少电极的脑电（EEG）布局，并用三项分数说明它相对标准 64 导保留了多少信息。这张结构图对应 {v}：点任何方块进入它，可以一直走到单个文件。',
         'EEGLayoutLab helps researchers design EEG electrode layouts packed into small scalp regions, optionally with fewer electrodes, and reports with three scores how much they keep of the standard 64-channel cap. This is the map of {v}: select any block to enter it, down to a single file.'],
  map: ['模块分层图', 'Modules by layer'],
  mapsub: ['从上往下读：人从入口进来，请求交给本机服务排队，由独立进程计算，最底下是模型数据。箭头旁写的是两层之间怎么传递。点方块进入该模块。分层按职责画；谁导入谁以下面的表为准（例如 core 会用到 schemas 的 jsjson）。', 'Read from the top: people come in through the entrances, the local service queues the request, separate processes compute, and the model data lie at the bottom. Each arrow says how two layers talk. Select a block to enter that module. Layers are drawn by responsibility; the table below is the authority on imports (core, for example, uses jsjson of schemas).'],
  tabMod: ['模块说明', 'Module'], tabFlow: ['主要流程', 'Flows'],
  pick: ['在左边点一个方块，这里显示它的职责、主要组成和依赖。', 'Select a block on the left to read its job, its main parts and its imports.'],
  parts: ['主要组成', 'Main parts'], imports: ['它导入的模块', 'It imports'], importedBy: ['导入它的模块', 'Imported by'],
  facts: ['代码里的事实', 'Facts from the code'], files: ['个文件', 'files'], lines: ['行', 'lines'],
  flowHint: ['选一条流程，再点其中一步：结构图会亮起这一步经过的模块。', 'Pick a flow, then one of its steps: the map lights up the modules that step passes through.'],
  all: ['全部步骤', 'All steps'],
  dep: ['模块之间谁导入谁', 'Which module imports which'],
  depsub: ['行导入列，数字是有导入关系的文件对数（由源码统计）。科学代码单向依赖：core 只用 compat 和 schemas，不认识文件、队列和服务；越往右下越靠近用户。', 'A row imports a column; a number counts pairs of files, one importing the other, inside the Python package (counted from the source). The science depends one way: core uses only compat and schemas and knows nothing of files, queues or the service; the lower right is closer to the user.'],
  store: ['东西放在哪里', 'Where things are kept'],
  storesub: ['代码、模型数据、计算结果和你的工作各在各的地方，互不混放。', 'Code, model data, computed results and your own work each have their own place.'],
  tiers: ['怎样保证它一直是对的', 'How it is kept correct'],
  tierssub: ['从本机推送前到正式发布，检查一层比一层重。', 'From before a push to a release, each tier of checks is heavier than the last.'],
  foot: ['依据 EEGLayoutLab（{v}）的源码整理：模块、文件、流程和 HTTP 对应关系的说明是手写的；导入、启动进程和读写文件的关系由程序从源码中提取。文件数与行数只计 Git 跟踪的源码，不含测试。页面随文档一起重新生成。', 'Compiled from the source of EEGLayoutLab ({v}): what a module, a file, a flow and an HTTP link are for is written by hand; imports, process starts and file reads are extracted from the source by program. File and line counts cover Git-tracked source without tests. The page is rebuilt with the documentation.'],
};
const STATS = [
  [() => D.own.versions.version, ['版本', 'version'], () => 'pyproject.toml · Python ' + D.own.versions.python],
  [() => fmt(D.totals.py[0]), ['Python 源文件', 'Python source files'], () => fmt(D.totals.py[1]) + (lang === 'zh' ? ' 行' : ' lines')],
  [() => fmt(D.totals.web[0]), ['界面源文件', 'interface source files'], () => fmt(D.totals.web[1]) + (lang === 'zh' ? ' 行' : ' lines') + ' · React ' + D.own.versions.web.react + ' · three ' + D.own.versions.web.three],
  [() => fmt(D.totals.tests[0]), ['测试文件', 'test files'], () => fmt(D.totals.tests[1]) + (lang === 'zh' ? ' 行' : ' lines')],
  [() => String(Object.keys(D.own.closures.workers).length), ['种计算进程', 'kinds of worker'], () => 'workers/closures.json'],
  [() => String(D.own.surface.top_commands.length), ['条命令', 'commands'], () => (lang === 'zh' ? '顶层命令，另有 version · 命令表共 ' + D.own.surface.commands.length + ' 项' : 'top-level, plus version · ' + D.own.surface.commands.length + ' entries in the command table') + ' · public-surface.json'],
  [() => String(D.own.surface.formats.length), ['种数据格式', 'data formats'], () => 'public-surface.json'],
  [() => String(D.own.packages.list.length), ['个数据包', 'data packages'], () => 'data/packages.json'],
];
const IDEAS = [
  [['只在你的电脑上运行', 'Runs on your own computer'], ['网页端由本机的 eeglayoutlab serve 提供，服务只绑定 127.0.0.1；每次启动生成一个启动令牌，浏览器用它换得会话 cookie，写操作还要带上从 health 取得的写入令牌（防 CSRF）。', 'The browser interface is served by eeglayoutlab serve on your machine; the service binds to 127.0.0.1 only; each launch makes a launch token, which the browser exchanges for a session cookie, and every write also carries the write token (against CSRF) read from health.']],
  [['同一个问题只算一次', 'One question is computed once'], ['每个结果的缓存键是 SHA-256(请求 + 身份)，身份写明计算代码、数据包内容，多数种类还有运行环境。任何一项变了就是新键；没变就直接取已保存的 cache.json。', 'Each result is keyed by SHA-256(request + identity), where the identity names the computing code, the content of the data packages and, for most kinds, the runtime. A change in any of them gives a new key; otherwise the saved cache.json is returned.']],
  [['科学代码与外壳分开', 'Science apart from the shell'], ['core 只做数进数出的计算，不读文件；adapters 负责读写，forward 提供前向场，workflows 把它们串成用例。界面、队列和命令行都在这之上。', 'core computes numbers from numbers and reads no file; adapters read and write, forward supplies the forward fields, workflows join them into use cases. The interface, the queue and the command line stand above.']],
];
const LAYERS = [
  { id: 'enter', hue: 'enter', name: ['入口', 'Entrances'], note: ['三种用法：浏览器里点、终端里敲命令、在自己的 Python 脚本里调用。第三方还能写插件。', 'Three ways in: the browser, the terminal, your own Python script. Third parties can also write plugins.'],
    groups: [
      { label: ['webapp/', '网页端 · React 19、Three.js、TypeScript', 'Browser interface · React 19, Three.js, TypeScript'], mods: ['webapp-app', 'webapp-features', 'webapp-components', 'webapp-client', 'webapp-viewer', 'webapp-lib', 'webapp-contracts', 'webapp-public', 'webapp-build'] },
      { mods: ['cli', 'api', 'plugins'] } ],
    next: ['浏览器 → HTTP /api（JSON）→ 本机服务。命令行自己启动计算进程，Python API 在调用者的进程里直接计算，两者都不经过队列。', 'Browser → HTTP /api (JSON) → local service. The command line starts workers itself and the Python API computes in the caller’s process; neither goes through the queue.'] },
  { id: 'service', hue: 'service', name: ['本机服务与任务', 'Local service and jobs'], note: ['接收请求、检查格式、算出键、排队，并保存可复用的结果。', 'Receives requests, checks their format, forms the key, queues the work and keeps reusable results.'],
    groups: [{ mods: ['server', 'jobs', 'schemas', 'contracts'] }],
    next: ['任务都进同一个队列，再分到两条车道：搜索车道只跑半径搜索，评价车道跑坐标评价、电极编辑和信号仿真；每条车道同时只跑一个任务。另一条车道正在计算时，要可用内存够才启动。搜索、评价和编辑的请求经 stdin 传入，进度和结果按行以 JSON 从 stdout 返回（信号仿真用请求文件）。', 'All tasks join one queue and are dispatched to two lanes: the search lane runs radius searches only, the evaluation lane runs coordinate evaluation, the electrode editor and signal simulation; each lane runs one job at a time, and starts beside the other only when enough memory is available. Search, evaluation and editor requests arrive on stdin, and progress and results return as JSON lines on stdout (signal simulation uses a request file).'] },
  { id: 'worker', hue: 'worker', name: ['计算进程', 'Workers'], note: ['每次计算都在服务之外的独立 Python 进程里完成：评价算完即退出，搜索进程会保留约两分钟以便接着算下一次。在服务和命令行里，插件也只在这里运行。', 'Each calculation runs in a Python process separate from the service: an evaluation’s process exits when done, a search’s stays for about two minutes to take the next search. In the service and the command line, plugins run only here.'],
    groups: [{ mods: ['workers'] }],
    next: ['进程只管参数、协议和线程数，计算本身调用用例。', 'A worker holds only arguments, protocol and thread settings; the calculation is a call to a use case.'] },
  { id: 'use', hue: 'use', name: ['用例', 'Use cases'], note: ['把“读数据 → 取前向场 → 评分或搜索 → 组装结果”串成一件完整的事。layout_files 和 figures 由命令行、Python API 和本机服务（坐标导入与导出）在各自的进程里直接调用，没有计算进程导入它们。', 'Joins “read data → get forward fields → score or search → assemble the result” into one complete job. layout_files and figures are called directly, in their own process, by the command line, the Python API and the local service (coordinate import and export); no worker imports them.'],
    groups: [{ mods: ['workflows', 'layout_files', 'figures'] }],
    next: ['用例调用下面的科学代码。', 'Use cases call the science below.'] },
  { id: 'science', hue: 'science', name: ['科学核心', 'Science'], note: ['分数、几何、搜索和仿真的算法，以及它们需要的前向场和文件读写。', 'The algorithms of scores, geometry, search and simulation, with the forward fields and file formats they need.'],
    groups: [
      { label: ['core/ · compat/', '数进数出，不读文件', 'numbers in, numbers out, no files'], mods: ['core.metrics', 'core.search', 'core.geometry', 'core.evaluation', 'core.simulation', 'core.models', 'core.decision', 'core.recordings', 'core.base', 'compat'] },
      { label: ['forward/ · adapters/', '前向场与读写', 'forward fields, reading and writing'], mods: ['forward', 'adapters.formats', 'adapters.extensions', 'adapters.base'] } ],
    next: ['读取模型数据前逐个核对 SHA-256。', 'Model data are checked by SHA-256 before they are read.'] },
  { id: 'data', hue: 'data', name: ['模型数据', 'Model data'], note: ['头模、前向场和预先算好的表，以数据包的形式安装，只读。', 'Head models, forward fields and precomputed tables, installed as read-only data packages.'],
    groups: [{ mods: ['data-tools', 'data-packages', 'configs'] }] },
  { id: 'eng', hue: 'eng', name: ['工程保障', 'Engineering around it'], note: ['不参与计算，但保证软件能安装、可复现、不出错。', 'Takes no part in a calculation, but keeps the software installable, reproducible and correct.'],
    groups: [{ mods: ['tests', 'ci', 'githooks', 'packaging', 'scripts', 'examples', 'docs-site', 'design-docs'] }] },
];
const FLOWS = [
  { name: ['在浏览器里算一次', 'A calculation from the browser'], steps: [
    [['webapp-features', 'webapp-components'], ['在页面上填好参数（例如 /design），页面的控制器组装请求。', 'You fill in a page (for example /design); its controller builds the request.']],
    [['webapp-client'], ['task-client 向本机服务发送 POST /api/<任务种类>/jobs；任务种类有四个：local-compute（半径搜索）、design-evaluation、electrode-editor、source-reception。', 'task-client sends POST /api/<task kind>/jobs to the local service; there are four task kinds: local-compute (the radius search), design-evaluation, electrode-editor, source-reception.']],
    [['server', 'schemas'], ['服务检查访问权限和大小，用 schemas 把请求规范化。', 'The service checks access and size, and schemas canonicalize the request.']],
    [['jobs'], ['算出键 = SHA-256(请求 + 身份)。已有 cache.json 就直接返回，不再计算。', 'The key is SHA-256(request + identity). If a cache.json exists it is returned and nothing is computed.']],
    [['jobs'], ['否则写入工作区的队列（一个队列）；任务按提交顺序派发到搜索或评价车道，只会越过车道正忙的更早任务。', 'Otherwise the task joins the workspace queue (one queue); tasks are dispatched in order to the search or evaluation lane and overtake only older tasks whose lane is busy.']],
    [['workers'], ['把请求交给一个独立的计算进程（多数种类经 stdin 传入）。', 'The request goes to a separate worker process (on stdin for most kinds).']],
    [['workflows', 'adapters.base', 'forward', 'core.metrics', 'core.search'], ['用例读取核对过的模型数据、取前向场，再由 core 评分或搜索。', 'The use case reads verified model data and the forward fields, then core scores or searches.']],
    [['jobs'], ['计算结束后校验结果，把 cache.json 原子地写入数据目录：只写一次，不覆盖已有的有效结果。', 'When the calculation ends the result is validated and cache.json is published atomically to the data directory: once, and never over a valid one.']],
    [['webapp-client', 'webapp-features', 'webapp-viewer'], ['浏览器轮询任务状态，显示分数、图表和三维头模。', 'The browser polls the task and shows scores, charts and the 3D head.']],
  ]},
  { name: ['给一套布局打三项分数', 'Scoring a layout'], steps: [
    [['workflows'], ['坐标评价用例收到 8 到 64 个电极坐标。', 'The evaluation use case receives 8 to 64 electrode coordinates.']],
    [['forward', 'adapters.base'], ['取前向场：电极都在候选前向库里时，直接读取库中对应的行；否则用头皮节点表（每个电极三行重心插值）；再不行才用 SimNIBS 直接做有限元求解。', 'Forward fields: rows of the candidate bank when every point is in it; else the scalp-node table (three barycentric rows per electrode); a direct SimNIBS FEM solve only as the last resort.']],
    [['core.metrics'], ['噪声模型：一个物理噪声水平，在 standard64 上校准到 20 dB。', 'Noise model: one physical noise level, calibrated to 20 dB at standard64.']],
    [['core.metrics'], ['R_field：这套电极还能重建多少 standard64 的干净头皮电场。', 'R_field: how much of the clean standard64 scalp field the layout can still reconstruct.']],
    [['core.metrics'], ['R_sens：保留得最差的 10% 皮层（按面积）平均还剩多少双极幅度。', 'R_sens: how much bipolar amplitude is left, on average, over the worst-retained 10% of cortex (by area).']],
    [['core.metrics'], ['R_loc：单个源的定位效用还剩多少（误差 50 mm 以上记 0）。', 'R_loc: how much single-source localization utility is left (an error of 50 mm or more counts 0).']],
    [['core.evaluation', 'workflows'], ['可选：稳健性评价（电极脱落、各电极噪声不均、帽子重新佩戴后还能保留多少电场）；另可指定颅骨电导率情景或另一个头模，这时三项分数都在失配条件下重算。', 'Optional: the robustness block (how much field survives dropped electrodes, unequal electrode noise and a re-placed cap); a skull-conductivity scenario or another head may also be named, and then all three scores are recomputed under that mismatch.']],
    [['workflows', 'webapp-lib', 'webapp-components'], ['三项都以 standard64 为 1；界面取三者的最小值 G，与你设定的场景参考线 τ 比较。', 'All three take standard64 as 1; the interface compares their minimum G with the scenario reference line τ you set.']],
  ]},
  { name: ['自动搜索一套布局', 'Searching for a layout'], steps: [
    [['workflows', 'core.geometry'], ['建立搜索域：头皮曲面、候选前向库、区域贴片和半径上限。', 'Build the domain: scalp surface, candidate bank, region patches and the radius cap.']],
    [['core.search'], ['选出多组分散的区域中心，多起点筛选，逐轮淘汰留下最好的。', 'Pick diverse region-centre combinations and screen many starts by successive halving.']],
    [['core.search', 'core.metrics'], ['逐个交换电极直到无法改进；评分引擎用已证明的上界跳过不可能更好的候选。', 'Exchange one electrode at a time until nothing improves; the scoring engine skips candidates a proved bound rules out.']],
    [['core.search'], ['整体移动区域中心、修复越界的电极、成对交换挤在一起的电极。', 'Shift region centres jointly, repair electrodes left outside, and swap tightly packed pairs.']],
    [['core.search'], ['用完 12,000,000 单位的计算量预算或到达时间上限即停。', 'Stop at the work budget of 12,000,000 units or at the deadline.']],
    [['workflows', 'core.metrics'], ['在定下的坐标上再算 R_loc，得到完整结果。', 'R_loc is then evaluated on the frozen coordinates to complete the result.']],
  ]},
  { name: ['命令行与 Python API', 'Command line and Python API'], steps: [
    [['cli'], ['eeglayoutlab evaluate / search / study 读取参数和输入文件。', 'eeglayoutlab evaluate / search / study read their arguments and input files.']],
    [['cli', 'schemas', 'jobs'], ['组装规范请求，按 jobs.runtime 的规则选定计算用的解释器。', 'The canonical request is built and the compute interpreter chosen by the rule of jobs.runtime.']],
    [['workers'], ['启动计算进程；结果写成 --out-dir 下的运行文件，不写服务的记录。', 'A worker computes; the result is written as a run file under --out-dir, with no service record.']],
    [['api', 'workflows'], ['Python API 则在调用者自己的进程里运行用例，返回字典；不生成键，不写记录，也不查已保存的结果。', 'The Python API runs the use case in the caller’s own process and returns a dictionary; it forms no key, writes no record and looks up no stored result.']],
    [['layout_files', 'adapters.formats', 'figures'], ['design 把坐标文件读成一份设计 JSON；export 把设计或搜索结果导出为 BIDS、MNI、MNE、EEGLAB 文件或 SVG 图。', 'design reads coordinate files into a design JSON; export writes a design or a search run as BIDS, MNI, MNE, EEGLAB files or an SVG figure.']],
  ]},
  { name: ['使用第三方插件', 'Using a third-party plugin'], steps: [
    [['plugins'], ['作者为三类插件之一（噪声模型、布局指标、坐标格式）写一个类，符合对应的协议，并声明为入口点。', 'An author writes a class for one of three kinds of plugin (noise model, layout metric, coordinate format), matching its protocol, and declares it as an entry point.']],
    [['cli'], ['把它装进计算用的解释器，再用 eeglayoutlab plugins enable 启用（启用即同意运行它的代码）。', 'It is installed into the computing interpreter and enabled with eeglayoutlab plugins enable (enabling is the consent to run its code).']],
    [['plugins', 'cli'], ['用一致性套件检查已启用的插件：eeglayoutlab plugins check。', 'The conformance kit checks the enabled plugin: eeglayoutlab plugins check.']],
    [['jobs', 'workers', 'adapters.extensions'], ['探针进程先不导入插件，从文件读出它的模块和依赖；再在自己的进程里加载一次、读出声明，形成它的身份。', 'A probe process first reads the plugin’s modules and dependencies from its files without importing it, then loads it once in its own process and reads its declaration; together these form its identity.']],
    [['workers', 'adapters.extensions'], ['在服务和命令行里，插件只在计算进程中加载和运行；结果的身份写明用了哪个噪声或指标插件（格式插件记在坐标来源里，不进入键）。', 'In the service and the command line a plugin is loaded and run only inside a worker; the result’s identity names the noise or metric plugin used (a format plugin is recorded with the coordinate source, outside the key).']],
  ]},
  { name: ['安装软件和模型数据', 'Installing the software and data'], steps: [
    [['packaging', 'scripts'], ['一行命令（install.sh）或 Conda 安装应用。', 'One command (install.sh) or Conda installs the application.']],
    [['cli', 'data-tools'], ['eeglayoutlab data install 下载 base 和 scalp-node-table，逐个文件核对 SHA-256。', 'eeglayoutlab data install downloads base and scalp-node-table and checks the SHA-256 of every file.']],
    [['data-packages'], ['数据包以只读方式放在数据目录的 packages/<名称>/<版本>/ 下。', 'Each package is left read-only under packages/<name>/<version>/ in the data directory.']],
    [['cli', 'examples'], ['doctor --smoke 和 examples run 用示例 1、2、4 对照期望值（误差 1e-6 以内）；装了示例 3 的头模时 examples run 也跑示例 3。', 'doctor --smoke and examples run compare examples 1, 2 and 4 with the expected values (within 1e-6); examples run adds example 3 when its heads are installed.']],
    [['cli', 'server'], ['quickstart 或 serve 启动本机服务并打开浏览器。', 'quickstart or serve starts the local service and opens the browser.']],
  ]},
  { name: ['一次推送到 main 之后', 'After a push to main'], steps: [
    [['githooks', 'tests'], ['推送之前，本机的推送门禁 .githooks/push_gate.py（由 pre-push 钩子运行）只在推送会更新 main 时起作用：把被推送的提交检出到单独的工作树，运行界面检查（类型、lint、test:fast、构建）和与 Fast checks 范围相同的 Python 测试（不含需要数据包或原生运行环境的测试），再比较装与不装示例插件时的界面构建产物。不通过就不推送；EEG_SKIP_PUSH_GATE=1 可跳过一次。', 'Before the push leaves, the local push gate .githooks/push_gate.py (run by the pre-push hook) acts only on a push that updates main: it checks the pushed commit out in its own worktree, runs the interface checks (types, lint, test:fast, build) and the same Python tests as Fast checks (those that need neither the data packages nor the native runtime), then compares the interface build with and without the example plugins. A failure stops the push; EEG_SKIP_PUSH_GATE=1 skips the gate once.']],
    [['ci', 'tests', 'webapp-build', 'scripts'], ['.github/workflows/checks.yml（Fast checks）在每次推送和每个拉取请求上运行，不带科学数据：界面作业做类型检查、lint、test:fast 和构建；Python 作业运行不需要数据包和原生运行环境的全部测试（排除 data_bundle 与 native_runtime 标记），再用 scripts/plugin_examples.py bundle 做同样的构建产物比较。', '.github/workflows/checks.yml (Fast checks) runs on every push and pull request, without the scientific data: the interface job checks types, lints, runs test:fast and builds; the Python job runs every test that needs neither the data packages nor the native runtime (markers data_bundle and native_runtime excluded), then makes the same bundle comparison with scripts/plugin_examples.py bundle.']],
    [['ci', 'docs-site', 'scripts'], ['.github/workflows/docs.yml 同时运行：先用 scripts/architecture_map.py --write --committed 按这个提交重新生成这张结构图（失败只给警告，改用已提交的页面），再用 mkdocs build --strict 构建文档站（有警告即失败），并把 mike 的版本化发布演练到一个不推送的临时分支。', '.github/workflows/docs.yml runs alongside: it first rebuilds this architecture map from the commit with scripts/architecture_map.py --write --committed (a failure only warns and the committed page is used), then builds the documentation site with mkdocs build --strict (a warning fails it) and rehearses the versioned deployment with mike into a throwaway branch that is not pushed.']],
    [['ci', 'webapp-build', 'docs-site', 'scripts'], ['.github/workflows/pages.yml（Website）只在这次推送的 Fast checks 成功之后才开始（也可手动运行），并检出 Fast checks 跑过的那个提交：npm run build:showcase 构建只读展示版；结构图按该提交重新生成后，文档建到 /docs/ 下（分支 docs-versions 存在时，已发布版本的文档取自它，main 的文档放在 /docs/dev/）；scripts/docs_links.py 转发不带版本的 /docs/ 地址并检查展示版指向文档的链接。', '.github/workflows/pages.yml (Website) starts only after Fast checks succeeded for this push (or by hand) and checks out the commit Fast checks ran on: npm run build:showcase builds the read-only showcase; the architecture map is rebuilt from that commit, then the documentation is built under /docs/ (when the branch docs-versions exists, released versions come from it and main goes to /docs/dev/); scripts/docs_links.py forwards the /docs/ addresses without a version and checks the showcase’s links to the documentation.']],
    [['ci', 'scripts'], ['同一个工作流接着运行 scripts/conda_channel.py：把已公开发布版本的 Conda 包放到 /conda/，并生成 install.sh 和 environment.yml；随后把整个网站部署到 GitHub Pages。', 'The same workflow then runs scripts/conda_channel.py, which puts the Conda packages of the published releases under /conda/ and writes install.sh and environment.yml; the whole site is then deployed to GitHub Pages.']],
    [['ci', 'data-packages', 'data-tools', 'tests', 'examples'], ['.github/workflows/data.yml（Data tier）在每次推送到 main 时和每晚运行：从缓存取默认数据集（base 和 scalp-node-table），缓存里没有就按 data/packages.json 中的地址用 eeglayoutlab data install 安装；然后运行 eeglayoutlab data verify、带 data_bundle 标记的真实数据测试，并用 eeglayoutlab examples run --skip-cross-head 把示例 1、2、4 与 examples/expected.json 对照。数据取不到时作业摘要写 NOT READY，不算通过。', '.github/workflows/data.yml (Data tier) runs on every push to main and nightly: it restores the default data set (base and scalp-node-table) from the cache, or installs it with eeglayoutlab data install from the addresses in data/packages.json; then it runs eeglayoutlab data verify, the real-data tests marked data_bundle, and eeglayoutlab examples run --skip-cross-head, which compares examples 1, 2 and 4 with examples/expected.json. When the data cannot be had, the job summary says NOT READY, which is not a pass.']],
  ]},
  { name: ['打版本标签之后', 'After a version tag'], steps: [
    [['ci'], ['推送一个 v* 标签会启动 .github/workflows/release.yml 和 .github/workflows/package.yml；checks.yml 和 docs.yml 对任何推送都运行，所以也在标签上各跑一遍。', 'Pushing a v* tag starts .github/workflows/release.yml and .github/workflows/package.yml; checks.yml and docs.yml run on any push, so they run on the tag too.']],
    [['ci', 'packaging'], ['release.yml 的 conda-packages 作业用 rattler-build 构建两个 Conda 包：cortech（linux-64 和 osx-arm64 各一个，配方 packaging/conda-forge/cortech/recipe.yaml）和 eeglayoutlab（与平台无关，只在 Linux 上构建，配方 packaging/conda-forge/eeglayoutlab/recipe.yaml）。', 'The conda-packages job of release.yml builds two Conda packages with rattler-build: cortech (one each for linux-64 and osx-arm64, recipe packaging/conda-forge/cortech/recipe.yaml) and eeglayoutlab (platform-independent, built on Linux only, recipe packaging/conda-forge/eeglayoutlab/recipe.yaml).']],
    [['ci', 'webapp-build'], ['release.yml 的 web-bundles 作业先做类型检查和 lint，再运行 npm run build 和 npm run build:showcase，把界面（webapp/dist/client）和只读展示版各打成一个归档并附 SHA-256 文件，同时生成第三方网页许可清单。', 'The web-bundles job of release.yml checks types and lints, then runs npm run build and npm run build:showcase, archives the interface (webapp/dist/client) and the read-only showcase, each with a SHA-256 file, and writes the notice of third-party web licences.']],
    [['ci', 'docs-site', 'scripts'], ['release.yml 的 versioned-docs 作业先重新生成结构图，运行 mkdocs build --strict，再用 mike 把这个版本的文档（版本号取前两段，如 1.1，并设为 latest）推送到分支 docs-versions 的 docs/ 下；pages.yml 下次构建网站时从这个分支取用。', 'The versioned-docs job of release.yml rebuilds the architecture map, runs mkdocs build --strict, then uses mike to push this version of the documentation (named by its first two numbers, such as 1.1, and aliased latest) under docs/ of the branch docs-versions; pages.yml takes it from that branch the next time it builds the website.']],
    [['ci'], ['以上三个作业都成功后，release.yml 的 draft-release 作业收集 Conda 包、归档和校验文件，加上 THIRD_PARTY_NOTICES.md 和 CITATION.cff，生成 SHA256SUMS.txt，并创建 GitHub Release 草稿。维护者检查并发布草稿之前，没有任何内容公开。', 'When those three jobs have succeeded, the draft-release job of release.yml gathers the Conda packages, the archives and the checksum files, adds THIRD_PARTY_NOTICES.md and CITATION.cff, writes SHA256SUMS.txt and creates a draft GitHub Release. Nothing is public until the maintainer reviews and publishes the draft.']],
    [['ci', 'packaging', 'data-packages', 'examples', 'cli', 'plugins'], ['package.yml 在同一个标签上另行构建这两个包，把它们装进仓库检出之外的全新环境，装好默认数据集后运行示例 1、2、4（eeglayoutlab examples run --skip-cross-head）、eeglayoutlab doctor --smoke 和 eeglayoutlab quickstart --no-browser，再安装、启用并检查三个示例插件。', 'On the same tag package.yml builds the two packages again, installs them into a fresh environment outside any checkout and, with the default data set in place, runs examples 1, 2 and 4 (eeglayoutlab examples run --skip-cross-head), eeglayoutlab doctor --smoke and eeglayoutlab quickstart --no-browser, then installs, enables and checks the three example plugins.']],
    [['ci', 'scripts'], ['安装路线：标签上的 .github/workflows/install.yml（Install routes）在 Release 发布之前会失败，因为它要下载这个版本发布的网页端，发布后重跑即可（见 docs/release-checklist.md）。Release 公开后手动运行 pages.yml，scripts/conda_channel.py 把新版本的 Conda 包放进网站的 /conda/ 并重新生成 install.sh 和 environment.yml；再手动运行 .github/workflows/application.yml，从公开网站真实安装一遍。', 'Install routes: .github/workflows/install.yml (Install routes) on the tag fails until the Release is published, because it downloads the web interface this version publishes; rerun it afterwards (see docs/release-checklist.md). Once the Release is public, run pages.yml by hand: scripts/conda_channel.py puts the new version’s Conda packages under /conda/ of the website and writes install.sh and environment.yml again; then run .github/workflows/application.yml by hand, which installs from the public site.']],
  ]},
];
const PLACES = [
  [['代码树', 'Code tree'], ['src/eeglayoutlab/  ·  site-packages/eeglayoutlab/', ''], [
    ['全部 Python 代码。', 'All the Python code.'],
    ['随包资源：配置、Ernie 图谱与曲面、数据包索引、示例输入。', 'Package resources: configurations, the Ernie atlas and surfaces, the package index, example inputs.'],
    ['计算进程用到的模块和资源的摘要，就是缓存键里的“代码”。', 'The digests of the modules and resources a worker uses are the “code” of a cache key.']]],
  [['数据目录', 'Data directory'], ['$EEGLAYOUTLAB_DATA_DIR  ·  ~/Library/Application Support/EEGLayoutLab  ·  ~/.local/share/eeglayoutlab', ''], [
    ['packages/<名称>/<版本>/：安装好的数据包，只读。', 'packages/<name>/<version>/: installed data packages, read-only.'],
    ['results/<记录种类>/<键>/cache.json：计算结果。四个任务种类写出五种记录：半径搜索（网址里叫 local-compute）写 radius-search，信号仿真按版本写 source-reception 或 source-reception-v2，另两种同名。', 'results/<record kind>/<key>/cache.json: computed results. The four task kinds write five kinds of record: the radius search (local-compute in the URL) writes radius-search, signal simulation writes source-reception or source-reception-v2 by version, the other two keep their name.'],
    ['cache/：可以删除的缓存（候选前向库的内存映射、共享的前向场）。', 'cache/: disposable caches (the memory-mapped candidate bank, shared forward fields).'],
    ['extensions/：启用了哪些插件，不进入任何键。', 'extensions/: which plugins are enabled; in no key.']]],
  [['工作区', 'Workspace'], ['<workspace>/  ·  quickstart: ~/eeglayoutlab-workspace', ''], [
    ['.eeglayoutlab/queue.json：持久的任务队列。', '.eeglayoutlab/queue.json: the durable task queue.'],
    ['annotations/：电极名称等标注，不影响科学结果的缓存键。', 'annotations/: electrode names and other labels, outside the scientific key.'],
    ['studies/ 和 projects/：稳健性研究和研究项目，保存结果的不可变快照。', 'studies/ and projects/: robustness studies and research projects, with immutable snapshots of results.'],
    [".eeglayoutlab/library-index.json：结果库列表的索引，只为让服务启动后第一次列出结果时更快；可以删除，缺失或对不上时按空索引处理，下次列表时重新写出。", ".eeglayoutlab/library-index.json: the index of the result library, kept only to make the first listing after a start fast; disposable, since a missing or mismatched index is read as empty and written again at the next listing."],
    ["sweeps/<编号>/sweep.json：参数扫描（界面上叫“布局扫描”），每次扫描一个文件（不超过 2 MiB；一个工作区至多 100 次扫描，一次扫描至多 500 个组合），记下输入和每次运行的键、状态与结果摘要。算出的布局仍按键存在数据目录里。", "sweeps/<id>/sweep.json: radius sweeps (“Layout sweep” in the interface), one file per sweep (at most 2 MiB; at most 100 sweeps in a workspace and 500 combinations in a sweep), holding the input and each run’s key, status and result summary. The layouts themselves stay in the data directory, by key."],
    ["heads/<编号>/：个人头模，一个头一个文件夹（权限 0700，一个工作区至多 20 个）：记录 head.json、上传的 MRI 影像（T1 和可选的 T2，每个不超过 1 GiB）、charm 的输出、构建日志，以及建成的头模包和头皮节点表。这些文件都留在这个文件夹里，不会复制到源码检出目录；结果库只记分数和匿名编号。", "heads/<id>/: personal heads, one folder per head (mode 0700, at most 20 in a workspace): the record head.json, the uploaded MRI scans (T1 and an optional T2, at most 1 GiB each), charm’s output, the build logs, and the built head package and scalp-node table. All of it stays in this folder and is not copied into the checkout; the result library records only scores and the anonymous id."]]],
  [['源码检出目录（开发者）', 'Checkout (developers)'], ['--root  ·  EEG_REPOSITORY_ROOT', ''], [
    ['data/ 和 results/v2/：数据包的文件可以直接放在检出目录里。', 'data/ and results/v2/: a package’s files may sit in the checkout itself.'],
    ['.runtime/：托管的计算解释器（SimNIBS）；也可用 --python 或 EEG_COMPUTE_PYTHON 指定。', '.runtime/: the managed compute interpreter (SimNIBS); --python or EEG_COMPUTE_PYTHON names another.'],
    ['webapp/dist 和 site：构建好的界面和文档。安装版没有这个目录。', 'webapp/dist and site: the built interface and documentation. An installed environment has no such directory.']]],
];
const TIERS = [
  [['推送到 main 之前（本机）', 'Before a push to main (local)'], ['.githooks/push_gate.py 在本机把 Fast checks 跑一遍：类型、规范、界面测试与构建、Python 测试、插件打包对比。', '.githooks/push_gate.py runs Fast checks locally: types, lint, interface tests and build, Python tests, the plugin bundle comparison.']],
  [['每次推送和合并请求', 'Every push and pull request'], ['Fast checks（不需要科学数据）和文档的严格构建。', 'Fast checks (no scientific data needed) and a strict build of the documentation.']],
  [['main 通过之后', 'After main passes'], ['构建并部署网站：只读展示版、文档、Conda 频道和安装脚本。', 'The website is built and deployed: read-only showcase, documentation, Conda channel and installer.']],
  [['推送到 main 和每晚', 'On main and nightly'], ['用真实数据跑测试、重新推导记录的键、跑示例 1、2、4；每晚用真实的 Chrome 操作界面。', 'Tests on real data, record keys derived again, examples 1, 2 and 4; nightly a real Chrome drives the interface.']],
  [['每周', 'Weekly'], ['在全新容器里按文档走一遍源码安装和一行命令安装。', 'The documented source route and the one-command installer are followed in fresh containers.']],
  [['打版本标签时', 'On a version tag'], ['把构建好的 Conda 包装进全新环境，跑示例、doctor、quickstart 和示例插件；同时另一条流程生成发布草稿。', 'The built Conda packages are installed into a fresh environment, examples, doctor, quickstart and the example plugins run; a separate workflow makes a draft release.']],
];
const GLOSSARY = [[["R_field", "R_field"], ["这套电极还能重建多少标准 64 导的干净头皮电场。", "How much of the clean standard-64 scalp field these electrodes can still reconstruct."], ["场保留率", "前向场保留率", "场重建保留率", "模型场重建保留率", "重建保留率", "场重建", "field retention", "field reconstruction", "field_relative", "电场", "信号重建保留率"], ["src/eeglayoutlab/core/metrics/layout_search_metrics.py", "LayoutSearchMetrics.make_state"]], [["R_sens", "R_sens"], ["保留得最差的 10% 皮层（按面积）平均还剩多少双极幅度。", "How much bipolar amplitude remains, on average, over the worst-kept 10% of the cortex (by area)."], ["敏感度", "敏感度下尾", "敏感度下尾保留率", "下尾", "低尾", "幅度保留率", "最差10%", "双极幅度", "sensitivity", "sensitivity tail", "sensitivity_tail", "amplitude retention", "bipolar"], ["src/eeglayoutlab/core/metrics/layout_search_metrics.py", "LayoutSearchMetrics.sensitivity_tail"]], [["R_loc", "R_loc"], ["单个源的定位效用还剩多少。三项都以标准 64 导为 1。", "How much single-source localization utility remains. All three are 1 for the standard 64-channel layout."], ["定位", "定位效用", "源定位效用保留率", "相对定位评分", "定位误差", "localization", "localization utility", "localization_relative", "P90"], ["src/eeglayoutlab/core/metrics/prototype_localization.py", "evaluate_grid_localization"]], [["standard64", "standard64"], ["BioSemi 标准 64 导全头布局，所有分数以它为 1。", "The 64-channel BioSemi whole-head layout; every score takes it as 1."], ["标准 64 导", "标准64导", "64 导", "全头64导", "BioSemi", "参考布局", "reference layout", "standard 64"]], [["Ernie", "Ernie"], ["SimNIBS 自带的示例受试者头模，软件的默认头模。", "The example subject head shipped with SimNIBS, the default head."], ["Ernie模板头", "模板头", "默认头模", "头模", "SimNIBS", "head model", "template head"]], [["前向场（也叫导联场）", "Forward field (lead field)"], ["一个矩阵，每行一个电极、每列一个皮层源，给出该源在该电极上产生的电位；由 SimNIBS 有限元（FEM）求出。", "A matrix, one row per electrode and one column per cortical source, giving the potential that source produces at that electrode; solved by SimNIBS FEM."], ["前向场", "导联场", "leadfield", "lead field", "forward field", "有限元", "FEM", "forward model"]], [["候选前向库", "Candidate bank"], ["Ernie 头皮上 5,387 个候选电极位置预先算好的前向场，搜索只能从这些点里选。", "Forward fields precomputed for 5,387 candidate electrode positions on Ernie’s scalp; a search chooses among these points only."], ["候选前向库", "候选库", "前向库", "候选点", "bank", "candidate bank", "5,387", "5387"], ["src/eeglayoutlab/forward/bank.py", "load_bank"]], [["头皮节点表", "Scalp-node table"], ["头皮网格每个节点预先算好的一行前向场；任意新坐标用所在三角形三个顶点的行按重心权重相加，不必再做 FEM。", "One precomputed forward-field row per scalp-mesh node; a new coordinate is the barycentric sum of the three rows of its triangle, with no FEM solve."], ["头皮节点表", "节点表", "重心权重", "重心", "scalp-node table", "node table", "scalp_node_table", "barycentric", "superposition", "4,352"], ["src/eeglayoutlab/forward/scalp_node_table.py", "ScalpNodeTable.superpose"]], [["身份", "Identity"], ["一份说明“用什么算的”的清单：种类与版本、计算进程所用代码的摘要、数据包内容的摘要，多数种类还有运行环境。", "A statement of what computed a result: kind and version, digests of the worker’s code, digests of the data packages and, for most kinds, the runtime."], ["身份", "代码摘要", "摘要", "identity", "digest"]], [["键", "Key"], ["SHA-256(请求 + 身份)，也是结果文件夹的名字。", "SHA-256(request + identity), also the name of the result’s folder."], ["键", "缓存键", "换键", "key", "cache key", "SHA-256", "sha256"]], [["闭包（closures.json）", "Closure (closures.json)"], ["每个计算进程用到本项目的哪些模块和资源文件的清单；这些文件的摘要就是身份里的“代码”。", "The list of project modules and resource files each worker uses; their digests are the “code” of an identity."], ["闭包", "导入闭包", "closures.json", "closure", "import closure"]], [["车道", "Lane"], ["同时只跑一个任务的执行位置，共两条（搜索、评价）。", "A place that runs one job at a time; there are two (search, evaluation)."], ["车道", "搜索车道", "评价车道", "lane", "search lane"]], [["回执与记录", "Receipt and record"], ["回执是工作区队列里一次提交的状态条目；记录是数据目录里按键保存、可复用的结果（cache.json）。", "A receipt is the queue’s entry for one submission in the workspace; a record is the reusable result stored by key in the data directory (cache.json)."], ["回执", "记录", "cache.json", "receipt", "record"]], [["用例", "Use case"], ["一件完整的事（如“评价一组坐标”）的 Python 函数，在 workflows 里。", "The Python function for one complete job (such as “evaluate these coordinates”), in workflows."], ["用例", "科学用例", "use case", "workflows"]], [["G 与参考线 τ", "G and the reference line τ"], ["G = min(R_field, R_sens, R_loc)，即三项保留率里的最短板。τ 是你在界面上设定的场景参考线，G 与它对照；改动 τ 只刷新对照，不触发重新计算。代码、网址参数和部分文档把 τ 写作 ar 或 AR（如 ?ar=60）；它不是预设解剖分区 AR（右侧大耳周）。", "G = min(R_field, R_sens, R_loc), the weakest of the three retentions. τ is the scenario reference line you set in the interface, and G is read against it; moving τ only refreshes the reading and starts no calculation. The code, the URL parameter and some documents write τ as ar or AR (as in ?ar=60); it is not the preset region AR (right around-ear)."], ["G", "τ", "tau", "AR", "ar", "参考线", "场景参考线", "场景目标参考线", "三项统一参考线", "最短板", "阈值", "接受阈值", "threshold", "reference line", "scenario reference line", "passes_ar", "bottleneck"]], [["区域与半径上限", "Region and radius cap"], ["电极只能放在头皮上若干互不相连的区域里，每个区域从中心向外不超过给定半径。", "Electrodes may sit only in a few disconnected scalp regions, each reaching no farther than the given radius from its centre."], ["区域", "半径", "半径上限", "放置区域", "区域设计", "region", "radius", "radius cap", "placement region", "radius_mm", "patch"], ["src/eeglayoutlab/core/geometry/radius_domain.py", "RadiusDomain"]], [["计算量单位", "Work unit"], ["搜索的确定性计数（交换候选数 + 30 × 精确下尾评价 + 800 × 已评分布局），到 12,000,000 即停，所以结果不随机器快慢改变。", "The search’s deterministic count (exchange candidates + 30 × exact tail evaluations + 800 × scored layouts); it stops at 12,000,000, so results do not depend on machine speed."], ["工作量单位", "工作量", "搜索预算", "work unit", "work budget", "work_budget_units", "12,000,000", "search budget", "SEARCH_BUDGET"]], [["数据包", "Data package"], ["带版本和 SHA-256 校验、只读安装的模型数据（base、scalp-node-table、head-<id> 等）。", "Model data installed read-only, versioned and checked by SHA-256 (base, scalp-node-table, head-<id> and others)."], ["数据包", "data package", "package", "eeglayoutlab data", "package.json"]], [["计算进程", "Worker"], ["服务或命令行另起的 Python 进程，一次计算一个（英文 worker）。", "A Python process the service or the command line starts for one calculation."], ["计算进程", "worker", "子进程"]], [["工作区与数据目录", "Workspace and data directory"], ["工作区放你的队列、项目和研究；数据目录放数据包和可复用的结果，各工作区共用。", "The workspace holds your queue, projects and studies; the data directory holds data packages and reusable results, shared by every workspace."], ["工作区", "数据目录", "workspace", "data directory", "EEG_DATA"]], [["执行槽", "Execution slot"], ["一条车道同时只有一个的运行许可（一把文件锁）；任务占到它才启动。", "The single run permit of a lane (a file lock); a job starts once it holds it."], ["执行槽", "文件锁", "execution slot", "slot", "file lock"]], [["ROI 与预设解剖分区", "ROI and preset regions"], ["ROI（感兴趣区）在代码里有两种。皮层上是按 DK 图谱划出的六个脑区（frontal、central、parietal、occipital、temporal_left、temporal_right），信号仿真在其中选生成源，数据先验按它们给增益。头皮上是按坐标规则划出的可放电极范围，其中九个是预设解剖分区：PL/PR 近耳后、AL/AR 大耳周、FL/FM/FR 前额、OL/OR 眼眶外上方。", "The code uses ROI (region of interest) for two things. On the cortex: six regions of the DK atlas (frontal, central, parietal, occipital, temporal_left, temporal_right), in which signal simulation picks its generation sources and by which a data prior sets gains. On the scalp: coordinate-defined areas where electrodes may sit, nine of them preset regions: PL/PR behind the ear, AL/AR around the ear, FL/FM/FR forehead, OL/OR above and lateral to the orbit."], ["ROI", "感兴趣区", "脑区", "预设解剖分区", "预设部位", "预设", "大耳周", "耳周", "近耳后", "耳后", "前额", "眼眶外上方", "AL", "AR", "PL", "PR", "FL", "FM", "FR", "OL", "OR", "preset", "mask_codes", "DK", "atlas", "图谱", "low_hair", "少毛发区域", "耳周扩展区", "耳后邻近区", "眶周上外侧", "少毛发候选区"], ["src/eeglayoutlab/core/simulation/source_roi.py", "region_indices"]], [["字典源与生成源", "Dictionary and generation sources"], ["皮层上的两组源点。字典源（4,096 个）是定位时逐个比对的候选位置，R_field 和 R_sens 也在它们上面算；生成源（256 个，不在字典上）用来产生带噪声的测试电位，R_loc 看它们被找回得多准。", "Two sets of cortical source points. The 4,096 dictionary sources are the candidate positions a localization scans, and R_field and R_sens are computed over them; the 256 generation sources, which are not in the dictionary, produce the noisy test potentials, and R_loc measures how well they are found again."], ["字典源", "生成源", "源字典", "字典", "留出源", "测试脑源", "dictionary", "dictionary source", "source dictionary", "generation source", "held-out source", "4096", "4,096", "测试源", "test sources"], ["src/eeglayoutlab/forward/head_package.py", "sample_sources"]], [["Helmert 对比（K−1）", "Helmert contrast (K−1)"], ["一个正交矩阵，把 K 个电极的电位换成 K−1 个与参考电极无关的量，等于去掉公共参考。所以 K 导布局只有 K−1 个独立观测，standard64 有 63 个。", "An orthonormal matrix that turns the potentials of K electrodes into K−1 quantities that do not depend on the reference electrode, which removes the common reference. A K-electrode layout therefore has K−1 independent observations, and standard64 has 63."], ["Helmert", "去参考", "共参考", "公共参考", "平均参考", "对比矩阵", "K-1", "K−1", "reference-free", "common reference", "average reference", "helmert_contrast"], ["src/eeglayoutlab/core/metrics/metrics.py", "helmert_contrast"]], [["LMMSE", "LMMSE"], ["线性最小均方误差估计器：在给定噪声下，用一套布局的观测线性重建 standard64 的无噪声电位场。它解释的能量份额，除以 standard64 自己的份额，就是 R_field；噪声按 standard64 的 20 dB 信噪比标定。", "The linear minimum mean-square error estimator: under the given noise, it reconstructs the noise-free standard64 scalp field linearly from a layout's observations. The share of energy it explains, divided by standard64's own share, is R_field; the noise is calibrated to 20 dB SNR on standard64."], ["线性最小均方误差", "解释能量", "最小均方误差", "linear minimum mean-square error", "explained energy", "lmmse_explained_energy", "估计器", "20 dB"], ["src/eeglayoutlab/core/metrics/layout_search_metrics.py", "LayoutSearchMetrics._field_explained"]], [["下尾均值（CVaR）", "Lower-tail mean (CVaR)"], ["把数值从小到大排，只对权重合计为最低 10% 的那一段求加权平均。R_sens 对各源的幅度比按皮层面积这样取，R_loc 对各生成源的定位效用也这样取。", "Sort the values upward and take the weighted mean of only the part whose weights add up to the lowest 10%. R_sens does this to the per-source amplitude ratios, weighted by cortical area, and R_loc to the localization utility of each generation source."], ["下尾", "低尾", "下尾均值", "加权下尾均值", "低尾平均", "最低 10%", "最低10%", "最差10%", "CVaR", "lower CVaR", "lower tail", "lower-tail", "weighted_lower_cvar", "lower 10%", "lowest 10%"], ["src/eeglayoutlab/core/metrics/metrics.py", "weighted_lower_cvar"]], [["规范节点", "Gauge node"], ["有限元求解时用来抽走注入电流、电位定为零的那个网格节点。评分只用电极之间的电位差（去参考），所以它的选择不影响分数。Ernie 用节点 122743；头模包取白质里最靠近白质节点中心的节点。", "The mesh node at which an FEM solve removes the injected current and fixes the potential at zero. Scores use only potential differences between electrodes (reference-free), so its choice does not affect them. Ernie uses node 122743; a head package takes the white-matter node nearest the centre of the white-matter nodes."], ["规范节点", "参考节点", "gauge", "gauge node", "deep_gauge", "122743", "reference node"], ["src/eeglayoutlab/forward/head_package.py", "deep_gauge"]], [["表面筛选（曝光筛选）", "Surface screen (admissibility)"], ["判断头皮网格上哪些顶点可以放电极的几何检查：从顶点沿三组方向（128、256、旋转后的 128 条射线）向外看，每组至少有一条不被头皮自身挡住才准入，用来去掉折在外表面里面的点。这只是几何筛选，不是解剖标注。", "The geometric check of which scalp-mesh vertices may carry an electrode: rays leave the vertex in three direction sets (128, 256 and 128 rotated), and the vertex is admitted when each set has at least one ray the scalp itself does not block. It drops points folded inside the outer surface; it is a geometric screen, not an anatomical annotation."], ["表面筛选", "曝光筛选", "外部曝光筛选", "外部视线", "可放置", "可放置性", "准入", "admissibility", "admissible", "surface_admissibility", "exposure screen", "line-of-sight", "surface screen"], ["src/eeglayoutlab/forward/head_package.py", "admissibility"]], [["数据先验", "Data prior"], ["默认每个皮层源的功率与它的皮层面积成正比。数据先验（eeg-data-prior/1）改用七个区域增益（六个脑区加“其他”）调整源的权重，并给出电极噪声的相关比例 rho 和相关长度；它可以由实测脑电的协方差摘要拟合，也可以由 fMRI 证据或场景预设得到。只用于 Ernie。", "By default every cortical source has power in proportion to its cortical area. A data prior (eeg-data-prior/1) reweights the sources by seven regional gains (the six regions plus 'other') and sets the correlated share rho and the correlation length of the electrode noise; it is fitted from covariance summaries of recorded EEG, or derived from fMRI evidence or a scenario preset. Ernie only."], ["数据先验", "先验", "区域增益", "脑区增益", "fMRI 先验", "data prior", "data_prior", "eeg-data-prior/1", "prior", "region gain", "regional gains", "rho", "length_mm", "cortical prior"], ["src/eeglayoutlab/core/models/data_prior.py", "Model.fit"]], [["头模包", "Head package"], ["按同一套协议为一个头模（IXI 头模、个人头模，或重建的 Ernie，即 ernie_xh）准备的评价和搜索所需数据：外头皮表面、表面筛选结果、4,096 个字典源和 256 个生成源、规范节点、与 Ernie 之间的布局映射，外加记录各文件 SHA-256 的 package.json。个人头模由 MRI 经 SimNIBS charm 建好后，也是一个头模包。", "The data evaluation and search need for one head (an IXI head, a personal head, or Ernie rebuilt as ernie_xh), prepared with one protocol: the exterior scalp, the result of the surface screen, 4,096 dictionary and 256 generation sources, the gauge node, the layout mapping from Ernie, and a package.json that records the SHA-256 of each file. A personal head built from MRI with SimNIBS charm is a head package too."], ["头模包", "个人头模", "跨头", "其他头模", "head package", "head_package", "personal head", "cross-head", "ernie_xh", "IXI", "ixi002", "charm", "package.json"], ["src/eeglayoutlab/forward/head_package.py", "HeadPackage"]], [["电导率情景", "Conductivity scenario"], ["假设真实头的组织电导率与模型不同的一种设定：把 SimNIBS 的默认电导率按组织乘一个系数，现有 skull_x0.5 和 skull_x2 两个，即颅骨电导率减半或加倍。数据按情景头生成，重建和定位仍用标称模型，由此看分数受多大影响。", "A setting in which the real head's tissue conductivities differ from the model's: the SimNIBS defaults are scaled per tissue, at present skull_x0.5 and skull_x2, which halve or double skull conductivity. The data are generated on the scenario head while reconstruction and localization keep the nominal model, which shows how much the scores change."], ["电导率情景", "电导率", "颅骨电导率", "情景", "conductivity scenario", "conductivity", "conductivity_scenario", "skull_x0.5", "skull_x2", "skull", "mismatch", "失配"], ["src/eeglayoutlab/forward/head_model.py", "conductivity_scenario"]], [["参数扫描（布局扫描）", "Parameter sweep (layout sweep)"], ["把电极数、半径、区域组合、数据先验和搜索种子的每种组合各搜索一次，经工作区队列一次跑一个；一次扫描最多 500 个组合，只在 Ernie 上运行。界面上叫布局扫描，代码和接口里叫 radius sweep。", "One search for every combination of electrode count, radius, region combination, data prior and search seed, run one at a time through the workspace queue; a sweep holds at most 500 combinations and runs on Ernie only. The interface calls it a layout sweep, the code and the API a radius sweep."], ["参数扫描", "布局扫描", "扫描", "sweep", "parameter sweep", "layout sweep", "radius sweep", "radius_sweep", "radius-sweeps"]], [["只读展示版", "Read-only showcase"], ["网页端的静态构建，没有后台服务：可以浏览精选布局、三维头模和方案对比，但不运行计算，也不保存数据。安装本地版后才能计算。", "A static build of the web interface with no backend service: curated layouts, 3D heads and layout comparisons can be browsed, but it runs no calculation and stores nothing. Calculations need the local installation."], ["只读展示", "只读展示版", "展示版", "showcase", "read-only showcase", "read-only", "showcase-banner"]], [["Pareto 比较", "Pareto comparison"], ["多个目标下的方案对比：一个方案若每个目标都不差于另一个、且至少一个更好，就支配它；不被任何方案支配的排在最前。只有噪声模型、电导率情景、头模和数据先验都相同的结果才放在一起比；只差搜索种子的搜索合并成一个方案，缺某个目标值的结果不参加排名。", "A comparison of layouts on several objectives: one dominates another when it is no worse on every objective and better on at least one, and the layouts nothing dominates rank first. Only results under one noise model, conductivity scenario, head and data prior are compared together; searches that differ only in seed merge into one alternative, and a result that lacks an objective is left out."], ["Pareto", "帕累托", "帕累托比较", "Pareto 排序", "多目标", "支配", "前沿", "方案对比", "pareto front", "dominance", "dominates", "pareto_ranks", "Compare Layouts", "non-dominated", "Pareto前沿", "多目标比较"], ["src/eeglayoutlab/core/decision/analysis.py", "pareto_analysis"]], [["科学根目录", "Scientific root"], ["计算读取模型数据时所依据的根目录：results/v2/ 下的指针和配置文件相对它定位网格、源和候选前向库。它就是放好了数据的源码检出目录；安装形态没有科学根目录，改从数据目录读数据包。", "The directory a calculation reads its model data from: the pointers under results/v2/ and the configuration files locate meshes, sources and the candidate bank relative to it. It is a source checkout with the data in place; an installed environment has no scientific root and reads data packages from the data directory."], ["科学根目录", "科学根", "根目录", "scientific root", "EEG_REPOSITORY_ROOT", "--root", "results/v2"]], [["信息保留率（R_info）", "Information retention (R_info)"], ["布局的 K−1 个去参考观测与皮层源之间的香农互信息，除以 standard64 的互信息。它只在搜索目标 composite 里占 0.15 的权重（0.55·min(场，敏感度) + 0.30·场 + 0.15·信息），不属于界面显示的三项分数。", "The Shannon mutual information between a layout's K−1 reference-free observations and the cortical sources, divided by standard64's. It enters only the composite search objective, with weight 0.15 (0.55·min(field, sensitivity) + 0.30·field + 0.15·information), and is not one of the three scores the interface shows."], ["R_info", "信息保留率", "互信息", "香农互信息", "information retention", "mutual information", "composite", "info_relative", "information_relative", "COMPOSITE_WEIGHTS"], ["src/eeglayoutlab/core/metrics/layout_search_metrics.py", "LayoutSearchMetrics.information_retention"]], [["稳健性协议（standard/1、standard/2）", "Robustness protocol (standard/1, standard/2)"], ["对固定布局施加三种两次记录之间会出现的扰动：电极脱落、电极噪声不均（阻抗）、整帽重新佩戴，每种都以 20 dB 下的 LMMSE 场重建保留率评分，1 表示与未受扰动的 standard64 一样好。64 导用 standard/1，8 到 63 导用 standard/2。", "Three perturbations that occur between recording sessions, applied to a fixed layout: electrode dropout, unequal electrode noise (impedance) and re-placement of the whole cap, each scored as LMMSE field retention at 20 dB, where 1 means as good as the unperturbed standard64. standard/1 is for 64 electrodes, standard/2 for 8 to 63."], ["稳健性", "稳健性评价", "稳健性研究", "跨会次稳健性", "standard/1", "standard/2", "脱落", "电极脱落", "阻抗", "重新佩戴", "重戴", "robustness", "robustness study", "dropout", "impedance", "re-placement", "replacement", "session robustness", "跨会话稳健性", "cross-session robustness"], ["src/eeglayoutlab/workflows/design_robustness.py", "evaluate"]]];
const SCORES = [["R_field", ["这套电极还能重建多少标准 64 导的干净头皮电场。", "How much of the clean standard-64 scalp field these electrodes can still reconstruct."]], ["R_sens", ["保留得最差的 10% 皮层（按面积）平均还剩多少双极幅度。", "How much bipolar amplitude remains, on average, over the worst-kept 10% of the cortex (by area)."]], ["R_loc", ["单个源的定位效用还剩多少。三项都以标准 64 导为 1。", "How much single-source localization utility remains. All three are 1 for the standard 64-channel layout."]]];
const ROUTES = [[["想弄懂算法（分数与搜索）的读者", "To understand the algorithm (scores and search)"], [["src/eeglayoutlab/workflows/design_evaluation.py", ["从这里开始：evaluate 是一次坐标评价的全过程，先看它的顺序（检查请求 → 取前向场 → 噪声 → 三项分数 → 可选的稳健性评价），不必先读细节。", "Start here: evaluate is one coordinate evaluation from request to result; read it for the order (check the request, get the forward fields, noise, the three scores, the optional robustness block) before any detail."]], ["src/eeglayoutlab/forward/layout_fields.py", ["接着看电极坐标怎样变成前向场：table_field 用头皮节点表按重心权重相加，native_field 才用 SimNIBS 做有限元求解。", "Next, how coordinates become forward fields: table_field sums rows of the scalp-node table by barycentric weights, and native_field is the direct SimNIBS FEM solve."]], ["src/eeglayoutlab/core/metrics/noise_models.py", ["然后看噪声：REFERENCE_SNR_DB 把噪声水平定在 standard64 的 20 dB，normalize 列出可选的噪声模型，localization_covariance 给出定位用的噪声协方差。", "Then the noise: REFERENCE_SNR_DB fixes the level at 20 dB for standard64, normalize lists the noise models a request may choose, and localization_covariance builds the covariance used for localization."]], ["src/eeglayoutlab/core/metrics/metrics.py", ["几个短公式先读熟：weighted_lower_cvar 是 R_sens 的“最差 10%”平均，localization_utility 是 R_loc 的效用（误差到 50 mm 记 0），relative_retention 把分数换算成相对 standard64 的比值。", "Read these short formulas first: weighted_lower_cvar is the worst-10% average behind R_sens, localization_utility is the utility behind R_loc (0 at an error of 50 mm), and relative_retention turns a score into a ratio to standard64."]], ["src/eeglayoutlab/core/metrics/layout_search_metrics.py", ["评分引擎 LayoutSearchMetrics：evaluate 和 make_state 给出一套布局的电场重建分数，sensitivity_tail 给出 R_sens；score_exchanges 说明换一个电极时为什么不必重算全部。", "The scoring engine LayoutSearchMetrics: evaluate and make_state give a layout its field-reconstruction score and sensitivity_tail gives R_sens; score_exchanges shows why exchanging one electrode does not need a full recomputation."]], ["src/eeglayoutlab/core/metrics/prototype_localization.py", ["R_loc 的来源：evaluate_grid_localization 在源网格上逐个模拟单个源、加噪声、扫描定位，得到定位误差。", "Where R_loc comes from: evaluate_grid_localization simulates single sources on the source grid, adds noise, locates each by a scan and reports the errors."]], ["src/eeglayoutlab/workflows/radius_search.py", ["转到搜索：LocalRadiusComputer.compute 把一次半径搜索串起来（建立 RadiusDomain、select_radius_center_combinations 选区域中心、bounded_radius_search 搜索、最后在定下的坐标上算 R_loc）。", "Now the search: LocalRadiusComputer.compute joins one radius search (it builds the RadiusDomain, picks region centres with select_radius_center_combinations, runs bounded_radius_search and finally evaluates R_loc on the frozen coordinates)."]], ["src/eeglayoutlab/core/search/local_radius.py", ["最后读搜索本身：先看 SEARCH_BUDGET 和 bounded_radius_search 开头的 work_units（计算量预算），再看 fedorov_ascent（逐个交换电极）、propose_center_shift（移动区域中心）和 paired_2swap_unjam（成对交换）。", "Last, the search itself: read SEARCH_BUDGET and work_units at the top of bounded_radius_search (the work budget), then fedorov_ascent (one-electrode exchanges), propose_center_shift (moving a region centre) and paired_2swap_unjam (pair swaps)."]]]], [["想弄懂本机服务与任务的读者", "To understand the local service and jobs"], [["src/eeglayoutlab/cli/main.py", ["从 serve 开始：它为一个工作区启动本机服务，这里能看到根目录、数据目录和界面文件各从哪里来。", "Start at serve: it starts the local service for one workspace, and shows where the root, the data directory and the interface files come from."]], ["src/eeglayoutlab/server/app.py", ["看 create_app 和 Service：每个请求先过访问检查（access.py 的 AccessControl），再分给 API 路由、文档站或静态界面。", "Read create_app and Service: every request passes the access check first (AccessControl of access.py) and then goes to an API route, the documentation site or the static interface."]], ["src/eeglayoutlab/server/routes/compute.py", ["四个任务种类的入口：add_routes 里的 submit、view、cancel；submit 只做一件事，把请求交给队列（queue.submit）。ComputeHost 负责建立和关闭各个任务服务。", "The entry of the four task kinds: submit, view and cancel inside add_routes; submit does one thing, hand the request to the queue (queue.submit). ComputeHost builds and closes the job services."]], ["src/eeglayoutlab/jobs/queue.py", ["先读文件开头的说明，再看 WorkspaceQueue 的 submit（已有结果直接返回，否则写入回执）、tick（派发）和 lane（任务种类属于哪条车道）。", "Read the description at the top of the file, then submit of WorkspaceQueue (a stored result is returned, otherwise a receipt is added), tick (dispatch) and lane (which lane a kind belongs to)."]], ["src/eeglayoutlab/jobs/identity.py", ["键是怎么来的：design_context 汇集代码、数据和运行环境的身份，request_key 对“请求 + 身份”求 SHA-256。", "Where a key comes from: design_context gathers the identity of code, data and runtime, and request_key takes the SHA-256 of request plus identity."]], ["src/eeglayoutlab/jobs/design.py", ["以坐标评价为例看一个任务服务：DesignJobs 的 lookup（查已保存的结果）、submit、run（启动计算进程）、close（计算进程退出后校验结果）和 finish（把结果发布为 cache.json）。其余种类（radius.py、editor.py、reception.py）结构相近。", "One job service, with coordinate evaluation as the example: lookup (the stored result), submit, run (starting the worker), close (validating the result once the worker has exited) and finish (publishing it as cache.json) of DesignJobs. The other kinds (radius.py, editor.py, reception.py) are built much the same way."]], ["src/eeglayoutlab/jobs/worker.py", ["计算进程怎样启动和通信：start_worker 让它在自己的进程组里运行，Worker 按行读取 JSON 事件（进度、结果、错误），并负责超时和停止。怎样拼出启动命令见旁边的 launch.py。", "How a worker is started and heard: start_worker runs it in its own process group, and Worker reads its JSON-line events (progress, result, error) and handles timeout and stop. The command line itself is built in launch.py beside it."]], ["src/eeglayoutlab/jobs/records.py", ["最后看结果怎样落盘：RecordStore.publish_cache 把 cache.json 只发布一次，已有的有效结果不被覆盖；atomic_json 保证写到一半不会留下坏文件。", "Last, how a result reaches the disk: RecordStore.publish_cache publishes cache.json once and never over a valid one; atomic_json keeps a half-written file from being left behind."]]]], [["想写插件的读者", "To write a plugin"], [["src/eeglayoutlab/plugins/__init__.py", ["只需先读这一个文件：三类插件的协议 NoiseModel、LayoutMetric、CoordinateFormat（CoordinateReader / CoordinateWriter），插件收到和返回的值（NoiseScene、EvaluatedLayout、HeadPoints、TextFile），以及接口版本 API_VERSION。", "The one file to read first: the protocols of the three kinds of plugin, NoiseModel, LayoutMetric and CoordinateFormat (CoordinateReader / CoordinateWriter), the values a plugin receives and returns (NoiseScene, EvaluatedLayout, HeadPoints, TextFile) and the interface version API_VERSION."]], ["src/eeglayoutlab/plugins/testing.py", ["一致性套件：在自己的测试里调用 check_noise_model、check_metric 或 check_format 就能知道插件是否合规；文件开头的说明列出每个检查查什么。", "The conformance kit: call check_noise_model, check_metric or check_format in your own tests to learn whether the plugin conforms; the description at the top of the file says what each check covers."]], ["src/eeglayoutlab/cli/plugins.py", ["装好之后怎样让软件接受它：eeglayoutlab plugins 列出插件，enable / disable 启用或停用一个发行包，check 对它运行整套一致性套件。", "How the software accepts it once installed: eeglayoutlab plugins lists the plugins, enable / disable turns a distribution on or off, and check runs the whole conformance kit on it."]], ["src/eeglayoutlab/jobs/extensions.py", ["服务这一侧：catalog 汇总内置项和已装插件及其状态，enable 记录你的同意，select 在提交任务时确认请求选中的插件现在可用。读它可知插件为什么会显示“不可用”。", "The service side: catalog gathers the built-ins and the installed plugins with their status, enable records your consent, and select confirms at submission that the plugins a request names can be used now. Read it to learn why a plugin is shown as unavailable."]], ["src/eeglayoutlab/workers/extension_probe.py", ["探针进程：listing 列出计算用的解释器里装了哪些插件，resolving 不导入插件、只读文件，loading 才在自己的进程里加载一次并读出声明。", "The probe process: listing finds the plugins installed in the computing interpreter, resolving reads files without importing the plugin, and loading loads it once in its own process and reads its declaration."]], ["src/eeglayoutlab/adapters/extensions/resolver.py", ["插件能导入什么、带什么文件，由 resolve 只读已安装的文件来判定，不导入也不运行插件；解析器拒绝一个插件时给出的理由（Refusal，指明文件和行号）出自这里，eeglayoutlab plugins check 报告这类拒绝时就查它。", "What a plugin may import and which files it may carry is decided by resolve from the installed files alone, without importing or running the plugin; the reasons the resolver gives when it refuses a plugin (Refusal, naming the file and the line) come from here, so look here when eeglayoutlab plugins check reports such a refusal."]], ["src/eeglayoutlab/adapters/extensions/running.py", ["插件返回的值要过哪些检查：checked_covariance 检查噪声模型给出的协方差，checked_outputs 检查布局指标给出的数值；Plugins 是计算进程里加载并调用插件的对象。", "Which checks a returned value must pass: checked_covariance checks the covariance a noise model gives and checked_outputs the numbers a layout metric gives; Plugins is the object that loads and calls plugins inside a worker."]], ["src/eeglayoutlab/workers/design_evaluation.py", ["最后看插件实际在哪里运行：坐标评价的计算进程用 selected_plugins 取出服务选中的插件，再交给用例；插件往标准输出写的内容不会被当成结果（private_events）。", "Last, where a plugin actually runs: the coordinate-evaluation worker takes the plugins the service selected with selected_plugins and passes them to the use case; nothing a plugin writes to standard output is taken as a result (private_events)."]]]]];
const ORDER = ['plugins', 'compat', 'schemas', 'core', 'adapters', 'forward', 'figures', 'workflows', 'layout_files', 'workers', 'data', 'jobs', 'server', 'cli', 'api'];
const T2 = {
  home: ["总图","Overview"],
  up: ["谁用到它","Used by"],
  down: ["它用到谁","It uses"],
  same: ["同模块的其他文件","other files of this module"],
  none: ["没有","none"],
  noneUp: ["本项目里没有别的文件直接导入它（可能是入口、包的标记文件，或只由命令行、测试使用）。","No other file of the project imports it directly (it may be an entry point, a package marker, or used only by the command line or tests)."],
  noneDn: ["它不依赖本项目的其他文件。","It depends on no other file of the project."],
  cUp: ["导入它的","imports it"],
  cDn: ["它导入的","it imports"],
  bandTop: ["入口文件（模块内没有别的文件导入它们）","Entry files (nothing else here imports them)"],
  bandTopT: ["本模块内没有别的文件导入它们","Nothing else in this module imports these"],
  bandMid: ["中间文件","Middle files"],
  bandMidT: ["既被上面导入，也导入下面","Imported by those above, importing those below"],
  bandBot: ["基础文件（只被导入）","Base files (only imported)"],
  bandBotT: ["只被导入，不再导入本模块的其他文件","Only imported; they import nothing else in this module"],
  inside: ["里面有 {n} 个文件","{n} inside"],
  defines: ["定义了","Defines"],
  route: ["网页地址","Address"],
  flowsSubF: ["这个文件出现在下面这些流程里；带底色的文件名就是它。点其他文件名进入该文件。","The flows this file appears in; its own name is tinted. Select another file name to enter it."],
  rdTitle: ["从哪里开始读", "Where to start reading"], rdSub: ["按你想弄懂的事选一条路线，顺着读；每一步都可以点进文件。", "Pick the route for what you want to understand and read in order; every step opens the file."], glCode: ["看代码", "See the code"],
  via: ["经 {f}：", "through {f}:"], cDoubt: ["这条建议写于代码改动之前，可能已不成立", "This suggestion was written before the code changed and may no longer hold"],
  httpSub: ["界面（TypeScript）和服务（Python）之间没有 import。运行时它们靠这些 HTTP 请求相连；经另一个界面文件导出的函数发出的请求，也算在调用该函数的文件名下（标“经 …：”）；请求的格式则由 schemas 生成的类型文件（contracts/generated）保持一致。","The interface (TypeScript) and the service (Python) share no import. At run time these HTTP requests connect them; a request sent through a function another interface file exports is also listed under the file that calls the function (marked “through …”); the request formats are kept in step by the type files generated from schemas (contracts/generated)."],
  traceSub: ["改动这里可能波及谁、它又依赖到多远。这是文件之间的静态关联，不是一次运行的路径；想看运行路径请看“流程”。点模块看文件，再点文件看最短的关联链。","Who may be affected by a change here, and how far its dependencies go. These are static links between files, not the path of a run; for that, see Flows. Select a module to list files, then a file for the shortest chain."],
  step: ["第 {n} 步","Step {n}"],
  path: ["最短的一条关联链：","Shortest chain of links:"],
  pickFile: ["点文件看它是怎么连过来的：","Select a file to see how it is reached:"],
  enter: ["进入 {n} →","Enter {n} →"],
  search: ["搜索模块、文件、请求、流程或术语","Search modules, files, requests, flows, terms"],
  searchLong: ["搜索模块、文件、请求地址、流程或术语（也可输入类名或函数名）","Search modules, files, request paths, flows or terms (class and function names too)"],
  noHit: ["没有找到","Nothing found"],
  moreHits: ["还有 {n} 个结果，请再输入几个字","{n} more results — type more to narrow"],
  facts: ["代码里的事实","Facts from the code"],
  more: ["还有 {n} 个","{n} more"],
  less: ["收起","Show fewer"],
  nocode: ["这一块不是可执行的源码模块，没有文件级的关联图。","This block is not a module of executable source, so it has no file-level relations."],
  flowTab: ["全局流程","End-to-end flows"],
  soft: ["其中 {n} 个仅用于类型标注或在函数内才导入（用到时才加载）","{n} for type annotations only or imported inside a function (loaded when used)"],
  folder: ["{m} 模块里的子文件夹，里面有 {n} 个文件：","A subfolder of the {m} module holding {n} files: "],
  tabRel: ["关联图","Relations"],
  tabFlow: ["流程","Flows"],
  tabHttp: ["HTTP 连接","HTTP links"],
  tabTrace: ["影响范围","Reach"],
  tabAbout: ["组成与事实","Parts and facts"],
  hMap: ["结构图","Map"],
  hAbout: ["设计要点","Key ideas"],
  hGloss: ["术语表","Glossary"],
  hDep: ["依赖表","Imports"],
  hStore: ["存储与检查","Storage and checks"],
  flowBar: ["按一条流程高亮：","Highlight a flow:"],
  other: ["其他","Other"],
  flowsBelow: ["子文件夹里的流程","Flows in subfolders"],
  idle: ["把鼠标放到一个文件上，看谁导入它、它导入谁；点击进入。","Point at a file to see what imports it and what it imports; click to open it."],
  cMe: ["当前指向的","pointed at"],
  inUp: ["导入它的 {n} 个","{n} importing it"],
  inDn: ["它导入的 {n} 个","{n} it imports"],
  inOut: ["另连到外部 {n} 个模块","and {n} outside modules"],
  ofN: ["其中 {a} / 共 {b}","{a} of {b}"],
  openMod: ["进入 {n} →","Open {n} →"],
  moreT: ["展开","More"],
  lessT: ["收起","Less"],
  fileStat: ["被 {a} 个文件用到 · 用到 {b} 个文件","used by {a} files · uses {b} files"],
  upTitle: ["改动它会波及谁（往上游）","What a change here may affect (upstream)"],
  dnTitle: ["它依赖谁（往下游）","What it depends on (downstream)"],
  moreSteps: ["显示第 {a}–{b} 步（共 {n} 个模块）","Show steps {a}–{b} ({n} modules)"],
  sent: ["发出：","from "],
  ans: ["应答：","answered by "],
  symAll: ["… 共 {n} 个","… {n} in all"],
  notes: ["仅说明","notes only"],
  scores: ["三项分数","The three scores"],
  tagMod: ["模块","module"],
  tagDir: ["文件夹","folder"],
  tagFile: ["文件","file"],
  tagReq: ["请求","request"],
  tagFlow: ["流程","flow"],
  tagTerm: ["术语","term"],
  prev: ["上一步","Previous"],
  next: ["下一步","Next"],
  backFlow: ["回到流程","Back to flows"],
  stepOf: ["第 {a} 步 / 共 {b} 步","Step {a} of {b}"],
  tabOwn: ["软件自带的数据","The software's own data"],
  from: ["取自","from"],
  oClosure: ["这个计算进程加载的模块（它的闭包）","Modules this worker loads (its closure)"],
  oClosureSub: ["这些文件的摘要就是这个进程结果的缓存键里的“代码”：其中任何一个变了，它的结果都要重算。","The digests of these files are the “code” in the key of this worker’s results: a change in any of them means its results are computed again."],
  oRes: ["它声明的资源文件","Resource files it declares"],
  oIn: ["它在这些计算进程的闭包里","It is in the closure of these workers"],
  oInSub: ["改动这个文件，会改变下面这些进程的结果的缓存键。","A change in this file changes the keys of the results of the workers below."],
  oWorkers: ["计算进程清单","The workers"],
  oCol: [["计算进程","worker"],["模块数","modules"],["资源文件","resources"]],
  oCmds: ["命令行的命令表","The command table"],
  oSub: ["需带子命令","needs a subcommand"],
  oVersion: ["打印版本号：","Prints the version: "],
  oKinds: {"function":["函数","functions"],"exception":["异常类","exception classes"],"protocol":["协议类","protocol classes"],"class":["数据类","classes"],"value":["常量","values"],"attribute":["属性","attributes"]},
  featNav: [["workspace",["workspace/","projects/"]],["layouts",["library/","layout/","design/","electrodes/"]],["analysis",["decision/","robustness/","reception/","data/"]],["findings",["overview/","results/"]]],
  shared: ["无独立页面的共用部件","Shared pieces without a page"],
  oOpts: ["{n} 个选项","{n} options"],
  oEnv: ["环境变量","Environment variables"],
  oPy: ["公开的 Python 名字","Public Python names"],
  oGroups: ["插件入口点组","Plugin entry-point groups"],
  oFormats: ["数据格式及其版本","Data formats and their versions"],
  oRoutes: ["OpenAPI 里的接口路由","Routes in the OpenAPI document"],
  oSchemas: ["请求格式（{n} 个）","Request schemas ({n})"],
  oPk: ["数据包","Data packages"],
  oPkCol: [["名称","name"],["版本","version"],["种类","kind"],["大小","size"],["依赖","requires"]],
  oBundle: ["基础数据包 {id}：{n} 个文件，{s}","Base bundle {id}: {n} files, {s}"],
  oNav: ["界面的分组和页面名称","Groups and page names of the interface"],
  gloss: ["术语表","Glossary"],
  glossSub: ["图里反复出现的词，先在这里说清楚。","The words this map keeps using, explained once."],
  tabCode: ["代码", "Code"],
  cNote: ["讲解", "Explanations"],
  cLoad: ["正在读取代码…", "Loading the code…"], cFail: ["读不到这份代码文件。可以在 GitHub 上看：", "The code file could not be loaded. Read it on GitHub: "],
  cGit: ["在 GitHub 上看这个文件", "This file on GitHub"], cDiscuss: ["在 GitHub 上讨论", "Discuss on GitHub"], cUsed: ["用到它的文件：", "Used by: "],
  cOutline: ["大纲", "Outline"], cWhole: ["整个文件", "The whole file"], cStale: ["这段讲解写于代码改动之前，可能已不准确", "This note was written before the code changed and may be out of date"],
  cKeys: ["会改变缓存键：已保存的结果要重算", "changes cache keys: saved results are recomputed"],
  cHere: ["我的笔记只保存在这个浏览器里，别人看不到；清除浏览器数据会把它们一并删掉，重要的笔记请下载 JSON 备份。", "My notes are kept in this browser only; nobody else sees them. Clearing the browser's data deletes them, so download the JSON to keep a copy."],
  cLine: ["第 {n} 行", "line {n}"], cPlace: ["在这里写下你的理解、疑问或想法…", "Write what you understood, a question or an idea…"],
  cCopy: ["这里的代码是生成这张图时（{v}）的副本，仓库里的代码可能已经更新。", "The code is a copy made when the map was built ({v}); the repository may be newer."],
  cKind: {"accuracy": ["准确性", "accuracy"], "robustness": ["稳健性", "robustness"], "simplicity": ["简化", "simplicity"], "documentation": ["文档", "documentation"]},
  hNotes: ["我的笔记", "My notes"], nNone: ["还没有笔记。在任何一个带“代码”页签的文件里，点行号或“＋ 写笔记”就可以写。", "No notes yet. In any file with a Code tab, select a line number or “+ Add a note”."],
  nCopy: ["复制为 Markdown", "Copy as Markdown"], nCopied: ["已复制", "Copied"], nExport: ["下载 JSON", "Download JSON"], nImport: ["导入 JSON", "Import JSON"], nBad: ["这个文件不是导出的笔记。", "This file is not an export of notes."],
  nFull: ["浏览器不允许保存（可能关闭了本地存储）。", "The browser refused to save (local storage may be off)."],
  tagSym: ["函数、类或方法", "function, class or method"],
  cPublic: ["讲解和改进建议随这张图一起公开，任何人都能看到；想纠正或补充，请点“在 GitHub 上讨论”。“我的笔记”只保存在你的这个浏览器里。点行号可以在那一行写笔记。", "Explanations and suggestions are part of the published map and anyone can read them; to correct one, use Discuss on GitHub. My notes stay in this browser. Select a line number to write a note on that line."],
  cKeysT: ["改动这个文件会改变结果键里的代码摘要，已保存的结果不再被复用；这类改动会攒在一起一次完成。", "Editing this file changes the code digest inside every result key, so results already saved are not reused. Such changes are collected and made together."],
  cTake: ["在 GitHub 上讨论或认领", "Discuss or take this on GitHub"],
  cUsed: ["用到它的文件：", "Files that use it: "],
  cWrap: ["长行换行", "Wrap long lines"],
  cAddAt: ["在第 {n} 行写笔记", "Add a note at line {n}"],
  cEmpty: ["要删掉这条笔记，请点“删除”。", "To remove the note, use Delete."],
  cGone: ["已删除", "Deleted"],
  cUndo: ["撤销", "Undo"],
  cNoCode: ["打开这个文件的页面（它的代码不在图里）", "Opens the file's page; its code is not in the map"],
  cTabN: ["{n} 个函数和类", "{n} functions and classes"],
  nIn: ["已导入 {n} 条笔记（{m} 条原来就有）。", "Imported {n} notes ({m} already here)."],
  cSug: ["改进建议", "Suggestions"],
  cMine: ["我的笔记", "My notes"],
  cMoved: ["写这条笔记时的那一行已经变了", "The line this note was written on has changed"],
  cAdd: ["＋ 写笔记", "+ Add a note"],
  cSave: ["保存", "Save"],
  cCancel: ["取消", "Cancel"],
  cDelete: ["删除", "Delete"],
  cEdit: ["修改", "Edit"],
};
const KIND = { h: ['HTTP', 'HTTP'], s: ['启动进程', 'starts process'], r: ['读取文件', 'reads file'], g: ['生成', 'generates'] };
const PREFIX = {}; for (const id in D.mods) if (D.mods[id].prefix) PREFIX[id] = D.mods[id].prefix;
const VER = D.own.versions.unreleased ? [D.own.versions.version + ' 版之后的开发版本', 'the development version after ' + D.own.versions.version] : [D.own.versions.version + ' 版', 'version ' + D.own.versions.version];
const F = D.F;
const MODORDER = []; const LAYEROF = {};
LAYERS.forEach(l => l.groups.forEach(g => g.mods.forEach(m => { MODORDER.push(m); LAYEROF[m] = l; })));
const within = (path, base) => path === base || path.startsWith(base + '/');
const longest = path => { let best = null, len = -1; for (const id in PREFIX) if (within(path, PREFIX[id]) && PREFIX[id].length > len) { best = id; len = PREFIX[id].length; } return best; };
const FM = F.map(f => longest(f[0]));
const FIDX = {}; F.forEach((f, i) => { FIDX[f[0]] = i; });
const OUT = F.map(() => []), IN = F.map(() => []);
for (const [a, b, k] of D.E) if (FM[a] && FM[b]) { OUT[a].push([b, k]); IN[b].push([a, k]); }
const DIRS = [];
F.forEach((f, i) => { if (!FM[i]) return; const base = PREFIX[FM[i]]; const rel = f[0].slice(base.length + 1).split('/'); for (let n = 1; n < rel.length; n++) { const d = base + '/' + rel.slice(0, n).join('/'); if (!DIRS.includes(d)) DIRS.push(d); } });
const MODHASH = {}; for (const id in D.mods) MODHASH[id.replace(/\./g, '-')] = id;
const dirMod = longest;
const DIRCOUNT = {}; F.forEach((f, i) => { if (FM[i]) DIRS.forEach(d => { if (f[0].startsWith(d + '/') && dirMod(d) === FM[i]) DIRCOUNT[d] = (DIRCOUNT[d] || 0) + 1; }); });

const entHash = e => e.t === 'm' ? 'm-' + e.id.replace(/\./g, '-') : e.t === 'd' ? 'd-' + DIRS.indexOf(e.path) : 'f-' + e.i;
function parseHash() {
  const h = location.hash.slice(1); let m;
  if ((m = h.match(/^m-(.+)$/)) && MODHASH[m[1]]) return { t: 'm', id: MODHASH[m[1]] };
  if ((m = h.match(/^d-(\d+)$/)) && DIRS[+m[1]]) return { t: 'd', path: DIRS[+m[1]] };
  if ((m = h.match(/^f-(\d+)$/)) && F[+m[1]] && FM[+m[1]]) return { t: 'f', i: +m[1] };
  return null;
}
const SCROLL = {}; let fresh = false;
const here = () => location.hash.slice(1) || 'top';
function go(e) { SCROLL[here()] = scrollY; fresh = true; const h = e ? entHash(e) : 'top'; if (here() === h) route(); else location.hash = h; }
const entMod = e => e.t === 'm' ? e.id : e.t === 'd' ? dirMod(e.path) : FM[e.i];
const entBase = e => e.t === 'm' ? PREFIX[e.id] : e.t === 'd' ? e.path : F[e.i][0];
function entFiles(e) {
  if (e.t === 'f') return [e.i];
  if (e.t === 'm') return F.map((_, i) => i).filter(i => FM[i] === e.id);
  const mod = dirMod(e.path); return F.map((_, i) => i).filter(i => FM[i] === mod && F[i][0].startsWith(e.path + '/'));
}
function childOf(i, e) { const base = entBase(e), rel = F[i][0].slice(base.length + 1); const cut = rel.indexOf('/'); if (cut < 0) return 'f:' + i; const d = base + '/' + rel.slice(0, cut); return DIRCOUNT[d] === 1 ? 'f:' + i : 'd:' + d; }
const keyEnt = k => k[0] === 'f' ? { t: 'f', i: +k.slice(2) } : { t: 'd', path: k.slice(2) };
const baseName = p => p.slice(p.lastIndexOf('/') + 1);
const chipName = p => { const b = baseName(p); if (!/^(page\.tsx|__init__\.py|index\.tsx?|cli\.py)$/.test(b)) return b; const cut = p.lastIndexOf('/', p.lastIndexOf('/') - 1); return p.slice(cut + 1); };
const fdesc = i => (lang === 'zh' ? F[i][2] : F[i][3]) || F[i][3] || '';
const tpl = (pair, vars) => L(pair).replace(/\{(\w)\}/g, (_, k) => typeof vars === 'object' ? vars[k] : vars);
const count = (n, zh, one, many) => lang === 'zh' ? `${fmt(n)} ${zh}` : `${fmt(n)} ${n === 1 ? one : many}`;
const nFiles = n => count(n, '个文件', 'file', 'files'), nLines = n => count(n, '行', 'line', 'lines');
const entName = e => e.t === 'm' ? e.id : e.t === 'd' ? baseName(e.path) + '/' : chipName(F[e.i][0]);

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const btn = (cls, text, fn) => { const b = el('button', cls, text); b.type = 'button'; b.addEventListener('click', fn); return b; };
const arrow = () => { const d = el('div'); d.innerHTML = '<svg width="14" height="26" viewBox="0 0 14 26" aria-hidden="true"><line x1="7" y1="0" x2="7" y2="20" stroke="currentColor" stroke-width="1.5"/><polygon points="2,18 12,18 7,26" fill="currentColor"/></svg>'; return d.firstChild; };
const fileChip = (i, cur) => { const c = btn('fchip' + (cur ? ' cur' : ''), chipName(F[i][0]), () => go({ t: 'f', i })); c.title = F[i][0] + (fdesc(i) ? '\n' + fdesc(i) : ''); return c; };
function chipList(box, idxs, cap) {
  const draw = all => { box.querySelectorAll('.fchip').forEach(x => x.remove()); (all ? idxs : idxs.slice(0, cap)).forEach(i => box.append(fileChip(i)));
    if (idxs.length > cap) box.append(btn('fchip more', all ? L(T2.less) : tpl(T2.more, idxs.length - cap), () => draw(!all))); };
  draw(false);
}
function partName(name) {
  const cut = name.indexOf(' / ');
  if (cut < 0 || !/[\u4e00-\u9fff]/.test(name.slice(0, cut))) return lang === 'zh' ? name.replace(/\((\d+) (test )?files\)/, '（$1 个文件）') : name;
  const tail = name.slice(cut + 3), paren = tail.match(/\s*[(（][^()（）]*[)）]\s*$/);
  return lang === 'zh' ? name.slice(0, cut) + (paren ? ' ' + paren[0].trim() : '') : tail;
}

let flow = -1, step = -1, etab = 'rel', nextTab = null, nextSym = null, flash = null, pendingY = null;
const drafts = {};
const TAB = {};
const jump = hash => { if (here() === hash) return; SCROLL[here()] = scrollY; fresh = true; location.hash = hash; };
const HTABS = { top: 'map', points: 'about', glossary: 'gloss', imports: 'dep', storage: 'store', notes: 'notes' };
const SHORT = { enter: [['浏览器、命令行、Python 脚本、插件', 'Browser, command line, Python scripts, plugins'], ['HTTP /api（JSON）· 命令行和 Python API 不经过队列', 'HTTP /api (JSON) · the CLI and the Python API skip the queue']], service: [['收请求、排队、保存结果', 'Takes requests, queues, keeps results'], ['排队 → 两条车道 → 启动独立进程', 'queue → two lanes → separate process']], worker: [['每次计算一个独立进程', 'One separate process per calculation'], ['调用用例', 'calls a use case']], use: [['把一次计算串成完整的事', 'One calculation as a complete job'], ['调用科学代码', 'calls the science']], science: [['分数、几何、搜索、仿真', 'Scores, geometry, search, simulation'], ['读取经 SHA-256 核对的数据', 'reads SHA-256-checked data']], data: [['头模、前向场和预先算好的表', 'Head models, forward fields, precomputed tables']], eng: [['测试、发布、文档', 'Tests, release, documentation']] };

function renderHome() {
  for (const [id, key] of [['t-map', 'map'], ['t-mapsub', 'mapsub'], ['t-dep', 'dep'], ['t-depsub', 'depsub'], ['t-store', 'store'], ['t-storesub', 'storesub'], ['t-tiers', 'tiers'], ['t-tierssub', 'tierssub']])
    document.getElementById(id).textContent = L(TEXT[key]);
  document.getElementById('t-gloss').textContent = L(T2.gloss); document.getElementById('t-glosssub').textContent = L(T2.glossSub);
  const stats = document.getElementById('stats'); stats.replaceChildren();
  for (const [value, label, note] of STATS) { const li = el('li'); li.append(el('b', '', value()), el('span', '', L(label) + ' · ' + note())); stats.append(li); }
  const sc = document.getElementById('scores'); sc.replaceChildren(el('h3', '', L(T2.scores))); SCORES.forEach(([n, t]) => { const p = el('p'); p.append(el('b', '', n + ' '), L(t)); sc.append(p); });
  const ideas = document.getElementById('ideas'); ideas.replaceChildren();
  for (const [h, p] of IDEAS) { const d = el('div', 'idea'); d.append(el('h3', '', L(h)), el('p', '', L(p))); ideas.append(d); }
  const rd = document.getElementById('routes'); rd.replaceChildren(el('h3', '', L(T2.rdTitle)), el('p', 'sub', L(T2.rdSub)));
  for (const [who, steps] of ROUTES) { const d = el('div', 'idea route'), ol = el('ol'); d.append(el('h3', '', L(who)), ol);
    steps.forEach(([path, why]) => { const i = FIDX[path], li = el('li'); if (i == null || !FM[i]) return; li.append(fileChip(i), ' ', L(why)); ol.append(li); }); rd.append(d); }
  const layers = document.getElementById('layers'); layers.replaceChildren();
  LAYERS.forEach((layer, i) => {
    const sec = el('section', 'layer'); sec.style.setProperty('--hue', `var(--l-${layer.hue})`);
    const head = el('header'); head.title = L(layer.note); head.append(el('span', 'n', String(i + 1).padStart(2, '0')), el('h3', '', L(layer.name)), el('p', '', L(SHORT[layer.id][0]))); sec.append(head);
    for (const group of layer.groups) {
      const cards = el('div', 'cards');
      for (const id of group.mods) {
        const m = D.mods[id], b = btn('card', null, () => go({ t: 'm', id })); b.dataset.id = id;
        const n = entFiles({ t: 'm', id }), lines = n.reduce((s, x) => s + F[x][1], 0);
        b.append(el('span', 'step'), el('span', 'id', id), el('span', 'role', lang === 'zh' ? m.rz : m.re));
        if (!n.length) { b.classList.add('notes'); b.append(el('span', 'ntag', L(T2.notes))); }
        b.title = n.length ? `${nFiles(n.length)} · ${nLines(lines)}` : m.size ? `${nFiles(m.size[0])} · ${nLines(m.size[1])}` : '';
        cards.append(b);
      }
      if (group.label) { const g = el('div', 'group'), gl = el('div', 'gl'); const web = D.own.versions.web; gl.append(el('b', '', group.label[0]), ' ' + (group.label[0] === 'webapp/' ? (lang === 'zh' ? '网页端' : 'Browser interface') + ` · React ${web.react} · three ${web.three} · TypeScript ${web.typescript}` : lang === 'zh' ? group.label[1] : group.label[2])); g.append(gl, cards); sec.append(g); }
      else if (layer.groups.length > 1) { const g = el('div', 'group'); g.append(cards); sec.append(g); }
      else sec.append(cards);
    }
    layers.append(sec);
    if (layer.next) { const c = el('div', 'conn'); c.title = L(layer.next); c.append(arrow(), el('span', '', L(SHORT[layer.id][1]))); layers.append(c); }
    else if (i < LAYERS.length - 1) layers.append(el('div', 'conn'));
  });
  const gl = document.getElementById('gloss'); gl.replaceChildren();
  for (const [term, text, , code] of GLOSSARY) { const d = el('div', 'gterm'), dd = el('dd', '', L(text)); d.append(el('dt', '', L(term)), dd); if (code && FIDX[code[0]] != null && CODE[FIDX[code[0]]]) { const b = btn('clink', L(T2.glCode), () => { nextTab = 'code'; nextSym = code[1]; go({ t: 'f', i: FIDX[code[0]] }); }); b.title = code[0] + ' · ' + code[1]; dd.append(' ', b); } gl.append(d); if (flash === term[0]) { d.classList.add('flash'); requestAnimationFrame(() => d.scrollIntoView({ block: 'center' })); setTimeout(() => d.classList.remove('flash'), 2500); flash = null; } }
  const dep = document.getElementById('dep'); dep.replaceChildren();
  const cnt = {}; let max = 1;
  for (const [a, b, n] of D.edges) { cnt[a + '>' + b] = n; if (n > max) max = n; }
  const thead = el('thead'), hr = el('tr'); hr.append(el('th', 'r', lang === 'zh' ? '导入 →' : 'imports →'));
  for (const c of ORDER) { const th = el('th'); th.append(el('span', '', c)); hr.append(th); }
  thead.append(hr); dep.append(thead);
  const tbody = el('tbody');
  for (const r of ORDER) {
    const tr = el('tr'); tr.append(el('th', 'r', r));
    for (const c of ORDER) {
      const n = cnt[r + '>' + c], td = el('td', r === c ? 'self' : '', n ? String(n) : '');
      if (n) { td.style.background = `color-mix(in srgb, var(--accent) ${Math.round(14 + 56 * Math.sqrt(n / max))}%, transparent)`; td.title = `${r} → ${c}: ${n}`; }
      tr.append(td);
    }
    tbody.append(tr);
  }
  dep.append(tbody);
  const places = document.getElementById('places'); places.replaceChildren();
  for (const [name, where, items] of PLACES) { const d = el('div', 'place'), ul = el('ul'); for (const it of items) ul.append(el('li', '', L(it))); d.append(el('h3', '', L(name)), el('div', 'where', where[0]), ul); places.append(d); }
  const tiers = document.getElementById('tiers'); tiers.replaceChildren();
  for (const [when, what] of TIERS) { const li = el('li'); li.append(el('b', '', L(when)), el('span', '', L(what))); tiers.append(li); }
  renderHomeFlows(); renderHomeTabs();
}
function renderHomeFlows(focus) {
  const bar = document.getElementById('flowbar'); bar.replaceChildren(el('span', 'fbl', L(T2.flowBar)));
  FLOWS.forEach((f, i) => { const b = btn('fbtn', L(f.name), () => { flow = flow === i ? -1 : i; step = -1; renderHomeFlows(['f', i]); }); b.setAttribute('aria-pressed', i === flow); bar.append(b); });
  const panel = document.getElementById('panel'), body = document.getElementById('pbody'); body.replaceChildren();
  panel.hidden = flow < 0; document.getElementById('mainmap').classList.toggle('withpanel', flow >= 0);
  const lit = new Map();
  if (flow >= 0) {
    const narrow = matchMedia('(max-width: 1020px)').matches;
    const headRow = el('div', 'prow'); headRow.append(el('h3', 'ptitle', L(FLOWS[flow].name)), btn('pclose', '×', () => { flow = -1; step = -1; renderHomeFlows(); }));
    body.append(headRow, el('p', 'hint', L(TEXT.flowHint)));
    const ol = el('ol', 'steps');
    FLOWS[flow].steps.forEach(([mods, text], i) => {
      const li = el('li', i === step ? 'on' : ''); li.tabIndex = 0; li.setAttribute('role', 'button'); li.setAttribute('aria-pressed', i === step); const who = el('span', 'who'); mods.forEach(m => who.append(btn('mchip', m, ev => { ev.stopPropagation(); nextTab = 'flow'; go({ t: 'm', id: m }); }))); li.append(L(text), who);
      const pickStep = () => { step = step === i ? -1 : i; renderHomeFlows(['s', i]); if (step >= 0) document.querySelector(`.card[data-id="${mods[0]}"]`)?.scrollIntoView({ block: narrow ? 'start' : 'nearest', behavior: 'smooth' }); };
      li.addEventListener('click', pickStep); li.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickStep(); } });
      ol.append(li);
    });
    body.append(ol);
    if (focus && focus[0] === 's') ol.children[focus[1]]?.focus({ preventScroll: true });
    FLOWS[flow].steps.forEach(([mods], i) => { if (step < 0 || step === i) mods.forEach(m => { if (!lit.has(m)) lit.set(m, []); lit.get(m).push(i + 1); }); });
  }
  if (focus && focus[0] === 'f') bar.querySelectorAll('.fbtn')[focus[1]]?.focus({ preventScroll: true });
  const sb = document.getElementById('stepbar');
  sb.hidden = !(matchMedia('(max-width: 1020px)').matches && flow >= 0 && step >= 0 && parseHash() === null && (HTABS[here()] || 'map') === 'map');
  document.body.classList.toggle('hasbar', !sb.hidden);
  if (!sb.hidden) { const N = FLOWS[flow].steps.length, mv = d => { step = Math.min(N - 1, Math.max(0, step + d)); renderHomeFlows(); document.querySelector('.card.lit')?.scrollIntoView({ block: 'center', behavior: 'smooth' }); };
    const prev = btn('', L(T2.prev), () => mv(-1)), next = btn('', L(T2.next), () => mv(1)); prev.disabled = step === 0; next.disabled = step === N - 1;
    const text = el('div', 'sbt'); text.append(el('b', '', tpl(T2.stepOf, { a: step + 1, b: N })), ' ' + L(FLOWS[flow].steps[step][1]));
    sb.replaceChildren(text, prev, next, btn('', L(T2.backFlow), () => document.getElementById('panel').scrollIntoView({ block: 'start', behavior: 'smooth' })), btn('sbx', '×', () => { step = -1; renderHomeFlows(); })); }
  document.getElementById('layers').classList.toggle('dim', flow >= 0);
  document.querySelectorAll('.card').forEach(c => { const on = lit.has(c.dataset.id); c.classList.toggle('lit', on); c.querySelector('.step').textContent = on ? lit.get(c.dataset.id).join(' · ') : ''; });
}
function renderHomeTabs() {
  const tab = HTABS[here()] || 'map', nav = document.getElementById('htabs'); nav.replaceChildren();
  for (const [hash, key, label] of [['top', 'map', T2.hMap], ['points', 'about', T2.hAbout], ['glossary', 'gloss', T2.hGloss], ['imports', 'dep', T2.hDep], ['storage', 'store', T2.hStore], ['notes', 'notes', T2.hNotes]]) {
    const b = btn('', L(label), () => jump(hash)); b.setAttribute('role', 'tab'); b.setAttribute('aria-selected', key === tab); nav.append(b); }
  nav.setAttribute('role', 'tablist'); document.getElementById('t-lede').hidden = tab !== 'map';
  document.querySelectorAll('#home [data-tab]').forEach(p => { p.hidden = p.dataset.tab !== tab; });
  if (tab === 'notes') renderMyNotes();
}
function groupsOf(e, files, dir) {
  const S = new Set(files), mod = entMod(e), groups = new Map(), adj = dir === 'in' ? IN : OUT;
  for (const i of files) for (const [j, k] of adj[i]) {
    if (S.has(j)) continue;
    const key = FM[j] === mod && e.t !== 'm' ? 'same' : FM[j];
    if (!groups.has(key)) groups.set(key, { key, files: new Set(), hardFiles: new Set(), kinds: {}, kids: new Set(), per: new Map() });
    const g = groups.get(key); g.files.add(j); g.kinds[k] = (g.kinds[k] || 0) + 1; if (k !== 'l' && k !== 't') g.hardFiles.add(j);
    if (e.t !== 'f') { const c = childOf(i, e); g.kids.add(c); if (!g.per.has(c)) g.per.set(c, new Set()); g.per.get(c).add(j); }
  }
  const rank = k => k === 'same' ? -1 : MODORDER.indexOf(k);
  return [...groups.values()].sort((a, b) => rank(a.key) - rank(b.key));
}
function groupBox(g, side, open) {
  const box = el('div', 'grp'); box.dataset.g = side + ':' + g.key; box._g = g; box._open = !!open;
  const gt = el('div', 'gt'); gt.setAttribute('role', 'button'); gt.tabIndex = 0;
  const cnt = el('span', 'cnt', String(g.files.size)), tg = el('span', 'gtoggle');
  gt.append(el('span', 'gname', g.key === 'same' ? L(T2.same) : g.key));
  for (const k of ['h', 's', 'r', 'g']) if (g.kinds[k]) gt.append(el('span', 'badge ' + k, L(KIND[k])));
  gt.append(cnt, tg); box.append(gt);
  const soft = g.files.size - g.hardFiles.size; gt.title = nFiles(g.files.size) + (g.key !== 'same' && D.mods[g.key] ? '\n' + (lang === 'zh' ? D.mods[g.key].rz : D.mods[g.key].re) : '') + (soft ? '\n' + tpl(T2.soft, soft) : '');
  const fl = el('div', 'fl'); box.append(fl); const byPath = set => [...set].sort((a, b) => F[a][0] < F[b][0] ? -1 : 1);
  const toggle = () => { box._open = !box._open; box._show(null); };
  gt.addEventListener('click', toggle); gt.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggle(); } });
  box._show = key => { fl.hidden = !key && !box._open; tg.textContent = box._open ? '▾' : '▸'; gt.setAttribute('aria-expanded', !fl.hidden);
    cnt.textContent = key ? tpl(T2.ofN, { a: g.per.get(key).size, b: g.files.size }) : String(g.files.size);
    if (fl.hidden) return; chipList(fl, byPath(key ? g.per.get(key) : g.files), key ? 12 : 8);
    if (g.key !== 'same') fl.prepend(btn('enterbtn', tpl(T2.openMod, g.key), () => go({ t: 'm', id: g.key }))); };
  box._show(null);
  return box;
}
const kidDesc = i => F[i][5] ? fdesc(i).replace(/^地址 \/[^：]*：/, '') : fdesc(i);
function kidBox(key, e, files) {
  const ent = keyEnt(key), b = btn('kid', null, () => go(ent)); b.dataset.k = key;
  const mine = ent.t === 'f' ? [ent.i] : files.filter(i => F[i][0].startsWith(ent.path + '/'));
  b._name = ent.t === 'd' ? baseName(ent.path) + '/' : F[ent.i][0].slice(entBase(e).length + 1);
  b._desc = ent.t === 'f' ? kidDesc(ent.i) : nFiles(mine.length) + (lang === 'zh' ? '：' : ': ') + mine.slice(0, 6).map(i => baseName(F[i][0])).join(', ') + (mine.length > 6 ? ' …' : '');
  const page = ent.t === 'f' && F[ent.i][5] ? Object.values(O.nav.tabs).flat().find(t => '/' + (t[0] === 'home' ? '' : t[0]) === F[ent.i][5]) : null;
  b.append(el('span', 'kn', ent.t === 'f' && F[ent.i][5] ? F[ent.i][5] + (page ? '  ' + (lang === 'zh' ? page[1] : page[2] || page[1]) : '') : b._name));
  if (ent.t === 'd') b.append(el('span', 'km', String(mine.length)));
  b.title = b._name + '\n' + b._desc;
  return b;
}
function relationsInside(kids, files, e) {
  const S = new Set(files), mk = () => new Map(kids.map(k => [k, new Set()])), pred = mk(), succ = mk(), hardPred = mk(), hardSucc = mk();
  for (const i of files) for (const [j, k] of OUT[i]) if (S.has(j)) { const a = childOf(i, e), b = childOf(j, e); if (a === b) continue; succ.get(a).add(b); pred.get(b).add(a); if (k === 'i') { hardSucc.get(a).add(b); hardPred.get(b).add(a); } }
  const band = k => !hardPred.get(k).size ? 0 : !hardSucc.get(k).size ? 2 : 1;
  return { pred, succ, band };
}
function renderEntity(e) {
  const root = document.getElementById('entity'); root.replaceChildren();
  const mod = entMod(e), M = D.mods[mod], layer = LAYEROF[mod], files = PREFIX[mod] ? entFiles(e) : [];
  root.style.setProperty('--hue', `var(--l-${layer.hue})`);
  if (e.t === 'm' && files.length === 1 && F[files[0]][0] === PREFIX[mod]) e = { t: 'm', id: mod, single: files[0] };
  const single = e.t === 'f' || e.single != null, fileI = e.t === 'f' ? e.i : e.single;
  const crumbs = el('nav', 'crumbs'); crumbs.append(btn('', '← ' + L(T2.home), () => go(null)), el('span', 'sep', '›'), btn('', L(layer.name), () => go(null)), el('span', 'sep', '›'));
  const chain = [];
  if (e.t !== 'm') { chain.push([mod, { t: 'm', id: mod }]); const base = PREFIX[mod], path = entBase(e), rel = path.slice(base.length + 1).split('/');
    for (let n = 1; n < rel.length; n++) { const d = base + '/' + rel.slice(0, n).join('/'); if (DIRCOUNT[d] !== 1) chain.push([rel[n - 1] + '/', { t: 'd', path: d }]); } }
  chain.forEach(([label, target]) => crumbs.append(btn('', label, () => go(target)), el('span', 'sep', '›')));
  crumbs.append(el('span', 'here', entName(e)));
  root.append(crumbs);
  const head = el('div', 'ehead');
  head.append(el('h2', '', entName(e)), el('div', 'path', e.t === 'm' ? M.path : entBase(e)));
  if (e.t === 'm') { const dp = el('p', 'detail clamp', lang === 'zh' ? M.dz : M.de), tg = btn('dmore', L(T2.moreT), () => { const open = dp.classList.toggle('clamp'); tg.textContent = L(open ? T2.moreT : T2.lessT); }); head.append(el('p', 'role', lang === 'zh' ? M.rz : M.re), dp, tg); }
  if (e.t === 'f') head.append(el('p', 'role', fdesc(e.i)));
  if (e.t === 'd') head.append(el('p', '', tpl(T2.folder, { m: mod, n: files.length }) + files.slice(0, 6).map(i => baseName(F[i][0])).join(lang === 'zh' ? '、' : ', ') + (files.length > 6 ? ' …' : '')));
  const meta = el('div', 'meta');
  if (files.length) meta.append(el('span', '', e.t === 'f' ? nLines(F[e.i][1]) : `${nFiles(files.length)} · ${nLines(files.reduce((s, x) => s + F[x][1], 0))}`));
  if (fileI != null && F[fileI][5]) meta.append(el('span', '', `${L(T2.route)} ${F[fileI][5]}`));
  head.append(meta);
  if (fileI != null && F[fileI][4]) { const s = el('div', 'syms'); s.append(el('b', '', L(T2.defines) + ' '), F[fileI][4].split(' ').join(' · ') + (F[fileI][7] > 10 ? ' ' + tpl(T2.symAll, F[fileI][7]) : '')); head.append(s); }
  root.append(head);
  if (!files.length) { root.appendChild(el('p', 'none', L(T2.nocode))).style.marginTop = '16px'; ownBlocks(e, mod, files).forEach(b => root.append(b)); root.append(aboutBox(M)); return; }
  // relations
  const panes = [], sect = el('section', 'pane');
  const ups = groupsOf(e, files, 'in'), downs = groupsOf(e, files, 'out');
  const lg = el('div', 'legend');
  const rel = el('div', 'rel');
  const left = el('div', 'col'); left.append(el('div', 'ct', L(T2.up) + ' →'));
  ups.forEach(g => left.append(groupBox(g, 'in', single))); if (!ups.length) left.append(el('div', 'none', L(T2.noneUp)));
  const right = el('div', 'col'); right.append(el('div', 'ct', '→ ' + L(T2.down)));
  downs.forEach(g => right.append(groupBox(g, 'out', single))); if (!downs.length) right.append(el('div', 'none', L(T2.noneDn)));
  const center = el('div', 'center');
  if (single) { const fb = el('div', 'filebox'); fb.append(el('div', 'big', chipName(F[fileI][0])), el('div', 'fstat', tpl(T2.fileStat, { a: new Set(IN[fileI].map(x => x[0])).size, b: new Set(OUT[fileI].map(x => x[0])).size }))); center.append(fb); }
  else {
    center.append(el('div', 'cn', `${entName(e)} · ${lang === 'zh' ? tpl(T2.inside, files.length) : tpl(T2.inside, nFiles(files.length))}`));
    const info = el('div', 'info'), l1 = el('div', 'i1'), l2 = el('div', 'i2'); info.append(l1, l2); center.append(info);
    const sw = (color, text) => { const s = el('span', 'isw'), b = el('b'); b.style.background = color; s.append(b, text); return s; };
    const idle = () => { l1.textContent = L(T2.idle); l1.title = ''; l2.replaceChildren(sw('var(--accent)', L(T2.cMe)), sw('var(--up)', L(T2.cUp)), sw('var(--dn)', L(T2.cDn))); }; idle();
    const kids = [...new Set(files.map(i => childOf(i, e)))];
    const { pred, succ, band } = relationsInside(kids, files, e);
    const nameOf = k => k[0] === 'f' ? F[+k.slice(2)][0].slice(entBase(e).length + 1) : k.slice(2).slice(entBase(e).length + 1) + '/';
    const deg = k => pred.get(k).size + succ.get(k).size;
    const top = new Set(kids.length > 8 ? [...kids].sort((a, b) => deg(b) - deg(a)).slice(0, 5).filter(k => deg(k) > 1) : []);
    const make = (title, tip, ks) => { if (!ks.length) return; const bd = el('div', 'band'); if (title) { const bl = el('div', 'bl', title); if (tip) bl.title = tip; bd.append(bl); }
      const grid = el('div', 'kids'); ks.forEach(k => { const b = kidBox(k, e, files); if (top.has(k)) b.classList.add('key'); grid.append(b); }); bd.append(grid); center.append(bd); };
    let G = D.groups[e.t === 'm' ? 'm:' + mod : 'd:' + e.path];
    if (e.t === 'm' && mod === 'webapp-features') { const nm = Object.fromEntries(O.nav.groups.map(g => [g[0], g])); G = T2.featNav.map(([g, ks]) => [nm[g][1], nm[g][2] || nm[g][1], ks]).concat([[T2.shared[0], T2.shared[1], ['conditions/', 'personalize/']]]); }
    if (e.t === 'm' && mod === 'webapp-app') G = O.nav.groups.map(([g, zh, en]) => [zh, en || zh, (O.nav.tabs[g] || []).map(t => t[0] === 'home' ? 'page.tsx' : t[0] + '/page.tsx')]);
    if (G) { const byName = new Map(kids.map(k => [nameOf(k), k])), used = new Set();
      G.forEach(g => { const ks = g[2].map(n => byName.get(n)).filter(k => k && !used.has(k)); ks.forEach(k => used.add(k)); make(lang === 'zh' ? g[0] : g[1], '', ks); });
      make(L(T2.other), '', kids.filter(k => !used.has(k)));
    } else { const sortKids = ks => ks.sort((a, b) => deg(b) - deg(a) || (a < b ? -1 : 1)), bands = [0, 1, 2].map(n => sortKids(kids.filter(k => band(k) === n))), labelled = bands.filter(b => b.length).length > 1 && kids.length > 6;
      if (labelled) bands.forEach((ks, n) => make(L([T2.bandTop, T2.bandMid, T2.bandBot][n]), L([T2.bandTopT, T2.bandMidT, T2.bandBotT][n]), ks)); else make('', '', sortKids([...kids])); }
    const clear = () => { if (!rel.classList.contains('focus')) return; rel.classList.remove('focus'); idle(); rel.querySelectorAll('.grp.hl').forEach(g => g._show(null)); rel.querySelectorAll('.me,.up,.dn,.hl').forEach(x => x.classList.remove('me', 'up', 'dn', 'hl')); };
    center.querySelectorAll('.kid').forEach(k => {
      const on = () => { clear(); rel.classList.add('focus'); k.classList.add('me'); const key = k.dataset.k; let g = 0;
        center.querySelectorAll('.kid').forEach(o => { if (pred.get(key).has(o.dataset.k)) o.classList.add('up'); else if (succ.get(key).has(o.dataset.k)) o.classList.add('dn'); });
        rel.querySelectorAll('.grp').forEach(b => { if (b._g.kids.has(key)) { g++; b.classList.add('hl'); b._show(key); } });
        l1.replaceChildren(el('b', '', k._name), ' ' + k._desc); l1.title = k._desc; l2.replaceChildren(sw('var(--up)', tpl(T2.inUp, { n: pred.get(key).size })), sw('var(--dn)', tpl(T2.inDn, { n: succ.get(key).size })), el('span', 'isw', tpl(T2.inOut, { n: g }))); };
      k.addEventListener('mouseenter', on); k.addEventListener('focus', on); k.addEventListener('mouseleave', clear); k.addEventListener('blur', clear);
    });
  }
  rel.append(left, center, right); sect.append(rel, lg); panes.push(['rel', T2.tabRel, null, sect]);
  const S = new Set(files);
  // http
  const links = D.H.filter(h => S.has(h[0]) || S.has(h[1]));
  if (links.length) {
    const hs = el('section', 'pane'); hs.append(el('p', 'sub', L(T2.httpSub)));
    const rows = new Map(); links.forEach(h => { const k = h[2] + ' ' + h[3] + ' ' + h[1]; if (!rows.has(k)) rows.set(k, { h, callers: new Set(), via: new Map() }); const r = rows.get(k); r.callers.add(h[0]); if (h[6] != null) r.via.set(h[0], h[6]); else if (r.h[6] != null) r.h = h; });
    const byRoute = new Map(); [...rows.values()].forEach(r => { if (!byRoute.has(r.h[1])) byRoute.set(r.h[1], []); byRoute.get(r.h[1]).push(r); });
    const grouped = rows.size > 12 && byRoute.size > 1; let ul = el('ul', 'httpl'), first = true;
    for (const [routeFile, list] of byRoute) { if (grouped) { const d = el('details', 'flowd'); d.open = first; first = false; const sm = el('summary', '', chipName(F[routeFile][0])); sm.append(el('i', '', String(list.length))); ul = el('ul', 'httpl'); d.append(sm, ul); hs.append(d); }
    list.forEach(({ h, callers, via }) => { const li = el('li'), ep = el('div', 'ep'); ep.append(el('b', '', (h[2] || 'GET') + ' '), h[3]); const ends = el('div', 'ends');
      if ([...callers].some(c => !via.has(c))) ends.append(L(T2.sent)); [...callers].filter(c => !via.has(c)).forEach(c => ends.append(fileChip(c, single && c === fileI))); const thru = new Map(); via.forEach((b, c) => { if (!thru.has(b)) thru.set(b, []); thru.get(b).push(c); }); thru.forEach((cs, b) => { const g = el('span', 'viag'); g.append(el('span', 'via', tpl(T2.via, chipName(F[b][0]))), fileChip(cs[0], single && cs[0] === fileI)); ends.append(g); cs.slice(1).forEach(c => ends.append(fileChip(c, single && c === fileI))); }); ends.append('→ ' + L(T2.ans), fileChip(h[1], single && h[1] === fileI));
      li.append(ep, ends, el('div', 'hd', lang === 'zh' ? h[4] : h[5])); ul.append(li); }); }
    if (!grouped) hs.append(ul); panes.push(['http', T2.tabHttp, rows.size, hs]);
  }
  // flows
  const base = entBase(e);
  const own = e.t === 'f' ? D.flows.filter(f => f.st.some(s => s[0].includes(e.i))) : D.flows.filter(f => f.s === base || (e.single != null && f.s === F[e.single][0]));
  const below = single ? [] : D.flows.filter(f => f.s.startsWith(base + '/') && longest(f.s) === mod);
  if (own.length + below.length) {
    const fs = el('section', 'pane'); if (single) fs.append(el('p', 'sub', L(T2.flowsSubF)));
    const chip = i => { const c = fileChip(i, single && i === fileI); if (FM[i] !== mod) { c.classList.add('ext'); c.textContent = FM[i] + ' · ' + chipName(F[i][0]); } return c; };
    const card = (f, open) => { const d = el('details', 'flowd'); d.open = open; const sm = el('summary', '', lang === 'zh' ? f.z : f.e);
      if (e.t === 'f') sm.append(el('i', '', f.s.replace(/^src\/eeglayoutlab\//, ''))); else if (f.s !== base && f.s.startsWith(base + '/')) sm.append(el('i', '', f.s.slice(base.length + 1)));
      d.append(sm); const ol = el('ol'); f.st.forEach(s => { const li = el('li', single && s[0].includes(fileI) ? 'mine' : ''); li.append(lang === 'zh' ? s[1] : s[2]); const c = el('div', 'fl'); s[0].forEach(i => c.append(chip(i))); li.append(c); ol.append(li); });
      d.append(ol); return d; };
    own.forEach((f, n) => fs.append(card(f, n === 0)));
    if (below.length) { if (own.length) fs.append(el('h4', 'fh4', L(T2.flowsBelow))); below.forEach((f, n) => fs.append(card(f, !own.length && n === 0))); }
    panes.splice(1, 0, ['flow', T2.tabFlow, own.length + below.length, fs]);
  }
  // trace
  const ts = el('section', 'pane'); ts.append(el('p', 'sub', L(T2.traceSub)));
  for (const [label, adj, down] of [[T2.upTitle, IN, false], [T2.dnTitle, OUT, true]]) {
    const seen = new Set(files), parent = new Map(); let frontier = files, rows = [], n = 0;
    while (frontier.length && n < 12) { const next = []; for (const i of frontier) for (const [j, k] of adj[i]) if (!seen.has(j)) { seen.add(j); parent.set(j, [i, k]); next.push(j); }
      if (!next.length) break; n++; const by = new Map(); next.forEach(j => { if (!by.has(FM[j])) by.set(FM[j], []); by.get(FM[j]).push(j); }); rows.push([n, [...by.entries()].sort((a, b) => MODORDER.indexOf(a[0]) - MODORDER.indexOf(b[0]))]); frontier = next; }
    ts.appendChild(el('h4', 'th4', L(label)));
    const box = el('div', 'trace');
    if (!rows.length) box.append(el('div', 'none', L(T2.none)));
    const pathBox = el('div', 'pathbox'); pathBox.hidden = true; let chosen = null;
    const hidePath = () => { pathBox.hidden = true; chosen?.classList.remove('on'); chosen = null; };
    const showPath = (j, chip, row) => { const chain = []; let cur = j; while (cur != null) { const p = parent.get(cur); chain.push([cur, p ? p[1] : null]); cur = p ? p[0] : null; }
      if (down) chain.reverse();
      chosen?.classList.remove('on'); chosen = chip; chip.classList.add('on');
      pathBox.replaceChildren(el('span', 'pl', L(T2.path))); pathBox.hidden = false; row.after(pathBox);
      chain.forEach(([f, k], n) => { const kind = down ? k : (chain[n - 1] || [])[1];
        if (n) pathBox.append(el('span', 'parrow' + (KIND[kind] ? ' ' + kind : ''), KIND[kind] ? `— ${L(KIND[kind])} →` : '→'));
        const c = fileChip(f); c.textContent = F[f][0].replace(/^src\/eeglayoutlab\//, ''); pathBox.append(c); }); };
    const closers = [];
    rows.forEach(([n, mods]) => { const row = el('div', 'trow'); row.append(el('div', 'tl', tpl(T2.step, n))); const cell = el('div'), tm = el('div', 'tm'), sub = el('div', 'tfiles'); sub.hidden = true; let openMod = null;
      const close = () => { sub.hidden = true; openMod = null; tm.querySelectorAll('.chip.on').forEach(x => x.classList.remove('on')); }; closers.push(close);
      mods.forEach(([m, list]) => { const ch = btn('chip', null, () => { const was = openMod === m; closers.forEach(c => c()); hidePath(); if (was) return;
          openMod = m; ch.classList.add('on'); sub.hidden = false; sub.replaceChildren(btn('enterbtn', tpl(T2.enter, m), () => go({ t: 'm', id: m })), el('span', 'tfh', L(T2.pickFile)));
          list.sort((a, b) => F[a][0] < F[b][0] ? -1 : 1).forEach(j => { const c = btn('fchip', chipName(F[j][0]), () => showPath(j, c, row)); c.title = F[j][0] + '\n' + fdesc(j); sub.append(c); }); });
        ch.append(m + ' '); ch.append(el('i', '', '×' + list.length)); tm.append(ch); });
      cell.append(tm, sub); row.append(cell); if (n > 3) row.hidden = true; box.append(row); });
    ts.append(box, pathBox);
    if (rows.length > 3) { const rest = rows.slice(3), mb = btn('morebtn', tpl(T2.moreSteps, { a: 4, b: rows.length, n: new Set(rest.flatMap(r => r[1].map(m => m[0]))).size }), () => { box.querySelectorAll('.trow[hidden]').forEach(r => { r.hidden = false; }); ts.dataset.more = '1'; mb.remove(); }); ts.append(mb); }
  }
  if (e.t === 'f' && CODE[e.i]) panes.unshift(['code', T2.tabCode, CODE[e.i][1], codePane(e.i)]);
  panes.push(['trace', T2.tabTrace, null, ts]);
  const ob = ownBlocks(e, mod, files); if (ob.length) { const op = el('section', 'pane ownp'); ob.forEach(b => op.append(b)); panes.push(['own', T2.tabOwn, ob.length, op]); }
  if (e.t === 'm' && (M.parts.length || M.facts.length)) panes.push(['about', T2.tabAbout, null, aboutBox(M)]);
  if (!panes.some(p => p[0] === etab)) etab = 'rel';
  const tabs = el('nav', 'etabs'); tabs.setAttribute('role', 'tablist'); root.append(tabs);
  const showTab = () => { tabs.querySelectorAll('button').forEach(b => b.setAttribute('aria-selected', b.dataset.k === etab)); panes.forEach(p => { p[3].hidden = p[0] !== etab; }); };
  panes.forEach(([k, label, n, node]) => { const b = btn('', null, () => { etab = k; TAB[here()] = k; showTab(); }); b.setAttribute('role', 'tab'); b.dataset.k = k; b.append(L(label)); if (n != null) b.append(el('i', '', String(n))); tabs.append(b); root.append(node); });
  showTab();
}
const O = D.own;
const fileOf = p => F.findIndex(f => f[0] === p);
const size = n => n >= 1e9 ? (n / 1e9).toFixed(2) + ' GB' : (n / 1e6).toFixed(0) + ' MB';
const pathChip = p => { const i = fileOf(p); if (i >= 0 && FM[i]) return fileChip(i); return el('span', 'fchip plain', p); };
function ownBlock(title, src, sub) { const b = el('div', 'oblock'), h = el('div', 'oh'); h.append(el('h4', '', title), el('span', 'osrc', L(T2.from) + ' '), pathChip(src)); b.append(h); if (sub) b.append(el('p', 'sub', sub)); return b; }
function table(cols, rows) { const t = el('table', 'otable'), hr = el('tr'); cols.forEach(c => hr.append(el('th', '', L(c)))); t.append(hr); rows.forEach(r => { const tr = el('tr'); r.forEach(c => { const td = el('td'); td.append(c); tr.append(td); }); t.append(tr); }); const w = el('div', 'tablewrap'); w.append(t); return w; }
function ownBlocks(e, mod, files) {
  const out = [], CL = 'src/eeglayoutlab/workers/closures.json', SF = 'contracts/public-surface.json', OA = 'contracts/generated/openapi.json';
  const workerFile = w => fileOf('src/eeglayoutlab/workers/' + w + '.py');
  const single = e.t === 'f' ? e.i : e.single;
  if (single != null) {
    const w = (F[single][0].match(/^src\/eeglayoutlab\/workers\/(\w+)\.py$/) || [])[1];
    if (w && O.closures.workers[w]) { const b = ownBlock(L(T2.oClosure) + ' · ' + O.closures.workers[w].length, CL, L(T2.oClosureSub)); const by = new Map(); O.closures.workers[w].forEach(p => { const i = fileOf(p); const m = i >= 0 ? FM[i] : '·'; if (!by.has(m)) by.set(m, []); by.get(m).push(p); });
      [...by.entries()].sort((a, c) => MODORDER.indexOf(a[0]) - MODORDER.indexOf(c[0])).forEach(([m, ps]) => { const row = el('div', 'orow'); row.append(el('b', '', m + ' ')); ps.forEach(p => row.append(pathChip(p))); b.append(row); });
      if (O.closures.resources[w].length) { const row = el('div', 'orow'); row.append(el('b', '', L(T2.oRes) + ' ')); O.closures.resources[w].forEach(p => row.append(pathChip(p))); b.append(row); } out.push(b); }
    const inW = Object.keys(O.closures.workers).filter(k => O.closures.workers[k].includes(F[single][0]) && workerFile(k) !== single);
    if (inW.length) { const b = ownBlock(L(T2.oIn) + ' · ' + inW.length + ' / ' + Object.keys(O.closures.workers).length, CL, L(T2.oInSub)); const row = el('div', 'orow'); inW.forEach(k => { const i = workerFile(k); row.append(i >= 0 ? fileChip(i) : el('span', 'fchip plain', k)); }); b.append(row); out.push(b); }
  }
  const pyNames = name => { const b = ownBlock(L(T2.oPy) + ' · ' + name, SF); const by = new Map(); O.surface.python[name].forEach(([n, k]) => { if (!by.has(k)) by.set(k, []); by.get(k).push(n); }); by.forEach((ns, k) => { const row = el('div', 'orow'); row.append(el('b', '', (T2.oKinds[k] ? L(T2.oKinds[k]) : k) + ' (' + ns.length + ') '), ns.join(' · ')); b.append(row); }); return b; };
  if (e.t === 'm' && e.single == null || e.single != null) {
    if (mod === 'workers' && e.single == null) { const b = ownBlock(L(T2.oWorkers) + ' · ' + Object.keys(O.closures.workers).length, CL); b.append(table(T2.oCol, Object.keys(O.closures.workers).map(w => { const i = workerFile(w); return [i >= 0 ? fileChip(i) : w, String(O.closures.workers[w].length), String(O.closures.resources[w].length)]; }))); out.push(b); }
    if (mod === 'cli') { const b = ownBlock(L(T2.oCmds) + ' · ' + O.surface.commands.length, SF); O.surface.commands.forEach(([name, opts, needs]) => { const d = el('details', 'ocmd'), sm = el('summary'); sm.append(el('code', '', 'eeglayoutlab ' + name), el('i', '', needs ? L(T2.oSub) : tpl(T2.oOpts, opts.length))); d.append(sm, el('div', 'oopts', opts.join('  '))); b.append(d); }); out.push(b);
      const vr = el('div', 'orow'); vr.append(L(T2.oVersion), el('code', '', O.surface.version.map(v => 'eeglayoutlab ' + v).join(' · '))); b.append(vr);
      const env = ownBlock(L(T2.oEnv), SF); env.append(el('div', 'orow', O.surface.environment.join(' · '))); out.push(env); }
    if (mod === 'api') out.push(pyNames('eeglayoutlab.api'));
    if (mod === 'plugins') { out.push(pyNames('eeglayoutlab.plugins'), pyNames('eeglayoutlab.plugins.testing')); const g = ownBlock(L(T2.oGroups), SF); g.append(el('div', 'orow', O.surface.plugin_groups.join(' · '))); out.push(g); }
    if (mod === 'server' || mod === 'schemas' || mod === 'contracts') { const b = ownBlock(L(T2.oRoutes) + ' · ' + O.openapi.routes.length, OA); b.append(table([['方法', 'method'], ['地址', 'path'], ['说明', 'summary']], O.openapi.routes.map(r => [r[0], r[1], r[2]])));
      const d = el('details', 'ocmd'), sm = el('summary', '', tpl(T2.oSchemas, O.openapi.schemas.length)); d.append(sm, el('div', 'oopts', O.openapi.schemas.join('  '))); b.append(d); out.push(b); }
    if (mod === 'schemas' || mod === 'contracts' || mod === 'jobs') { const b = ownBlock(L(T2.oFormats) + ' · ' + O.surface.formats.length, SF); b.append(table([['格式', 'format'], ['版本', 'versions']], O.surface.formats.map(([k, v]) => [k, v.map(x => x.slice(k.length + 1)).join(', ')]))); out.push(b); }
    if (mod === 'data-packages' || mod === 'data-tools') { const b = ownBlock(L(T2.oPk) + ' · ' + O.packages.list.length, 'data/packages.json'); b.append(table(T2.oPkCol, O.packages.list.map(p => [p[0], p[1], p[2], size(p[3]), p[5].join(', ')])));
      const bd = O.packages.bundle; const row = el('div', 'orow'); row.append(tpl(T2.oBundle, { id: bd.id, n: bd.files, s: size(bd.size) }) + ' ', el('span', 'osrc', L(T2.from) + ' '), pathChip('data/manifest.json')); b.append(row); out.push(b); }
    if (mod === 'webapp-app' || mod === 'webapp-features') { const b = ownBlock(L(T2.oNav), 'webapp/lib/workspace-navigation.ts'); O.nav.groups.forEach(([g, zh, en]) => { const row = el('div', 'orow'); row.append(el('b', '', (lang === 'zh' ? zh : en || zh) + ' ')); row.append((O.nav.tabs[g] || []).map(t => '/' + (t[0] === 'home' ? '' : t[0]) + ' ' + (lang === 'zh' ? t[1] : t[2] || t[1])).join(' · ')); b.append(row); }); out.push(b); }
  }
  return out;
}
// ---- reading the code of the modules that hold the algorithms
const CODE = D.code || {};
const codeCache = {}, codeWait = {};
window.archCode = d => { codeCache[d.p] = d; (codeWait[d.p] || []).forEach(done => done[0](d)); delete codeWait[d.p]; };
function loadCode(i) {
  const path = F[i][0]; if (codeCache[path]) return Promise.resolve(codeCache[path]);
  return new Promise((ok, fail) => { const first = !codeWait[path]; (codeWait[path] = codeWait[path] || []).push([ok, fail]); if (!first) return;
    const tag = document.createElement('script'); tag.src = 'code/' + CODE[i][0] + '.js';
    tag.onerror = () => { const waiting = codeWait[path] || []; delete codeWait[path]; waiting.forEach(done => done[1](new Error('load'))); };
    document.head.append(tag); });
}
const NOTES_KEY = 'arch-notes';
const myNotes = () => { try { const v = JSON.parse(localStorage.getItem(NOTES_KEY) || '{}'); return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; } catch (err) { return {}; } };
const saveNotes = all => { try { localStorage.setItem(NOTES_KEY, JSON.stringify(all)); return true; } catch (err) { return false; } };
const noteId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
const KEYWORDS = new Set('False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield'.split(' '));
const TOKEN = /([rRbBfFuU]{0,2}"""[\s\S]*?"""|[rRbBfFuU]{0,2}\'\'\'[\s\S]*?\'\'\'|[rRbBfFuU]{0,2}"(?:\\.|[^"\\\n])*"|[rRbBfFuU]{0,2}'(?:\\.|[^'\\\n])*')|(#[^\n]*)|(\b0[xX][\da-fA-F_]+|\b0[bB][01_]+|\b0[oO][0-7_]+|(?:\b\d[\d_]*\.?[\d_]*|\.\d[\d_]*)(?:[eE][+-]?\d+)?j?)|([A-Za-z_]\w*)|(@(?=[A-Za-z_]))|([\s\S])/g;
function codeLines(source, refs) {
  const at = new Map(); for (const name in refs) refs[name][2].forEach(([line, col]) => at.set(line + ':' + col, name));
  const lines = [[]]; let last = '', line = 1, col = 0, start = true;
  const put = (cls, text, ref) => text.split('\n').forEach((part, n) => { if (n) { lines.push([]); line++; col = 0; start = true; } if (part) { lines[lines.length - 1].push([cls, part, ref]); col += part.length; if (/\S/.test(part)) start = false; } });
  for (const m of source.matchAll(TOKEN)) {
    if (m[1] != null) put('s', m[1]); else if (m[2] != null) put('c', m[2]); else if (m[3] != null) put('n', m[3]);
    else if (m[4] != null) { const w = m[4], ref = at.get(line + ':' + col), soft = (w === 'match' || w === 'case') && start && !/^\s*[=.(,:\])]/.test(source.slice(m.index + w.length, m.index + w.length + 12));
      const cls = KEYWORDS.has(w) || soft ? 'k' : last === 'def' || last === 'class' ? 'd' : last === '@' ? 'a' : ref ? 'r' : '';
      put(cls, w, cls === 'r' ? ref : null); last = w; continue; }
    else if (m[5] != null) { put('a', '@'); last = '@'; continue; }
    else put('', m[6]);
    if (m[6] == null || /\S/.test(m[6])) last = '';
  }
  return lines;
}
function codePane(i) {
  const pane = el('section', 'pane codep'); pane.append(el('p', 'sub', L(T2.cLoad))); const y = pendingY;
  loadCode(i).then(d => drawCode(pane, i, d, y), () => { const p = el('p', 'none'); const a = el('a', '', F[i][0]); a.href = D.own.urls.source + '/blob/main/' + F[i][0]; p.append(L(T2.cFail), a); pane.replaceChildren(p); pendingY = null; });
  return pane;
}
function drawCode(pane, i, d, y) {
  const path = d.p, show = { note: true, sug: true, mine: true, wrap: innerWidth < 1200 };
  try { Object.assign(show, JSON.parse(localStorage.getItem('arch-code-show') || '{}')); } catch (err) {}
  const src = d.s.split('\n'), total = src[src.length - 1] === '' ? src.length - 1 : src.length, clamp = n => Math.min(Math.max(Math.round(+n) || 1, 1), Math.max(total, 1));
  const symAt = n => { let best = null; d.o.forEach(o => { if (o[2] <= n && n <= o[3] && (!best || o[2] >= best[2])) best = o; }); return best; };
  const bar = el('div', 'cbar'), body = el('div', 'cbody'), outline = el('nav', 'coutline'), code = el('div', 'ccode'), first = new Map();
  let undo = null;
  const keepPlace = act => { const rows = [...code.querySelectorAll('.cl')], row = rows.find(r => r.getBoundingClientRect().bottom > 70), id = row && row.id, top = row ? row.getBoundingClientRect().top : 0; act(); const again = id && code.querySelector('#' + id); if (again) scrollBy(0, again.getBoundingClientRect().top - top); };
  const jump = line => { const node = first.get(line) || code.querySelector('#L' + line); node?.scrollIntoView({ block: 'start' }); };
  const draw = () => {
    const mine = (myNotes()[path] || []).filter(n => n && typeof n.text === 'string').map(n => { const o = d.o.find(x => x[0] === n.sym); const line = clamp(o ? Math.min(o[2] + (+n.off || 0), o[3]) : n.line); return { n, line, moved: (src[line - 1] || '').trim() !== String(n.code || '').trim() }; });
    bar.replaceChildren(); first.clear();
    for (const [key, label, count] of [['note', T2.cNote, d.o.filter(o => o[4] || o[5]).length + (d.f[0] || d.f[1] ? 1 : 0)], ['sug', T2.cSug, d.g.length], ['mine', T2.cMine, mine.length], ['wrap', T2.cWrap, null]]) {
      if (key === 'sug' && !count) continue;
      const b = btn('ctoggle ' + key, null, () => keepPlace(() => { show[key] = !show[key]; try { localStorage.setItem('arch-code-show', JSON.stringify(show)); } catch (err) {} draw(); })); b.setAttribute('aria-pressed', show[key]); b.append((show[key] ? '✓ ' : '') + L(label)); if (count != null) b.append(el('i', '', String(count))); bar.append(b); }
    const git = el('a', 'cgit', L(T2.cGit)); git.href = D.own.urls.source + '/blob/main/' + path; git.target = '_blank'; git.rel = 'noopener'; bar.append(git);
    bar.append(el('span', 'ccopy', L(T2.cPublic) + ' ' + L(T2.cCopy).replace('{v}', L(VER))));
    code.classList.toggle('wrap', !!show.wrap);
    const issue = title => { const a = el('a', 'cdiscuss'); a.href = D.own.urls.issues + '/new?title=' + encodeURIComponent(title); a.target = '_blank'; a.rel = 'noopener'; return a; };
    const short = path.replace('src/eeglayoutlab/', '');
    const editor = (anchor, existing) => { const box = el('div', 'callout mine edit'), ta = el('textarea'), warn = el('p', 'cwarn'); ta.placeholder = L(T2.cPlace); ta.id = 'note-edit';
      const key = existing ? existing.id : 'new'; ta.value = drafts[path] && drafts[path].key === key ? drafts[path].text : existing ? existing.text : '';
      ta.addEventListener('input', () => { drafts[path] = { key, anchor, text: ta.value }; });
      const close = () => { delete drafts[path]; draw(); };
      const save = () => { const all = myNotes(), list = all[path] = Array.isArray(all[path]) ? all[path] : []; const text = ta.value.trim();
        if (!text) { if (existing) warn.textContent = L(T2.cEmpty); else close(); return; }
        if (existing) { const k = list.findIndex(x => x.id === existing.id); if (k >= 0) list[k] = Object.assign({}, list[k], { text }); }
        else list.push({ id: noteId(), sym: anchor.sym, off: anchor.off, line: anchor.line, code: src[anchor.line - 1] || '', text, t: new Date().toISOString().slice(0, 10) });
        if (!saveNotes(all)) { warn.textContent = L(T2.nFull); return; } close(); };
      ta.addEventListener('keydown', ev => { if (ev.key === 'Escape') { ev.preventDefault(); close(); } else if (ev.key === 'Enter' && (ev.metaKey || ev.ctrlKey)) { ev.preventDefault(); save(); } });
      const row = el('div', 'crow'); row.append(btn('morebtn', L(T2.cSave), save), btn('morebtn', L(T2.cCancel), close));
      box.append(el('div', 'chead', L(T2.cMine) + ' · ' + tpl(T2.cLine, anchor.line)), ta, row, warn, el('p', 'chint', L(T2.cHere))); return box; };
    const startNote = line => { const o = symAt(line); drafts[path] = { key: 'new', anchor: { sym: o ? o[0] : '', off: o ? line - o[2] : 0, line }, text: drafts[path] && drafts[path].key === 'new' ? drafts[path].text : '' }; draw(); document.getElementById('note-edit')?.focus(); };
    const before = new Map(); const at = (line, node) => { if (!before.has(line)) before.set(line, []); before.get(line).push(node); };
    const sugBox = (g, name) => { const c = el('div', 'callout sug'); const h = el('div', 'chead'); h.append(el('span', 'ctag', L(T2.cSug) + ' · ' + L(T2.cKind[g[1]] || [g[1], g[1]])), el('b', 'ctitle', lang === 'zh' ? g[2] : g[3])); if (g[7]) h.append(el('span', 'cstale', L(T2.cDoubt)));
      if (g[6]) { const k = btn('ckeys', L(T2.cKeys), () => { flash = '键'; jumpHash('glossary'); }); k.title = L(T2.cKeysT); h.append(k); }
      const take = issue(short + ' :: ' + (name || '') + ': ' + g[3]); take.textContent = L(T2.cTake); h.append(take); c.append(h, el('p', '', lang === 'zh' ? g[4] : g[5])); return c; };
    if (show.note && (d.f[0] || d.f[1])) { const c = el('div', 'callout note'); c.append(el('div', 'chead', L(T2.cNote) + ' · ' + L(T2.cWhole)), el('p', '', lang === 'zh' ? d.f[0] || d.f[1] : d.f[1] || d.f[0])); at(1, c); }
    if (show.sug) d.g.filter(g => !g[0] || !d.o.some(o => o[0] === g[0])).forEach(g => at(1, sugBox(g, g[0])));
    d.o.forEach(o => {
      const textNote = lang === 'zh' ? o[4] || o[5] : o[5] || o[4];
      if (show.note && textNote) { const c = el('div', 'callout note'); const h = el('div', 'chead'); h.append(el('b', '', o[0])); if (o[6]) h.append(el('span', 'cstale', L(T2.cStale)));
        const talk = issue(short + ' :: ' + o[0]); talk.textContent = L(T2.cDiscuss); h.append(talk, btn('clink', L(T2.cAdd), () => startNote(o[2])));
        c.append(h, el('p', '', textNote)); if (o[7].length) { const u = el('div', 'cused'); u.append(L(T2.cUsed)); o[7].forEach(k => u.append(fileChip(k))); c.append(u); } at(o[2], c); }
      if (show.sug) d.g.filter(g => g[0] === o[0]).forEach(g => at(o[2], sugBox(g, o[0])));
    });
    if (show.mine || drafts[path]) mine.forEach(({ n, line, moved }) => { if (drafts[path] && drafts[path].key === n.id) { at(line, editor({ sym: n.sym, off: n.off, line }, n)); return; } if (!show.mine) return;
      const c = el('div', 'callout mine'), h = el('div', 'chead'); h.append(L(T2.cMine) + (n.t ? ' · ' + n.t : '')); if (moved) h.append(el('span', 'cstale', L(T2.cMoved)));
      h.append(btn('clink', L(T2.cEdit), () => { drafts[path] = { key: n.id, anchor: { sym: n.sym, off: n.off, line }, text: n.text }; draw(); document.getElementById('note-edit')?.focus(); }),
        btn('clink', L(T2.cDelete), () => { const all = myNotes(); all[path] = (all[path] || []).filter(x => x.id !== n.id); if (!all[path].length) delete all[path]; if (!saveNotes(all)) return; undo = { n, line }; draw(); }));
      const p = el('p', 'ctext'); p.textContent = n.text; c.append(h, p); at(line, c); });
    if (drafts[path] && drafts[path].key === 'new') at(clamp(drafts[path].anchor.line), editor(drafts[path].anchor, null));
    if (undo) { const u = undo, c = el('div', 'callout mine'), h = el('div', 'chead'); h.append(L(T2.cGone) + ' · ', btn('clink', L(T2.cUndo), () => { const all = myNotes(); (all[path] = Array.isArray(all[path]) ? all[path] : []).push(u.n); saveNotes(all); undo = null; draw(); })); c.append(h); at(u.line, c); undo = null; }
    code.replaceChildren();
    codeLines(d.s, d.r).forEach((tokens, k) => { const n = k + 1; if (n > total) return;
      (before.get(n) || []).forEach((node, q) => { if (!q) first.set(n, node); code.append(node); });
      const row = el('div', 'cl'); row.id = 'L' + n; const no = btn('no', String(n), () => startNote(n)); no.title = tpl(T2.cAddAt, n); no.setAttribute('aria-label', tpl(T2.cAddAt, n)); no.tabIndex = -1; const tx = el('span', 'tx');
      tokens.forEach(([cls, text, ref]) => { if (ref) { const [fi, line] = d.r[ref], reads = !!CODE[fi]; const a = btn('tk r' + (reads ? '' : ' far'), text, () => { nextTab = reads ? 'code' : null; nextSym = reads ? '#' + line : null; go({ t: 'f', i: fi }); }); a.title = F[fi][0] + (reads ? '' : '\n' + L(T2.cNoCode)); tx.append(a); } else if (cls) tx.append(el('span', 'tk ' + cls, text)); else tx.append(text); });
      row.append(no, tx); code.append(row); });
    outline.replaceChildren(el('div', 'ct', L(T2.cOutline))); outline.hidden = !d.o.length; body.classList.toggle('bare', !d.o.length);
    d.o.forEach(o => { const b = btn('oitem' + (o[1] === 'method' ? ' meth' : ''), null, () => jump(o[2])); b.dataset.line = o[2]; b.append(el('span', 'on', o[1] === 'method' ? o[0].split('.').pop() : o[0]));
      const ns = d.g.filter(g => g[0] === o[0]).length, nm = mine.filter(x => x.n.sym === o[0]).length; if (ns) b.append(el('i', 'osug', String(ns))); if (nm) b.append(el('i', 'omine', String(nm))); b.title = (lang === 'zh' ? o[4] || o[5] : o[5] || o[4]) || o[0]; outline.append(b); });
  };
  body.append(outline, code); pane.replaceChildren(bar, body); draw();
  const tab = document.querySelector('.etabs button[data-k="code"] i'); if (tab) tab.title = tpl(T2.cTabN, d.o.length);
  requestAnimationFrame(() => {
    if (nextSym) { const target = nextSym[0] === '#' ? +nextSym.slice(1) : (d.o.find(o => o[0] === nextSym) || d.o.find(o => o[0].endsWith('.' + nextSym)) || [0, 0, 1])[2]; nextSym = null; jump(clamp(target)); }
    else if (y != null) scrollTo(0, y);
    pendingY = null; SCROLL[here()] = scrollY; });
}
const jumpHash = hash => { if (here() === hash) route(true); else { SCROLL[here()] = scrollY; fresh = true; location.hash = hash; } };
function renderMyNotes(message) {
  const box = document.getElementById('mynotes'), all = myNotes(), paths = Object.keys(all).filter(p => Array.isArray(all[p]) && all[p].length).sort(); box.replaceChildren();
  const markdown = () => paths.map(p => '## ' + p + '\n\n' + all[p].map(n => '- ' + (n.sym ? '`' + n.sym + '` ' : '') + tpl(T2.cLine, n.line) + (n.t ? ' (' + n.t + ')' : '') + ': ' + String(n.text).replace(/\n/g, '\n  ')).join('\n')).join('\n\n') + '\n';
  const tools = el('div', 'crow');
  const copy = btn('morebtn', L(T2.nCopy), () => navigator.clipboard.writeText(markdown()).then(() => { copy.textContent = L(T2.nCopied); setTimeout(() => { copy.textContent = L(T2.nCopy); }, 2000); }, () => {}));
  const save = el('a', 'morebtn', L(T2.nExport)); save.href = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify({ format: 'eeglayoutlab-architecture-notes/1', notes: all }, null, 1)); save.download = 'architecture-notes.json';
  const file = el('input'); file.type = 'file'; file.accept = 'application/json,.json'; file.id = 'notes-file'; file.hidden = true;
  file.addEventListener('change', () => { const f = file.files[0]; if (!f) return; f.text().then(t => { let d = null; try { d = JSON.parse(t); } catch (err) {}
    if (!d || d.format !== 'eeglayoutlab-architecture-notes/1' || !d.notes || typeof d.notes !== 'object' || Array.isArray(d.notes)) { renderMyNotes(L(T2.nBad)); return; }
    const cur = myNotes(); let added = 0, had = 0;
    for (const p in d.notes) { if (!Array.isArray(d.notes[p])) continue; const list = cur[p] = Array.isArray(cur[p]) ? cur[p] : [], have = new Set(list.map(n => n.id));
      d.notes[p].forEach(n => { if (!n || typeof n.text !== 'string' || !n.text.trim()) return; const id = typeof n.id === 'string' && n.id ? n.id : noteId(); if (have.has(id)) { had++; return; } have.add(id);
        list.push({ id, sym: typeof n.sym === 'string' ? n.sym : '', off: Math.max(0, Math.round(+n.off) || 0), line: Math.max(1, Math.round(+n.line) || 1), code: typeof n.code === 'string' ? n.code : '', text: n.text, t: typeof n.t === 'string' ? n.t : '' }); added++; });
      if (!list.length) delete cur[p]; }
    renderMyNotes(saveNotes(cur) ? L(T2.nIn).replace('{n}', added).replace('{m}', had) : L(T2.nFull)); }); });
  tools.append(copy, save, btn('morebtn', L(T2.nImport), () => file.click()), file); box.append(el('p', 'sub', L(T2.cHere)), tools);
  if (message) box.append(el('p', 'cwarn', message));
  if (!paths.length) { box.append(el('p', 'none', L(T2.nNone))); return; }
  paths.forEach(p => { const i = F.findIndex(f => f[0] === p), card = el('div', 'oblock'), h = el('div', 'oh'); h.append(i >= 0 ? fileChip(i) : el('span', 'fchip plain', p)); card.append(h);
    all[p].forEach(n => { const row = el('div', 'nrow'), go2 = btn('clink', (n.sym ? n.sym + ' · ' : '') + tpl(T2.cLine, n.line), () => { if (i >= 0 && CODE[i]) { nextTab = 'code'; nextSym = '#' + n.line; go({ t: 'f', i }); } }); const t = el('p', 'ctext'); t.textContent = n.text; row.append(go2, t); card.append(row); }); box.append(card); });
}
function aboutBox(M) {
  const d = el('section', 'pane aboutp');
  const ul = el('ul', 'parts');
  for (const [name, zh, en] of M.parts) { const li = el('li'); li.append(el('b', '', partName(name)), lang === 'zh' ? zh : en); ul.append(li); }
  if (M.parts.length) d.append(ul);
  if (M.facts.length) { d.append(el('h4', 'fh4', L(T2.facts))); const f = el('ul', 'facts'); M.facts.forEach(t => f.append(el('li', '', Array.isArray(t) ? L(t) : t))); d.append(f); }
  return d;
}
function setupSearch() {
  const input = document.getElementById('q'), list = document.getElementById('qlist'); let hits = [], total = 0, cur = 0;
  const norm = s => s.toLowerCase().replace(/[-_]/g, ' ');
  const all = [], scopeEnt = s => { for (const id in PREFIX) if (PREFIX[id] === s) return { t: 'm', id }; if (DIRS.includes(s)) return { t: 'd', path: s }; const i = F.findIndex(f => f[0] === s); return i >= 0 && FM[i] ? { t: 'f', i } : null; };
  for (const id of MODORDER) { const m = D.mods[id]; all.push({ tag: T2.tagMod, act: () => go({ t: 'm', id }), name: id, path: m.path, d: () => lang === 'zh' ? m.rz : m.re, hay: norm(id + ' ' + m.path + ' ' + m.rz + ' ' + m.re), sym: '', w: 0 }); }
  DIRS.forEach(d => { if (DIRCOUNT[d] !== 1) all.push({ tag: T2.tagDir, act: () => go({ t: 'd', path: d }), name: baseName(d) + '/', path: d, d: () => '', hay: norm(d), sym: '', w: 1 }); });
  F.forEach((f, i) => { if (FM[i]) all.push({ tag: T2.tagFile, act: () => go({ t: 'f', i }), name: chipName(f[0]), path: f[0], d: () => fdesc(i), hay: norm(f[0] + ' ' + f[2] + ' ' + f[3] + ' ' + f[5]), sym: norm(f[6] || ''), w: 2 }); });
  const seenReq = new Set(); D.H.forEach(h => { const k = h[2] + ' ' + h[3]; if (seenReq.has(k) || !FM[h[1]]) return; seenReq.add(k); all.push({ tag: T2.tagReq, act: () => { nextTab = 'http'; go({ t: 'f', i: h[1] }); }, name: k, path: F[h[1]][0], d: () => lang === 'zh' ? h[4] : h[5], hay: norm(k + ' ' + h[4] + ' ' + h[5] + ' local-compute design-evaluation electrode-editor source-reception'), sym: '', w: 3 }); });
  D.flows.forEach(f => { const e = scopeEnt(f.s); if (e) all.push({ tag: T2.tagFlow, act: () => { nextTab = 'flow'; go(e); }, name: () => lang === 'zh' ? f.z : f.e, path: f.s, d: () => '', hay: norm(f.z + ' ' + f.e + ' ' + f.s), sym: '', w: 3 }); });
  Object.keys(CODE).forEach(k => { const i = +k; (CODE[k][3] || '').split(' ').filter(Boolean).forEach(name => all.push({ tag: T2.tagSym, act: () => { nextTab = 'code'; nextSym = name; go({ t: 'f', i }); }, name, path: F[i][0], d: () => '', hay: norm(name), sym: '', w: 2 })); });
  FLOWS.forEach((f, i) => all.push({ tag: T2.tagFlow, act: () => { flow = i; step = -1; if (here() === 'top') route(); else go(null); }, name: () => L(f.name), path: '', d: () => L(T2.flowTab), hay: norm(f.name.join(' ')), sym: '', w: 0 }));
  GLOSSARY.forEach(g => all.push({ tag: T2.tagTerm, act: () => { flash = g[0][0]; if (here() === 'glossary') route(true); else jump('glossary'); }, name: () => L(g[0]), path: '', d: () => L(g[1]), hay: norm(g[0].join(' ') + ' ' + g[1].join(' ') + ' ' + (g[2] || []).join(' ')), sym: norm((g[2] || []).join(' ')), al: [...g[0], ...(g[2] || [])].map(norm), w: 1 }));
  const nm = h => typeof h.name === 'function' ? h.name() : h.name;
  const draw = () => { list.replaceChildren(); list.hidden = !input.value.trim();
    if (list.hidden) return;
    if (!hits.length) { list.append(el('div', 'qnone', L(T2.noHit))); return; }
    hits.forEach((h, n) => { const b = btn('qhit' + (n === cur ? ' cur' : ''), null, () => pick(n)); const top = el('b'); top.append(el('i', 'qtag', L(h.tag)), nm(h)); b.append(top, el('span', 'qp', h.path), el('span', 'qd', h.d())); list.append(b); });
    if (total > hits.length) list.append(el('div', 'qnone', tpl(T2.moreHits, total - hits.length))); };
  const mark = () => { [...list.querySelectorAll('.qhit')].forEach((b, n) => b.classList.toggle('cur', n === cur)); list.querySelector('.cur')?.scrollIntoView({ block: 'nearest' }); };
  const pick = n => { const h = hits[n]; if (!h) return; input.value = ''; hits = []; draw(); h.act(); };
  input.addEventListener('input', () => { const whole = norm(input.value.trim()), words = whole.split(/\s+/).filter(Boolean); cur = 0;
    const found = words.length ? all.filter(x => words.every(w => x.hay.includes(w) || x.sym.includes(w))).map(x => { const n = norm(nm(x)); return [x, (x.al && x.al.includes(whole) ? -1 : n.startsWith(words[0]) ? 0 : n.includes(words[0]) ? 1 : norm(x.path).includes(words[0]) ? 2 : x.hay.includes(words[0]) ? 3 : 4) * 10 + x.w]; }).sort((a, b) => a[1] - b[1]) : [];
    total = found.length; hits = found.slice(0, 12).map(x => x[0]); draw(); });
  input.addEventListener('keydown', e => { if (e.key === 'ArrowDown') { cur = Math.min(cur + 1, hits.length - 1); mark(); e.preventDefault(); } else if (e.key === 'ArrowUp') { cur = Math.max(cur - 1, 0); mark(); e.preventDefault(); } else if (e.key === 'Enter') { pick(cur); e.preventDefault(); } else if (e.key === 'Escape') { input.value = ''; hits = []; draw(); } });
  input.addEventListener('blur', () => setTimeout(() => { list.hidden = true; }, 180)); input.addEventListener('focus', draw);
}
function route(keep) {
  const e = parseHash();
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  const ht = { points: T2.hAbout, glossary: T2.hGloss, imports: T2.hDep, storage: T2.hStore, notes: T2.hNotes }[here()];
  document.title = (e ? entName(e) + ' · ' : ht ? L(ht) + ' · ' : '') + L(TEXT.title);
  document.getElementById('t-title').textContent = L(TEXT.title);
  document.getElementById('t-lede').textContent = L(TEXT.lede).replace('{v}', L(VER)); { const home = e && e.t === 'f' && CODE[e.i] ? 'code' : 'rel'; etab = fresh ? (nextTab || home) : (TAB[here()] || home); nextTab = null; }
  document.getElementById('foot').textContent = L(TEXT.foot).replace('{v}', L(VER)) + (lang === 'zh' ? ' 计算进程、命令、公开接口、接口路由、数据包和页面名称直接取自软件自己的数据文件：closures.json、public-surface.json、openapi.json、packages.json、manifest.json、workspace-navigation.ts 及 i18n 词表。' : ' Workers, commands, public names, routes, data packages and page names are read from the software’s own data files: closures.json, public-surface.json, openapi.json, packages.json, manifest.json, workspace-navigation.ts and the i18n catalogs.');
  const q = document.getElementById('q'); q.placeholder = L(T2.search); q.title = L(T2.searchLong); q.setAttribute('aria-label', L(T2.searchLong)); q.value = ''; document.getElementById('qlist').hidden = true;
  document.getElementById('glink').textContent = L(T2.hGloss);
  document.getElementById('lang-zh').setAttribute('aria-pressed', lang === 'zh');
  document.getElementById('lang-en').setAttribute('aria-pressed', lang === 'en');
  document.getElementById('home').hidden = !!e; document.getElementById('entity').hidden = !e;
  if (e) { document.getElementById('stepbar').hidden = true; document.body.classList.remove('hasbar'); }
  const y = keep === true ? scrollY : fresh ? 0 : (SCROLL[here()] || 0); fresh = false;
  const reads = !!(e && e.t === 'f' && CODE[e.i]);
  if (!reads) nextSym = null;
  pendingY = reads && etab === 'code' && !nextSym ? y : null;
  if (e) renderEntity(e); else renderHome();
  if (pendingY === null) scrollTo(0, y);
}
function snapshot() {
  const r = document.getElementById('entity'); if (r.hidden) return null;
  const idx = (sel, pred) => [...r.querySelectorAll(sel)].map((x, i) => pred(x) ? i : -1).filter(i => i >= 0);
  return { flowd: idx('details.flowd', d => d.open), grp: [...r.querySelectorAll('.grp')].filter(b => b._open).map(b => b.dataset.g), detail: !!r.querySelector('.detail:not(.clamp)'),
    more: idx('.pane', p => p.dataset.more === '1'), chip: idx('.trow .chip', c => c.classList.contains('on')), file: idx('.tfiles .fchip', c => c.classList.contains('on')) };
}
function restore(s) {
  if (!s) return; const r = document.getElementById('entity');
  r.querySelectorAll('details.flowd').forEach((d, i) => { d.open = s.flowd.includes(i); });
  r.querySelectorAll('.grp').forEach(b => { if (s.grp.includes(b.dataset.g) !== b._open) b.querySelector('.gt').click(); });
  if (s.detail) r.querySelector('.dmore')?.click();
  r.querySelectorAll('.pane').forEach((p, i) => { if (s.more.includes(i)) p.querySelectorAll('.morebtn').forEach(b => b.click()); });
  const chips = r.querySelectorAll('.trow .chip'); s.chip.forEach(i => chips[i]?.click());
  const files = r.querySelectorAll('.tfiles .fchip'); s.file.forEach(i => files[i]?.click());
}
function setLang(l) { const s = snapshot(), y = scrollY; lang = l; try { localStorage.setItem('arch-lang', l); } catch (err) {} route(true); restore(s); scrollTo(0, y); }
document.getElementById('t-title').addEventListener('click', () => go(null));
document.getElementById('glink').addEventListener('click', () => jump('glossary'));
document.getElementById('lang-zh').addEventListener('click', () => setLang('zh'));
document.getElementById('lang-en').addEventListener('click', () => setLang('en'));
try { history.scrollRestoration = 'manual'; } catch (err) {}
const setBar = () => { const h = document.querySelector('header.top'); document.documentElement.style.setProperty('--bar', (getComputedStyle(h).position === 'sticky' ? h.offsetHeight : 0) + 'px'); };
setBar(); addEventListener('resize', setBar);
setupSearch();
addEventListener('hashchange', () => route());
addEventListener('scroll', () => { if (pendingY === null) SCROLL[here()] = scrollY; }, { passive: true });
route();
