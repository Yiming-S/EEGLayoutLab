# 完整安装手册

只想看已有布局和对比结果，直接打开[在线展示站](https://eeglayout.org/)即可。要在自己电脑上计算新布局，用一条命令[安装应用](#3-安装应用)。

[完整使用手册（图文版）](user-manual.zh-CN.md) · [源码安装说明](source-installation.zh-CN.md)

## 快速开始

没有 Conda（不需要预装其他工具，也不需要管理员权限）：

```sh
curl -fsSL https://eeglayout.org/install.sh | sh
```

已有 Conda：

```sh
conda env create -f https://eeglayout.org/environment.yml
conda activate eeglayoutlab
eeglayoutlab quickstart
```

两种方式都支持 Apple 芯片的 Mac 和 Linux x86_64，说明见[第 3 节](#3-安装应用)。

## 在 Apple Silicon Mac 上从源码启动

适合开发，以及直接有限元求解、新的单偶极子仿真和个人 MRI 头模。先按[源码安装说明](source-installation.zh-CN.md)准备好基础工具，再执行：

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

脚本会下载公开的 `v0.2.0` 基础包、跑完自检并在浏览器里打开应用（支持区域布局搜索）。头皮节点表和 Ernie 头模包也已公开发布，可按名称安装（`.venv/bin/eeglayoutlab data install scalp-node-table`）；两个颅骨电导率节点表和 10 套 IXI 头模尚未公开发布，需要维护者提供的模型镜像（`--from`）。Linux x86_64 请看 [Linux 安装步骤](source-installation.zh-CN.md#linux-x86_64)，复跑图 2 和表 1 请看[论文示例](#复现论文中的四个示例)。

## 1. 选择适合你的使用与安装路线

| 路线 | 适用场景 | 前置要求 | 预计耗时与空间 |
| --- | --- | --- | --- |
| **1. 在线只读展示站**（`eeglayout.org`） | 快速查看 30 组总面积研究布局、三维头模、方案对比和离线交付包 | 支持 WebGL 的现代浏览器 | 即开即用 · `0 GB` |
| **2. 安装应用**（[第 3 节](#3-安装应用)） | 在自己的电脑或服务器上做研究：布局搜索、坐标评价、稳健性研究、一代信号仿真 | 用 `install.sh` 时无；或 Conda、mamba、micromamba | 约 1–5 分钟，另加下载模型数据 · 基础包 `0.41 GB` / 含节点表 `1.80 GB` / 11 头模镜像 `15.1 GB`（应用本身约 `0.6 GB`） |
| **3. 源码安装**（[说明](source-installation.zh-CN.md)） | 源码开发；macOS 还支持直接跑 SimNIBS 有限元求解、新的单偶极子仿真和构建个人头模 | `python3 >= 3.9`、Conda、Git；`Node.js >= 22.18.0`（[正式版本可免装](source-installation.zh-CN.md#准备条件)） | 约 5–15 分钟 · 基础包 `0.41 GB` / 含节点表 `1.80 GB` / 11 头模镜像 `15.1 GB`（另需约 3–5 GB 运行环境） |

![三种使用与安装路线并排对比图：01 在线只读展示站、02 用一条命令或 Conda 安装应用、03 源码安装与 SimNIBS 环境](images/install-routes.zh-CN.svg)

## 2. 操作系统与目录权限要求

| 操作系统 | 支持架构 | 最低系统版本 | 备注 |
| --- | --- | --- | --- |
| **macOS** | Apple Silicon（M1 / M2 / M3 / M4，`osx-arm64`） | macOS 14 Sonoma 及以上 | 使用原生 arm64 版 Miniforge 或 micromamba，不要在 Rosetta 转译终端下安装 |
| **macOS（Intel）** | 没有原生版本 | Docker Desktop | 在 Docker 容器里运行 Linux 版（[步骤](source-installation.zh-CN.md#intel-mac)） |
| **Linux** | 64 位 x86（`linux-64`） | `glibc >= 2.28`（Ubuntu 22.04 / 24.04、Debian 12、RHEL 8 / 9） | 无桌面服务器可加 `--no-browser` 配合 SSH 端口转发 |
| **Windows** | WSL2（`linux-64`），尚未实测 | Windows 11 + WSL2（Ubuntu 24.04） | 在 WSL2 中按 Linux 步骤操作 |

### 硬件配置：内存、磁盘与处理器

**内存。** 日常使用，**8 GB** 内存的电脑就够了：布局搜索、用 `scalp-node-table` 评价自己的坐标、电极编辑、一代信号仿真和浏览结果都算在内。

| 用途 | 内存 | 依据 |
| --- | --- | --- |
| **日常使用** | **`8 GB`** | 几次实测中，应用所有进程合计的内存峰值约 `1.5 GiB`。按下表，日常使用时同时运行的进程最多合计 `2.6 GiB`（本地服务、一次带数据先验的搜索和一次评价）。发布前的检查会在 GitHub 的云端测试机上跑四个示例中的三个，并通过本地服务完成一次搜索、一次坐标评价、一次电极编辑、八个稳健性算例和一次信号仿真；这些机器目前（2026-12）一台 `7 GB`（Apple 芯片，3 核），一台 `16 GB`（Linux x86_64，4 核）。没有在比这更小的电脑上运行过。 |
| 更小的 Linux 电脑 | `4 GB` 估计也够用 | 按下面的数字估算，没有实测。这时几项计算基本上要排队，一项一项地算。用 WSL2 或 Docker 时，要看分给 Linux 环境的内存，而不是整机内存。 |
| 多个头模的共用布局 | 头模不多时 `8 GB`；11 个全选建议 `16 GB` | 搜索本身占 `0.8 GiB`，每个头模再加约 `0.33 GiB`：实测 2 个头模 `1.4 GiB`，11 个头模全选 `4.3 GiB`。加上本地服务和同时进行的一项评价，11 个头模时合计约 `5.3 GiB`，浏览器和操作系统另计。电脑内存的建议是按这些数字估算的，没有在小内存电脑上运行过。 |
| 直接有限元求解（Mac 上[源码安装](source-installation.zh-CN.md)且未装 `scalp-node-table` 时评价坐标） | 建议 `16 GB` | 实测峰值 `3.9–4.3 GiB`。单独运行时 `8 GB` 的 Mac 估计也够，未实测。 |
| 由 MRI 构建个人头模（Mac 上源码安装） | `64 GB` 及以上内存的 Mac | 可用内存达到 `48 GiB` 才能开始构建，`48 GB` 的 Mac 达不到；`charm` 的峰值为 `34–38 GB`。 |

**实测数字。** 计算在服务之外的独立进程里运行，进程退出后内存即归还系统（搜索进程可能多留最多两分钟，见下文）。本节的数字都是峰值，2026-12-24 用 1.1.0 版在一台 `96 GB` 内存的 Apple 芯片 Mac（macOS 27.2）上测得（`charm` 的数字是 2026-11 的记录），口径是“活动监视器”里该进程的“内存”一栏，只有一处例外：在这台 Mac 上，进程把一大块内存释放后又重新占用时，这一栏显示的数字比实际占用的少。共用布局的搜索每读入一个头模就会这样做一次，这一栏因此少显示约 `0.7 GiB`；本节给出的共用布局数字是实际占用的内存，所以比“活动监视器”里看到的高。Linux 这次没有重测（2026-11 的记录：搜索 `0.7 GiB`、坐标评价 `0.4 GiB`）。

| 进程 | 峰值内存 |
| --- | --- |
| 本地服务（`eeglayoutlab serve`） | `0.1–0.2 GiB`；连续做很多次信号仿真时最高 `0.7 GiB` |
| 布局搜索（8–64 颗电极，1–6 个区域） | `0.7 GiB`；连续搜索 60 次后 `0.9 GiB` |
| 带数据先验的布局搜索 | `1.1 GiB`；连续搜索 100 次后 `1.6 GiB` |
| 在其他头模上搜索 | `0.9–1.1 GiB` |
| 多个头模的共用布局 | `0.8 GiB`，每个头模再加约 `0.33 GiB` |
| 坐标评价（已装 `scalp-node-table`，含或不含稳健性评估）、电极编辑、一代信号仿真 | 不超过 `0.3 GiB` |
| `eeglayoutlab data install` | `0.1 GiB` |

- 电极数、区域数、优化目标和通道配额怎么选，搜索占用的内存都差不多。
- 在默认头模上搜索结束后，搜索进程最多保留两分钟（约 `0.7 GiB`；用过数据先验时 `1.1 GiB` 以上），下一次搜索就不必重新加载模型。可用内存不足 `2 GiB` 时，最多再保留 20 秒；评价、电极编辑或信号仿真开始时，如果可用内存不到 `3 GiB` 左右，搜索进程会立即退出。
- 最多同时运行两项计算：一项搜索，加一项评价、电极编辑或信号仿真。只有内存够两项同时用，第二项才会和第一项一起跑：一次搜索加一次用节点表的评价，大约需要 `3 GiB` 可用内存，共用布局、直接有限元求解或使用插件的评价需要更多（使用插件的评价约 `7–8 GiB`）。不够时，第二项先排队，等内存够了或第一项算完再开始。单独一项计算不受此限，总是直接开始。这里的“可用内存”按“活动监视器”的口径：总内存减去 App 内存、联动内存和被压缩内存（Linux 上是 `free` 的 `available` 一列）。
- 浏览器和操作系统另计。在这台 Mac 的 Chrome 里，应用的一个标签页多占 `0.1–0.4 GiB`；绘制或转动三维头模的瞬间还会再多占约 `1 GiB`（最高 `1.3 GiB`）。
- `eeglayoutlab eeg-summary` 约需 `0.1 GiB`，64 通道的录音每小时再加约 `0.22 GiB`（128 通道为 4 倍），最多约 `4 GiB`；以上用合成的录音实测。采样数据存在文件内部的 EEGLAB `.set` 会整个读入内存，64 通道、500 Hz 时每小时约 `1.3 GiB`：请另存为 `.set` 加 `.fdt`，或导出为 EDF、BDF、BrainVision。

**磁盘。** 首次安装时，应用的安装位置要有 `2 GB` 剩余空间（`install.sh` 会检查），默认模型数据另需 `1.80 GB`，11 个头模全装为 `15.1 GB`（见第 1 节的表格）。计算记录和计算缓存随使用增长（存放位置见下文“计算结果存放位置”）。

**处理器。** 计算不使用显卡；三维视图需要支持 WebGL 的浏览器。搜索用 2 个线程，坐标评价用 1 个，一代信号仿真用 2 个，所以超过两个核心后，单项计算不会更快。处理器慢只是算得久：搜索达到时间上限（默认 135 秒，可调到 900 秒）时结果不保存，把上限调大后重算即可。

**计算结果存放位置：** 计算记录和计算缓存写入你的数据目录（macOS：`~/Library/Application Support/EEGLayoutLab`；Linux：`~/.local/share/eeglayoutlab`；或 `$EEGLAYOUTLAB_DATA_DIR`），从不写入 Conda 环境，因此环境可以是只读的（装在 `/opt` 等系统目录也能用）。数据目录不可写时 `eeglayoutlab serve` 以退出码 `2` 中止。环境里不放模型数据：数据包在安装位置直接读取；`eeglayoutlab data compose` 只把数据包文件放进源码仓，在 Conda 安装版中会拒绝执行（退出码 `2`）。

## 3. 安装应用

网站提供 Conda 通道 `https://eeglayout.org/conda`，其中有 1.0.0 起每个版本的安装包。下面两种方式从这里安装相同的包，其余的包都来自 conda-forge，包括安装[插件](user-manual.zh-CN.md#插件eeglayoutlab-plugins)时要用的 pip。

### 没有 Conda：`install.sh`

```sh
curl -fsSL https://eeglayout.org/install.sh | sh
```

[`install.sh`](../scripts/install.sh) 会下载 micromamba，按脚本里写明的 SHA-256 核对，再把应用装进单独的目录 `~/.local/opt/eeglayoutlab`（macOS 约下载 130 MB，Linux 约 175 MB）。`eeglayoutlab` 命令放在 `~/.local/bin`；如果这个目录不在 `PATH` 里，脚本会打印需要添加的那一行。

- **不影响其他环境。** 不需要管理员权限，也不读取或改动你已有的 Conda 和终端配置文件。
- **模型数据。** 在终端里运行时，脚本会询问下载哪些数据（全部默认数据、只要基础包，或暂不下载），然后启动应用。没有终端时只安装应用，并打印下一步命令。
- **服务器。** 没有桌面时不打开浏览器，脚本会打印在你自己电脑上运行的 SSH 端口转发命令。

选项写在 `sh -s --` 后面：

```sh
# 安装指定版本，例如为了复现一项研究
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --version 1.0.0

# 不询问，直接下载基础包（全部默认数据用 full）
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --data base

# 查看全部选项
curl -fsSL https://eeglayout.org/install.sh | sh -s -- --help
```

### 已有 Conda、mamba 或 micromamba

```sh
conda env create -f https://eeglayout.org/environment.yml
conda activate eeglayoutlab
eeglayoutlab quickstart
```

`environment.yml` 安装最新版本。每个版本另有自己的文件，例如 `https://eeglayout.org/environment-1.0.0.yml`，可以随研究保存或附在论文里。不用文件时可以这样写：

```sh
conda create -n eeglayoutlab --override-channels -c https://eeglayout.org/conda -c conda-forge eeglayoutlab pip
```

这里写上 `pip`，是因为只点名安装应用时，并不是每个工具都会自动带上它（micromamba 就不会）。

### 升级与卸载

| | `install.sh` | Conda |
| --- | --- | --- |
| **升级** | 重新运行安装命令 | 先 `conda env remove -n eeglayoutlab`，再重新创建 |
| **卸载** | `curl -fsSL https://eeglayout.org/install.sh \| sh -s -- --uninstall` | `conda env remove -n eeglayoutlab` |

模型数据、计算记录和工作区都会保留（见[第 6 节](#6-三层存储结构版本升级与安全卸载)）。两种安装方式共用这些数据，所以模型数据只需下载一次。插件装在应用自己的环境里，升级会换成新环境，卸载会删除环境，所以之后需要重新安装并启用插件。

想自己构建安装包，见[打包说明](../packaging/conda-forge/eeglayoutlab/README.md)。

### 首次运行与日常启动全流程

1. **首次运行 `eeglayoutlab quickstart`**：
   - 检查数据目录是否可写，以及本地已有哪些数据包。
   - 按需安装约 `1.80 GB` 的默认模型数据：从 GitHub 发布页 [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0) 下载并逐一核对 SHA-256（加 `--from /path/to/model-mirror` 则改从离线镜像安装），并复用数据仓库里已校验的包（程序直接从仓库读取，不向环境里复制）。
   - 创建工作区（默认 `~/eeglayoutlab-workspace`；其中保存会话令牌的状态目录 `.eeglayoutlab/` 权限为 `0700`），在 `127.0.0.1` 的空闲端口启动服务，并用一次性令牌打开浏览器。
2. **日常启动**：
   - 执行 `eeglayoutlab quickstart`（Conda 安装的先执行 `conda activate eeglayoutlab`），已装数据会自动复用。
   - 使用期间保持终端开着，结束时按 **Control + C** 停止。

![首次打开浏览器工作区中文标注示意图：顶栏五大功能板块、任务队列连接角标、中英与主题切换以及三大核心工作流入口](images/workspace-first-launch.zh-CN.svg)

连上本地服务后，右上角的**任务 / 队列**会显示等待任务数（空闲时为 `0`）。具体操作见[使用手册](user-manual.zh-CN.md)。

### 常用启动参数速查

```sh
# 仅下载 0.41 GB base 包（支持区域半径搜索与一代信号仿真，跳过 1.40 GB 节点表）
eeglayoutlab quickstart --base-only

# 打开指定课题的工作区目录（替代默认的 ~/eeglayoutlab-workspace）
eeglayoutlab quickstart ~/projects/ear-eeg-study

# 打开浏览器前先跑一遍计算自检
eeglayoutlab quickstart --verify

# 改从离线镜像（目录或 URL）安装模型数据，而不是从 GitHub 发布页下载
eeglayoutlab quickstart --from /path/to/model-mirror

# 远程或无桌面服务器：只打印 127.0.0.1:<端口>/open?token=... 地址，不启动浏览器
eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser

# 只浏览已有结果，禁止发起新计算
eeglayoutlab serve ~/eeglayoutlab-workspace --cache-only
```

## 4. 真机计算自检（`doctor --smoke`）与模型数据包管理

用下面的命令检验 Python 运行环境、头皮投影和模型数据能否复现参考值：

```sh
# Conda 安装版：
eeglayoutlab doctor --smoke

# 源码安装版（在仓库根目录运行）：
.venv/bin/eeglayoutlab doctor --smoke
```

![终端安装与真机自检标准检查点示意图：数据包完整性核验、doctor --smoke 真机计算自检与 quickstart 启动输出](images/install-terminal-checkpoints.zh-CN.svg)

装好节点表（或使用含 SimNIBS 的 Mac 源码环境）后，`doctor --smoke` 会在临时目录里运行示例 1、2、4，并按 `1e-6` 容差核对 [`examples/expected.json`](../examples/expected.json)（参考 Mac 约 26 秒，首次直接 FEM 会更久）。只看环境状态可运行 `eeglayoutlab doctor`；跨头模示例见下方[复现步骤](#复现论文中的四个示例)。

### 网页端缺数据即时提示与免重启热刷新

某个功能缺少数据时，网页会直接给出安装命令（源码版为 `.venv/bin/eeglayoutlab`）：区域搜索需要 `base`，无 SimNIBS 评价外部坐标还需要 `scalp-node-table`。未公开发布的数据包（颅骨电导率节点表、IXI 头模）的命令末尾带 `--from "/path/to/model-mirror"`，请换成你的镜像路径。装好后回网页点击**重新检查数据**即可。已安装但损坏的数据包（文件缺失或大小不符）会单独标出，并给出先移除再重装的命令（`eeglayoutlab data remove NAME && eeglayoutlab data install NAME`）。

### 模型数据包清单与按需管理（`eeglayoutlab data`）

全部 15 个版本化数据包的 SHA-256 记录在 [`data/packages.json`](../data/packages.json) 中。`base`、`scalp-node-table` 和 `head-ernie_xh` 已发布在 GitHub 发布页 [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0)：`eeglayoutlab data install` 按名称下载并逐一核对 SHA-256。两个颅骨电导率节点表和 10 套 IXI 头模尚未公开发布，需用 `--from` 指向维护者提供的镜像（包含对应清单与归档文件的目录或 URL）。`--from` 也可从这样的离线镜像安装任何数据包。

| 数据包名称 | 下载体积 | 对应功能 | 安装命令 |
| --- | --- | --- | --- |
| `base` | `0.41 GB`（21 文件） | 区域半径搜索（`search`）、候选点电极编辑、一代信号仿真、历史与总面积结果浏览 | `eeglayoutlab data install base` |
| `scalp-node-table` | `1.40 GB` | 无 SimNIBS 评价外部坐标（`evaluate`）、任意头皮位置电极编辑、种子与网格位移稳健性研究 | `eeglayoutlab data install scalp-node-table` |
| `scalp-node-table-skull_x0.5` | `1.40 GB` | 颅骨电导率减半失配评价（`--conductivity skull_x0.5`）；未公开发布 | `eeglayoutlab data install scalp-node-table-skull_x0.5 --from /path/to/model-mirror` |
| `scalp-node-table-skull_x2` | `1.40 GB` | 颅骨电导率加倍失配评价（`--conductivity skull_x2`）；未公开发布 | `eeglayoutlab data install scalp-node-table-skull_x2 --from /path/to/model-mirror` |
| `head-ernie_xh` + 10 个 `head-ixi*` | 共 `13.34 GB`（单个约 1.1–1.3 GB） | 跨个体头模解剖迁移研究（`heads` 协议与示例 3）；IXI 头模未公开发布 | `eeglayoutlab data install head-ernie_xh`；全部 11 套：`eeglayoutlab data install --examples --from /path/to/model-mirror` |

常用管理命令：

```sh
eeglayoutlab data list                         # 查看数据目录与已安装的数据包
eeglayoutlab data verify                       # 核验已安装文件的 SHA-256
eeglayoutlab data install                      # 安装基础包与节点表（已公开发布）
eeglayoutlab data install --from /path/to/model-mirror # 同上，改从离线镜像安装
eeglayoutlab data remove head-ixi002           # 从用户数据包目录移除可选头模包
```

安装后的数据包留在用户数据仓库里，程序直接从那里读取，不复制或链接进 Conda 环境；源码安装请改用 `.venv/bin/eeglayoutlab`。

### 复现论文中的四个示例

从 [Zenodo](https://doi.org/10.5281/zenodo.25859526) 下载 `EEGLayoutLab-Zenodo-72eb035.zip`（版本 `72eb035-group.2`），解压到软件源码目录之外。压缩包根目录的 `REPRODUCE.md` 提供英文复跑说明。只核对表 2、表 S1 和表 S2 时，直接看下文“用群体数据核对研究结果”，无需安装软件或下载头模。

**图 2 和表 1 使用提交 `72eb035`。** 软件显示 1.1.0，但修正搜索算法的提交晚于 `v1.1.0` 标签。修正后，布局 B 的右耳有两个位置变化。切换提交后源码里的说明仍指向旧版，请继续按本页操作。使用运行 macOS 14 或更高版本的 Apple 芯片 Mac，按[源码安装说明](source-installation.zh-CN.md)准备好环境，包括 Node.js 22.18 或更高版本和 npm。从空目录开始运行。

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
git checkout --detach 72eb035717cc4881adf722dc62a53d9c8d599f84
git rev-parse HEAD
```

确认输出为 `72eb035717cc4881adf722dc62a53d9c8d599f84`，再在同一终端的源码目录中运行以下命令。每次复跑都用新的输出目录。

```sh
python3 scripts/setup_local.py --rebuild-webapp --smoke
.venv/bin/python scripts/data_bundle.py verify
```

安装程序会构建网页，运行示例 1、2、4。公开的 Ernie 基础包应有 21 个文件通过校验。用下面的命令保存示例结果，并按 `1e-6` 的绝对误差容限核对 30 个参考值。

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head --out-dir "$PWD/example-outputs"
```

**核对表 1。** 分别打开 `example-outputs/01-standard64` 和 `example-outputs/02-compact-search` 中的 `request.result.json`，读取 `result.nominal`。表 1 使用种子 42 固定坐标复评。紧凑布局的定位效用是 **0.3101**。搜索阶段的噪声种子不同，得到的是 0.3111。

| 布局 | 场重建 | 低灵敏度尾部 | 定位效用 | 误差中位数（mm） | 误差第 90 百分位数（mm） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 标准 64 导 | 1.0000 | 1.0000 | 1.0000 | 10.75 | 20.80 |
| 紧凑 64 导 | 0.7278 | 0.2085 | 0.3101 | 19.77 | 44.63 |

**复跑图 2。** 示例 4 用默认目标搜索布局 A。左右耳周各放 4 颗电极，搜索半径为 35 mm，最小点距为 4 mm。搜索 B 时只把目标改为复合目标。两次搜索均用默认的 135 秒限时。

```sh
printf '%s\n' '{"region_count":2,"radius_mm":35,"mode":"preset","mask_codes":["AL","AR"],"electrode_count":8,"objective_mode":"composite"}' > example-outputs/search-B.json
.venv/bin/eeglayoutlab search example-outputs/search-B.json --out-dir figure2-search
.venv/bin/eeglayoutlab design figure2-search/search-B.result.json --out figure2-search/B.json
.venv/bin/eeglayoutlab export figure2-search/B.json --format bids --out-dir figure2-search/files
.venv/bin/eeglayoutlab evaluate --design figure2-search/B.json --action evaluate \
  --radius 6 --seed 42 --min-spacing 4 --out-dir figure2-search/evaluation
```

在 `example-outputs/04-eight-channel` 和 `figure2-search/evaluation` 的 `request.result.json` 中读取 `result.nominal`。复评时关闭扰动，6 mm 的偏移半径不改变电极位置。两次搜索的最小点距可从 `search.result.json` 和 `search-B.result.json` 中的 `result.geometry.minimum_chord_distance_mm` 读取。A、B 共用 5 个位置，最小点距分别为 17.44 和 27.97 mm，场重建得分分别为 0.6286 和 0.6394，低灵敏度尾部得分分别为 0.1911 和 0.1895。

**用随稿坐标复核。** 将 `EEGLayoutLab-Zenodo-72eb035.zip` 解压到源码目录外，把下面的路径换成解压后的 `examples` 目录。

```sh
review_dir="/absolute/path/to/EEGLayoutLab-Zenodo-72eb035/examples"
(cd "$review_dir" && shasum -a 256 -c SHA256SUMS.txt)
figure2_case="$review_dir/attachments/bilateral-ear-8-layouts"
.venv/bin/python "$review_dir/attachments/table1/check_table1.py" \
  --out-dir "$PWD/table1-replay"
.venv/bin/python "$figure2_case/replay_figure2.py" \
  --checkout "$PWD" --out-dir "$PWD/figure2-outputs"
cmp example-outputs/04-eight-channel/files/electrodes.tsv figure2-outputs/A/bids/electrodes.tsv
cmp figure2-search/files/electrodes.tsv figure2-outputs/B/bids/electrodes.tsv
```

第一个脚本核对表 1 的 10 个数值和布局 A 的坐标。第二个脚本复评两套固定坐标并核对导出结果。两条 `cmp` 命令都没有输出，表示搜索得到的电极名称、坐标和区域编号与随稿记录一致。搜索若达到限时，仍可单独复评随稿坐标。随稿 CSV 没有区域边界，导入时网页把面积显示为“未提供”。复跑脚本用保存的区域顶点和 Ernie 头皮表面算出两套布局的区域面积均为 41.78 cm²。保存、重开与导出步骤见[双耳周 8 导案例](user-manual.zh-CN.md#双耳周-8-导图文案例)。在同一终端中运行下列命令，即可根据随稿坐标和复评分数重画图 2。

```sh
.venv/bin/python "$figure2_case/draw_figure2.py" --out-svg "$PWD/figure2.svg"
cmp "$PWD/figure2.svg" "$review_dir/figures/bilateral-ear-8-comparison.en.svg"
```

**浏览器复评。** 两套布局的搜索间距均为 4 mm。论文在搜索完成后用 17 mm 的安装要求核对余量。该版本的间距输入上限为 12 mm。请在源码目录中运行以下命令，每次检查都使用独立的工作区和数据目录，以免读到上次的评分。

```sh
run_dir="$(mktemp -d "$PWD/figure2-manual.XXXXXXXX")" || exit 1
printf 'Manual replay directory: %s\n' "$run_dir"
EEGLAYOUTLAB_DATA_DIR="$run_dir/data" .venv/bin/eeglayoutlab serve "$run_dir/workspace"
```

在同一个项目中导入两份 CSV，按 4 mm 间距、种子 42、半径 6 mm 复评，关闭位置扰动。保存两套布局和比较结果，重开项目，检查分数并导出报告和坐标。重新导入坐标后核对两套布局各自的八个点。要重复查看同一项目，请把终端打印的目录赋给 `run_dir`，只重跑最后一条命令。自动化检查请按研究包 `examples/attachments/bilateral-ear-8-layouts/README.md` 单独启动。

**用群体数据核对研究结果。** 将 `EEGLayoutLab-Zenodo-72eb035.zip` 解压到新目录，在解压得到的 `EEGLayoutLab-Zenodo-72eb035` 目录内打开新终端。先在 macOS 上运行 `shasum -a 256 -c SHA256SUMS.txt`，在 Linux 上改用 `sha256sum -c SHA256SUMS.txt`。以下命令使用 Python 3.11。每次运行请换用新的输出目录。

```sh
cd tables
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -B verify_groups.py --out results-2
.venv/bin/python -B table-s2/replay_table.py --out results-s2
```

- 表 2 和表 S1 的六行结果都能从各布局的仿真分数、几何距离与群体平均误差复算。打开 `results-2/table-2.md` 和 `results-2/table-s1.md`，核对两种方法的第一名、前十名单的重合数和误差差值。研究中的几何距离按实际留出的目标电极计算，网页的标准比较使用 64 个参考点。脚本还核对补充材料 S4 的三项比较。
- 表 S2 的四行配对差值和 95% t 区间由样本量、各方法均值和配对差的标准差算出。结果在 `results-s2/table-s2.md`。四天记录完整的人群中，平衡准确率差值为 −1.68 个百分点，重建误差降低了 4.49 个百分点。核对每次分类预测需要试次数据和训练好的分类器。
- 表 2、S4、Cho2017 和 Stieger 的补充自助抽样检验都保留了每个区间端点两侧的相邻数值，可以核对插值计算。重新抽样需要逐人输入。表 S2 的配对 t 区间可直接计算。

继续在 `tables` 目录运行下列命令。第三条使用 Node.js 26.5.0。

```sh
.venv/bin/python -B ../studies/ranks/check_ranks.py
.venv/bin/python -B ../studies/cho2017/check.py
node ../studies/r04/replay_group.mjs
```

第一条重算四个秩相关系数，区间取自原研究。第二条从 43 套布局的平均误差核对 Cho2017 的四项比较。第三条用 R04 训练组和测试组的两张平均协方差矩阵重新选点并计算平均误差。S6 的额极分析只提供汇总，重新分解需要逐人的各目标误差。

**从原始记录复跑 BETA。** 表 2 的六组分析中，只有 BETA 随包提供从原始记录开始的脚本。按 `tables/table2/BETA.md` 从[清华大学 BETA 数据库](https://bci.med.tsinghua.edu.cn/download.html)获取 `S1.mat` 至 `S70.mat`。回到上面的 `tables` 目录，设置数据路径后运行。

```sh
BETA_MAT=/absolute/path/to/extracted/mat
.venv/bin/python -B table2/replay_table.py --beta-mat "$BETA_MAT" --out results-beta
```

脚本核对文件，重新筛查试次、拟合重建器，并在固定布局下重做 2,000 次自助抽样。查看 `results-beta/beta.json`，D1 和 D10 保留四位小数后分别为 +0.0057 和 −0.0389。此步骤不需要额外头模。补充材料 S5 记录了作者从原始脑电复跑六组分析的结果。其余五组若从头复跑，还需要对应的原始记录、研究流程和匹配的 Ernie 模型输入。

**示例 3（可选）。** 跨头模比较涉及 11 个头模。完整运行四个示例需要 13 个数据包，约 15.1 GB。其中 10 套 IXI 头模尚未公开。已有镜像的用户需确认清单与当前版本的 `data/packages.json` 匹配。补充材料 S9 记录的是 `0.3.0` 版本（`bdabbff`）的历史运行，复跑时应另建源码目录并使用对应版本的清单。

在已安装的源码目录里执行以下命令。Linux 用户请先按[节点表安装步骤](source-installation.zh-CN.md#linux-x86_64)装好节点表，并把下方的 `shasum -a 256 -c` 换成 `sha256sum -c`。

```sh
eeglayoutlab_packages=/absolute/path/to/model-mirror
(cd "$eeglayoutlab_packages" && shasum -a 256 -c SHA256SUMS.txt) &&
.venv/bin/eeglayoutlab data install --examples --from "$eeglayoutlab_packages" &&
.venv/bin/eeglayoutlab data verify &&
.venv/bin/eeglayoutlab examples run --out-dir "$PWD/four-examples"
```

四个示例共 39 个数值，与 `examples/expected.json` 的绝对误差应不超过 `1e-6`。`four-examples/03-cross-head/study.json` 应显示全部 11 个头模已完成。

## 5. Conda 安装版与源码开发版功能对照表

| 功能模块 | Conda 独立应用版（`osx-arm64` 与 `linux-64`） | 源码仓 + SimNIBS 版（`osx-arm64`） |
| --- | --- | --- |
| 区域半径搜索（`8, 12, 16, 24, 32, 48, 64` 导）、Pareto 排序与三维头模浏览 | 支持（仅需 `base`） | 支持 |
| 浏览器端认知/fMRI 皮层先验映射（`eeg-data-prior/1`）、个体头型几何拟合与照片标定（`eeg-personalized-montage/1`）、穿戴 S/M/L 硬件公差 CAD（`eeg-hardware-sizing-reference/1`） | 支持（浏览器本地计算） | 支持（浏览器本地计算） |
| 外部坐标导入（10-05、BIDS、MNI、实测地标、`.elc`、`.sfp`）与投影评价 | 支持（依赖 `scalp-node-table`） | 支持（节点表或直接 FEM） |
| 电极编辑器、电极脱落 / 接触阻抗不均 / 戴帽重放跨会次稳健性评估 | 支持 | 支持 |
| 颅骨电导率失配（`skull_x0.5` / `skull_x2`）与跨个体头模批量研究（`study`） | 安装对应数据包后支持 | 支持 |
| 真实脑电协方差摘要（`eeg-summary`）、经验先验拟合（`prior`）与通道子集（`channels`） | 支持 | 支持 |
| 一代多源区域信号仿真（`source-reception-v1/2`）及查看已有二代记录／交付包 | 支持 | 支持 |
| **新发起二代单偶极子皮层信号仿真（`source-reception-v2/2`）** | **不支持**（依赖 SimNIBS + MUMPS；已有记录可浏览） | 支持 |
| 无节点表直接求解新坐标 FEM（内存峰值 `3.9–4.3 GiB`，建议 `16 GB` 内存的 Mac） | **不支持** | 仅 Apple Silicon macOS 支持（[源码安装说明](source-installation.zh-CN.md)） |
| 用 `charm` 构建个人 MRI 头模（需 Rosetta 2 且 ≥ 48 GiB 可用内存） | **不支持** | 仅 Apple Silicon macOS 支持（[源码安装说明](source-installation.zh-CN.md)） |

## 6. 三层存储结构、版本升级与安全卸载

个人项目、下载的数据包和计算环境分开放置在三个目录里：

![三层本地存储架构示意图：第 1 层个人工作区、第 2 层用户数据目录与第 3 层 Conda 环境](images/storage-architecture.zh-CN.svg)

1. **第 1 层 — 个人工作区（默认 `~/eeglayoutlab-workspace`）**：保存研究项目（`projects/`）、稳健性研究（`studies/`）、电极名称（`annotations/`）和任务历史（`.eeglayoutlab/`）。**升级或删除 Conda 环境都不会影响这里。** 请放在本机内置盘（`APFS`、`ext4`、`xfs`），不支持忽略 `chmod 0700` 的 `FAT` / `exFAT` / `NTFS` / `SMB` 挂载盘。
2. **第 2 层 — 用户数据目录**（macOS：`~/Library/Application Support/EEGLayoutLab`；Linux：`~/.local/share/eeglayoutlab`；可用 `EEGLAYOUTLAB_DATA_DIR` 覆盖）：存放已校验的只读模型数据（`packages/`）、计算记录（`results/`）和可随时删除的计算缓存（`cache/`）。**重建 Conda 环境后自动复用**，不必重新下载或重新计算。同样的代码、数据和运行环境在任何环境里得到同样的键，所以一条记录在哪里算出都能复用。
3. **第 3 层 — Conda 环境（`$CONDA_PREFIX`）**：`site-packages` 里是 `eeglayoutlab` 程序包及其资源文件（各项配置、Ernie 脑区图谱、坐标映射与头皮表面、数据包索引和示例输入），`share/eeglayoutlab/web` 是预构建网页，`share/eeglayoutlab/docs` 是文档站点。这里没有科学根目录，程序也不向这里写入任何内容。源码安装时，这几部分分别是源码仓的 `src/`、`webapp/dist/client/` 和 `site/`。0.3 及更早版本存放在源码仓 `results/v2/*_jobs` 下的记录，以及旧版安装留在 `$CONDA_PREFIX/share/eeglayoutlab/root/results/v2` 下的记录（该目录存在时才读取），会以“0.3 及更早版本的记录 · 仅供查阅”列入结果库：可查看、比较、导出与引用，但不会被复用或编辑。

## 7. 常见安装与启动问题速查

| 现象或报错信息 | 原因 | 解决办法 |
| --- | --- | --- |
| 启动报 `eeglayoutlab: ... is not writable. The service keeps its data packages, records and caches in the data directory (...); set EEGLAYOUTLAB_DATA_DIR to a directory you can write.`（退出码 `2`） | 数据目录（或 `$EEGLAYOUTLAB_DATA_DIR`）在只读磁盘上，或属于其他用户 | 把 `EEGLAYOUTLAB_DATA_DIR` 设为你可写的目录，或修正该目录的所有者 |
| 浏览器提示 `401` 或「请重新运行 `eeglayoutlab serve`」 | 把 `127.0.0.1` 改成了 `localhost`、漏掉 `/open?token=...`，或复用了已停止服务的旧标签页 | 重新运行 `eeglayoutlab quickstart` 或 `eeglayoutlab serve ~/eeglayoutlab-workspace` 打开新会话 |
| 坐标导入页提示缺少 `scalp-node-table` | 首次用了 `--base-only` 且本机无 SimNIBS | 运行 `eeglayoutlab data install scalp-node-table`，然后点**重新检查数据** |
| 异常断电或强关后任务队列一直等待旧进程 | 残留了旧运行锁 | 确认后台无残留 Python 进程后，执行一次 `eeglayoutlab serve ~/eeglayoutlab-workspace --clear-interrupted` |
| 工作区选在移动硬盘或网络盘被拒绝 | 外置 `FAT` / `exFAT` / `NTFS` / `SMB` 盘不支持 `.eeglayoutlab/` 的 `0700` 权限 | 把工作区改到本机磁盘路径（如 `~/eeglayoutlab-workspace`） |
| 安装插件时报 `No module named pip` | 环境建于安装脚本和环境文件写上 pip 之前：`1.1.0` 发布前用 `install.sh` 安装的，或用 mamba、micromamba 按早先的 `environment.yml` 创建的 | 升级（升级会新建带 pip 的环境），或卸载后重新安装；用 mamba、micromamba 的，删除环境后重新创建 |
| 下载节点表时因网络中断 | 归档传输超时 | HTTPS 镜像支持 `Range` 时会自动续传；若进程已退出，重跑同一条命令即可，已完成的包会自动复用 |

下一步：阅读[完整使用手册（图文版）](user-manual.zh-CN.md)了解网页端和命令行操作。
