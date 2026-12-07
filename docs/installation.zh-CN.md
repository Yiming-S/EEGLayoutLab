# 完整安装手册

打开[在线展示站](https://eeglayout.org/)即可查看和下载已有布局。要在自己的电脑上计算新布局，请按[源码安装说明](source-installation.zh-CN.md)操作。

[完整使用手册（图文版）](user-manual.zh-CN.md) · [源码安装说明](source-installation.zh-CN.md)

## 在 Apple Silicon Mac 上启动

先按[源码安装说明](source-installation.zh-CN.md)准备工具，再执行以下三行：

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

最后一行会打开浏览器。公开的 `v0.2.0` 基础压缩包支持这条路线的区域布局搜索。模块化节点表和头模包尚未全部公开上传，需要维护者提供的模型镜像。Linux x86_64 请参阅 [Linux 安装步骤](source-installation.zh-CN.md#linux-x86_64)。如需运行软件论文中的完整示例，请看[复现论文中的四个示例](#复现论文中的四个示例)。

## 1. 选择适合你的使用与安装路线

根据你是想「零安装快速看效果」、「在本机开展常规脑电布局研究」，还是「修改源码或运行二代单偶极子有限元仿真」，可按需选择以下三条路线：

| 路线 | 适用人群与场景 | 前置软件要求 | 预计耗时与空间 |
| --- | --- | --- | --- |
| **1. 在线只读展示站**（`eeglayout.org`） | 导师、合作者或审稿人快速查看 30 组总面积研究布局、三维头模、方案对比与离线交付包 | 任意支持 WebGL 的现代浏览器 | 即开即用 · `0 GB` |
| **2. 源码安装**（[说明](source-installation.zh-CN.md)） | 本机计算和源码开发。macOS 还支持直接调用 SimNIBS 做有限元求解和构建头模。 | `python3 >= 3.9`、Conda、`Node.js >= 22.18.0`、Git | 约 5–15 分钟 · 基础包 `0.41 GB` / 含节点表 `1.80 GB` / 11 头模镜像 `15.1 GB`（另需约 3–5 GB 运行环境） |
| **3. 从本地通道安装 Conda 版** | 课题组和项目维护者测试打包版 | Conda 或 micromamba，以及含应用和 `cortech` 的本地通道 | 约 3–10 分钟 · 基础包 `0.41 GB` / 含节点表 `1.80 GB` / 11 头模镜像 `15.1 GB`（另需 Conda 环境） |

![三种使用与安装路线并排对比图：01 在线只读展示站、02 源码安装与 SimNIBS 环境、03 本地通道 Conda 独立应用版](images/install-routes.zh-CN.svg)

## 2. 操作系统与目录权限要求

| 操作系统 | 支持的硬件架构 | 最低系统版本 | 备注说明 |
| --- | --- | --- | --- |
| **macOS** | Apple Silicon（M1 / M2 / M3 / M4，`osx-arm64`） | macOS 14 Sonoma 及以上 | 请使用原生 arm64 版 Miniforge 或 micromamba，切勿在 Rosetta 转译终端下安装 |
| **Linux** | 64 位 x86（`linux-64`） | `glibc >= 2.28`（如 Ubuntu 22.04 / 24.04、Debian 12、RHEL 9） | 无图形界面的远程服务器可加 `--no-browser` 配合 SSH 端口转发使用 |
| **Windows** | WSL2（`linux-64`），尚未实测 | Windows 11 + WSL2（Ubuntu 24.04） | 在 WSL2 中按 Linux 安装步骤操作 |

**个人可写环境要求（`exit 2` 保护机制）：** 请务必在当前登录用户自己的主目录下创建 Conda 环境（例如 `~/miniforge3/envs/eeglayoutlab`）。由于软件会将共享科学计算缓存写入 `$CONDA_PREFIX/share/eeglayoutlab/root/results/v2`，若安装到 `/opt` 等只读系统目录或多人共享环境中，`eeglayoutlab serve` 与 `data compose` 会在启动前主动拦截退出（退出码 `2`），提示改用个人可写环境。

## 3. 从本地 Conda 通道安装

公开 conda-forge 通道尚未提供 `eeglayoutlab` 和 `cortech`。请向维护者取得这两个包的本地通道和模型数据镜像。有两个通道时，为每个通道分别加一个 `-c` 参数。

```sh
conda create -y -n eeglayoutlab --override-channels -c /path/to/local-channel -c conda-forge eeglayoutlab
conda activate eeglayoutlab
eeglayoutlab quickstart --from /path/to/model-mirror
```

### 首次运行与日常启动全流程

以下 Conda 启动步骤以已取得上述本地通道和模型镜像为前提。没有镜像时，可按前面的源码路线使用公开基础数据。

1. **首次运行 `eeglayoutlab quickstart --from /path/to/model-mirror`**：
   - 自动检查科学根目录可写状态与本地已安装数据包。
   - 按需安装约 `1.80 GB` 的默认模型数据。已下载且匹配的数据包可以复用，新安装的文件按清单校验。同一文件系统内使用硬链接，跨文件系统时复制。
   - 初始化个人工作区（通常为 `~/eeglayoutlab-workspace`，权限 `0700`），在本机的 `127.0.0.1` 启动服务。浏览器用本次运行的私有启动令牌打开工作区。
2. **之后每次日常打开**：
   - 运行 `conda activate eeglayoutlab` 和 `eeglayoutlab quickstart`。启动时会复用已安装的模型文件。
   - 使用期间请保持该终端窗口运行；结束工作时在终端按 **Control + C** 即可安全停止服务。

![首次打开浏览器工作区中文标注示意图：顶栏五大功能板块、任务队列连接角标、中英与主题切换以及三大核心工作流入口](images/workspace-first-launch.zh-CN.svg)

浏览器连上本地服务后，右上角的**任务 / 队列**会显示等待中的任务数。队列为空时显示 `0`。操作步骤见[使用手册](user-manual.zh-CN.md)。

### 常用启动参数速查

```sh
# 最小体积快速体验（仅下载 0.41 GB base 包：即可运行区域半径搜索与一代信号仿真）
eeglayoutlab quickstart --base-only --from /path/to/model-mirror

# 打开指定的课题工作区文件夹（替代默认的 ~/eeglayoutlab-workspace）
eeglayoutlab quickstart ~/projects/ear-eeg-study --from /path/to/model-mirror

# 启动浏览器前先跑一遍真实计算烟雾测试
eeglayoutlab quickstart --verify --from /path/to/model-mirror

# 远程服务器或无桌面环境：仅打印 127.0.0.1:<端口>/open?token=... 登录地址，不自动拉起浏览器
eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser

# 浏览已有结果，关闭新计算
eeglayoutlab serve ~/eeglayoutlab-workspace --cache-only
```

## 4. 真机计算自检（`doctor --smoke`）与模型数据包管理

要检查 Python 计算环境、头皮投影和模型数据能否复现参考值，请在终端运行：

```sh
# Conda 安装版：
eeglayoutlab doctor --smoke

# 源码安装版（在仓库根目录运行）：
.venv/bin/eeglayoutlab doctor --smoke
```

![终端安装与真机自检标准检查点示意图：数据包完整性核验、doctor --smoke 真机计算自检与 quickstart 启动输出](images/install-terminal-checkpoints.zh-CN.svg)

安装节点表后（或使用含 SimNIBS 的 Mac 源码计算环境），`doctor --smoke` 会在自动清理的临时目录中运行示例 1、2、4，检查导出、两次搜索、坐标评价和八电极稳健性评价，并按 `1e-6` 容差核对 [`examples/expected.json`](../examples/expected.json)。参考 Mac 在数据就绪时约需 26 秒，首次直接有限元评价会更久。只查看环境状态可运行 `eeglayoutlab doctor`。跨头模示例见下方的[复现步骤](#复现论文中的四个示例)。

### 网页端缺数据即时提示与免重启热刷新

缺少模型数据时，网页会显示所需数据包的安装命令。先装 `base`，即可运行区域搜索。没有 SimNIBS 时，要评价新导入的电极坐标，还需安装 `scalp-node-table`。如果命令里有 `--from "/path/to/model-mirror"`，请把路径换成维护者提供的镜像目录。源码安装请在仓库根目录用 `.venv/bin/eeglayoutlab` 运行命令。装好后回到网页，点击**重新检查数据**。

### 模型数据包清单与按需管理（`eeglayoutlab data`）

全部 15 个版本化模型数据包均在 [`data/packages.json`](../data/packages.json) 中记录了 SHA-256 校验值。索引尚未提供公开下载地址，请把下文的 `/path/to/model-mirror` 换成维护者提供的目录，里面应同时有对应的清单与归档文件。

| 数据包名称 | 下载体积 | 解锁的功能范围 | 安装命令 |
| --- | --- | --- | --- |
| `base` | `0.41 GB`（21 文件） | 区域半径搜索（`search`）、候选点电极编辑、一代信号仿真、历史与总面积结果浏览 | `eeglayoutlab data install base --from /path/to/model-mirror --compose` |
| `scalp-node-table` | `1.40 GB` | 免 SimNIBS 评估任意外部导入坐标（`evaluate`）、任意头皮位置电极微调、种子与网格位移稳健性研究 | `eeglayoutlab data install scalp-node-table --from /path/to/model-mirror --compose` |
| `scalp-node-table-skull_x0.5` | `1.40 GB` | 颅骨电导率减半失配条件下的坐标评价（`--conductivity skull_x0.5`） | `eeglayoutlab data install scalp-node-table-skull_x0.5 --from /path/to/model-mirror --compose` |
| `scalp-node-table-skull_x2` | `1.40 GB` | 颅骨电导率加倍失配条件下的坐标评价（`--conductivity skull_x2`） | `eeglayoutlab data install scalp-node-table-skull_x2 --from /path/to/model-mirror --compose` |
| `head-ernie_xh` + 10 个 `head-ixi*` | 共 `13.34 GB`（单个约 1.1–1.3 GB） | 跨被试个体头模解剖迁移研究（`heads` 协议及示例 3 的 11 头模批量验证） | `eeglayoutlab data install --examples --from /path/to/model-mirror --compose` |

常用数据包管理命令：

```sh
eeglayoutlab data list                         # 查看已安装与可安装的数据包及本地存储路径
eeglayoutlab data verify                       # 重新逐字节核验已安装数据包的 SHA-256 完整性
eeglayoutlab data install --from /path/to/model-mirror --compose # 安装并链接基础包与节点表
eeglayoutlab data remove head-ixi002           # 从用户数据包目录移除不再需要的可选头模包
```

上述命令均显式加上 `--compose`，适用于两种安装形式。在源码目录中，把 `eeglayoutlab` 换成 `.venv/bin/eeglayoutlab`；源码安装若不加 `--compose`，只会把文件放入用户数据仓库。

### 复现论文中的四个示例

SoftwareX 稿件使用 EEGLayoutLab `0.3.0`。在新克隆的仓库中运行 `git checkout --detach bdabbff9539c46e352b65ac1282cc6c8a0e502d4`，再按[源码安装说明](source-installation.zh-CN.md)配置环境。需要约 15.1 GB 的模型镜像，其中包括基础包、头皮节点表、`head-ernie_xh` 和十套 IXI 头模。镜像中的清单与 `.tar` 归档应放在同一目录。

先在镜像目录执行 `shasum -a 256 -c SHA256SUMS.txt` 核对下载文件。Linux 上使用 `sha256sum -c SHA256SUMS.txt`。Linux 配置环境时须先按[节点表安装步骤](source-installation.zh-CN.md#linux-x86_64)准备头皮节点表，再运行以下命令。

```sh
.venv/bin/eeglayoutlab data install --examples --from /path/to/model-mirror --compose
.venv/bin/eeglayoutlab data verify
.venv/bin/eeglayoutlab examples run --out-dir examples/outputs
```

复现通过时，四个示例的数值与 `examples/expected.json` 一致，误差不超过 `1e-6`。检查 `examples/outputs/03-cross-head/study.json`，确认十一套头模均已完成计算。仅检查 Mac 基础安装时，运行示例 1、2、4 即可。

## 5. Conda 安装版与源码开发版功能对照表

| 功能模块 | Conda 独立应用版（`osx-arm64` 与 `linux-64`） | 源码仓 + SimNIBS 版（`osx-arm64`） |
| --- | --- | --- |
| 区域半径搜索（支持 `8, 12, 16, 24, 32, 48, 64` 七档电极数）、Pareto 排序与三维头模浏览 | 支持（仅需 `base`） | 支持 |
| 浏览器端认知/fMRI 皮层先验映射（`eeg-data-prior/1`）、个体头型几何拟合与照片标定（`eeg-personalized-montage/1`）、穿戴 S/M/L 硬件公差 CAD（`eeg-hardware-sizing-reference/1`） | 支持（浏览器本地计算） | 支持（浏览器本地计算） |
| 外部坐标导入（10-05、BIDS、MNI、实测地标、`.elc`、`.sfp`）与投影评价 | 支持（依靠 `scalp-node-table` 免 FEM 计算） | 支持（节点表或直接调用 SimNIBS FEM） |
| 电极编辑器、电极脱落 / 接触阻抗不均 / 戴帽重放跨会次稳健性评估 | 支持 | 支持 |
| 颅骨电导率失配（`skull_x0.5` / `skull_x2`）与跨个体头模批量研究（`study`） | 安装对应情景表或头模包后支持 | 支持 |
| 真实脑电协方差摘要（`eeg-summary`）、经验先验拟合（`prior`）与通道子集（`channels`） | 支持 | 支持 |
| 一代多源区域信号仿真（`source-reception/1`）及打开已有二代记录／项目交付包 | 支持 | 支持 |
| **新发起二代单偶极子皮层信号仿真计算（`source-reception/2`）** | **不支持**（依赖 SimNIBS + MUMPS；已有记录仍可浏览） | 支持 |
| 无节点表直接求解新坐标 FEM，或使用 `charm` 构建个人 MRI 头模包（需 Rosetta 2 且 ≥ 48 GiB 可用内存） | **不支持** | 仅 Apple Silicon macOS 支持（见[源码安装说明](source-installation.zh-CN.md)） |

## 6. 三层存储结构、版本升级与安全卸载

软件把个人项目、下载的数据包和计算环境分别存放在三个目录。升级或卸载前，请先确认要保留哪些文件。

![三层本地存储架构示意图：第 1 层个人工作区、第 2 层用户数据包目录与第 3 层 Conda 环境科学根目录](images/storage-architecture.zh-CN.svg)

1. **第 1 层 — 个人工作区（默认 `~/eeglayoutlab-workspace`）**：独立保存研究项目快照（`projects/`）、稳健性研究批次（`studies/`）、导入电极名称标注（`annotations/`）及本地任务历史（`.eeglayoutlab/`）。**升级软件或删除 Conda 环境均不会影响工作区内容。** 请将工作区放在本机内置磁盘（`APFS`、`ext4`、`xfs`），不支持忽略 `chmod 0700` 权限的 `FAT` / `exFAT` / `SMB` 挂载盘。
2. **第 2 层 — 用户数据包仓库**（macOS 为 `~/Library/Application Support/EEGLayoutLab`，Linux 为 `~/.local/share/eeglayoutlab`，也可通过环境变量 `EEGLAYOUTLAB_DATA_DIR` 指定）：存放通过校验的只读模型数据。重建 Conda 环境后，运行 `eeglayoutlab quickstart` 会复用已下载且匹配的数据包。
3. **第 3 层 — 环境科学根目录（`$CONDA_PREFIX/share/eeglayoutlab/root`）**：存放受哈希保护的科学计算核、预构建前端静态页面、硬链接数据及共享计算结果缓存（`results/v2/*_jobs`）。**注意：执行 `conda env remove -n eeglayoutlab` 会连同该环境内的 `results/v2` 计算缓存一并删除！** 卸载或重建环境前，请将需要长期留存的方案加入**研究项目**并点击**下载项目交付包**永久归档。

## 7. 常见安装与启动问题速查

| 现象或报错信息 | 原因说明 | 解决办法 |
| --- | --- | --- |
| 启动报 `scientific root ... is not writable`（退出码 `2`） | 将包安装到了 `/opt` 等只读系统级或管理员所有的 Conda 目录 | 在个人账号主目录下的 Conda / Miniforge 中新建独立环境（`conda create -y -n eeglayoutlab ...`） |
| 浏览器提示 `401` 或底部提示「请重新运行 `eeglayoutlab serve`」 | 手动把地址栏 `127.0.0.1` 改成了 `localhost`、漏掉了 `/open?token=...` 登录令牌，或复用了上一次已停止服务的旧标签页 | 在终端运行 `eeglayoutlab quickstart`（或 `eeglayoutlab serve ~/eeglayoutlab-workspace`）自动打开带新会话令牌的页面 |
| 坐标导入页提示缺少 `scalp-node-table` | 首次使用了 `--base-only` 仅下载 `0.41 GB` 基础包且本机无 SimNIBS | 运行 `eeglayoutlab data install scalp-node-table --from /path/to/model-mirror --compose`，完成后点击**重新检查数据** |
| 系统断电或强制关机后任务队列一直显示等待旧进程 | 异常断电留下了未清理的运行锁记录 | 确认后台已无残留 Python 计算进程后，执行一次 `eeglayoutlab serve ~/eeglayoutlab-workspace --clear-interrupted` |
| 工作区选在移动硬盘或网络共享盘时被拒绝启动 | 外置 `exFAT` / `NTFS` / `SMB` 文件系统不支持 `0700` 私有目录权限隔离 | 将工作区目录改在本机磁盘路径（如默认的 `~/eeglayoutlab-workspace`） |
| 下载 `1.40 GB` 节点表时因网络波动中断 | 归档传输超时 | HTTPS 镜像支持 `Range` 时，程序可在本次安装中续传。若程序已退出，保留 `--from` 参数重新运行。已安装完成的数据包会复用。 |

下一步：请阅读[完整使用手册（图文版）](user-manual.zh-CN.md)，全面掌握网页端五大板块与命令行全部科研工作流。
