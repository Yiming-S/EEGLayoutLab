# 源码安装说明

本说明用于在本机运行和开发目前维护的网页版。界面在浏览器中打开，本地 Python 服务（`eeglayoutlab serve`）及其 Python／SimNIBS 计算进程运行在同一台电脑上。

[完整安装手册](installation.zh-CN.md) · [完整使用手册（图文版）](user-manual.zh-CN.md)

本指南先介绍 **Apple Silicon macOS** 的安装流程。**Linux x86_64** 依靠头皮节点表计算，见文末的 [Linux 安装步骤](#linux-x86_64)。**Windows** 暂不支持原生安装，请使用 WSL2（尚未测试）。旧版服务器服务冻结在标签 `node-host-freeze`。

## 准备条件

- Apple Silicon（M 系列芯片）Mac，macOS **14 或更新版本**。
- Node.js **22.18.0 或更新版本**，以及 npm，用于构建界面。
- 任意系统自带的 **Python 3.9 或更新版本**（`python3`），用于运行一键初始化脚本 `scripts/setup_local.py`。**无需单独安装 Python 3.11 或 `gh`**：脚本会自动准备固定版本的 **Python 3.11** 计算环境（见[运行环境清单](../configs/runtime/manifest.json)），并直接复用该解释器创建隔离的 `.venv` 服务环境。
- Apple Silicon 版本的 Miniforge 或其他原生 Conda。初始化脚本会检测常见安装路径，无需提前激活环境。
- Git 和 Apple 命令行工具。
- 安装依赖时需要联网。

请使用上述工具的原生 Apple Silicon 版本。用 `charm` [构建个人头模](user-manual.zh-CN.md#由-mri-构建个人头模robustness)时，还需安装 Rosetta 2 来运行 SimNIBS 自带的 x86_64 工具。

### 安装并检查 Miniforge 与 Node.js

1. 从 [Miniforge 官方发布页](https://github.com/conda-forge/miniforge/releases/latest)下载 **`Miniforge3-MacOSX-arm64.sh`**。在终端用实际保存路径运行，例如 `bash "$HOME/Downloads/Miniforge3-MacOSX-arm64.sh"`。接受许可并使用默认目录 `~/miniforge3`。若安装到其他位置，初始化时可指定 `--conda /实际路径/bin/conda`。
2. 从 [Node.js 官方下载页](https://nodejs.org/en/download)选择 macOS 和 **22.18.0 或更新的长期支持版本**，使用 macOS 安装程序安装 Node.js 与 npm。安装后重新打开终端。
3. 克隆项目之前先检查工具：

```sh
uname -m
python3 --version
python3 -c 'import platform; print(platform.machine())'
git --version
"$HOME/miniforge3/bin/conda" --version
node --version
npm --version
node -p 'process.arch'
```

架构检查应输出 `arm64`；Python 至少为 3.9，Node 至少为 22.18.0。上面的 Conda 路径对应默认 Miniforge 安装目录。无需激活其基础环境，也无需另装 Python 3.11。

## 一键快速配置（推荐，3 行命令）

克隆源码后，直接运行 `scripts/setup_local.py` 即可自动完成全部四步配置（匿名通过 HTTPS 下载并按 SHA-256 校验 `v0.2.0` 基础数据包，无需登录 GitHub 或安装 `gh`；自动识别 Conda／Miniforge／micromamba 配置 `.runtime/` 计算环境；自动创建 `.venv` 并安装 `eeglayoutlab`；自动构建 `webapp/` 前端静态页面；最后执行真实计算自检）：

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

重复运行 `python3 scripts/setup_local.py` 会跳过已完成的步骤。加 `--plan` 可以预览执行计划。公开的 `v0.2.0` 基础压缩包支持上述 Mac 路线。[Linux 安装](#linux-x86_64)和[复现论文中的四个示例](installation.zh-CN.md#复现论文中的四个示例)需要维护者提供的模型镜像。

## 分步手动安装（参考）

![本地源码安装四阶段流程与一键脚本示意图](images/install-flow.zh-CN.svg)

### 1. 克隆仓库

打开终端并克隆源码（可直接通过 GitHub 仓库页面地址或 `gh` 克隆）：

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
```

后续步骤继续在这个终端窗口中操作。仓库根目录是同时包含 `scripts/` 和 `webapp/` 的文件夹。修改源码前请先创建工作分支。数据安装工具会按当前源码中的清单核对数据包；下文列出的数据包对应当前清单。

### 2. 安装模型数据

从 [v0.2.0 版本页面](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)下载 `eeglayoutlab-data-v1.tar.gz`（压缩包约 282.5 MiB，展开 387.41 MiB）和 `eeglayoutlab-data-v1.tar.gz.sha256`，放到 `releases/` 目录。用浏览器或下方的 HTTPS 命令下载，均无需登录 GitHub。

在仓库根目录下载（若使用 `gh`）并校验数据包：

```sh
mkdir -p releases
eeglayoutlab_release=https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz" -o releases/eeglayoutlab-data-v1.tar.gz
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz.sha256" -o releases/eeglayoutlab-data-v1.tar.gz.sha256
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
```

校验成功后，**在仓库根目录运行，不是在 `webapp/` 中运行**：

```sh
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

数据包共含 21 个文件，总计 406,226,293 字节（387.41 MiB），包含数据来源说明、选定的固定输入和记录，不包含完整历史计算目录。如果通过浏览器下载，先将数据包和校验文件放入 `releases/`，再运行校验与安装命令。安装与验证成功后，再继续下一步。

### 3. 安装 Python 计算环境

在仓库根目录运行：

```sh
python3 scripts/bootstrap_runtime.py --execute
```

等待安装和环境检查成功完成，再继续下一步。网页服务会自动使用该环境，无需手动激活 Conda 环境。

### 4. 安装 `eeglayoutlab` 命令、构建界面并启动应用

在仓库根目录，使用第 3 步已验证的计算环境创建服务环境，构建一次界面，再为一个**工作区**启动本地服务。工作区是你自选的目录，保存任务列表、电极名称、稳健性研究和研究项目：

```sh
.runtime/simnibs-4.6.0/bin/python -m venv .venv
.venv/bin/python -m pip install -e '.[service]'
(cd webapp && npm ci && npm run build)
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

![终端安装各步骤成功输出检查点示意图：数据包校验、真机计算自检与本地工作区启动](images/install-terminal-checkpoints.zh-CN.svg)

服务就绪后，会在终端打印 `http://127.0.0.1:<端口>/open?token=…` 并在浏览器中打开。请用本次启动地址登录。默认每次启动都会选一个空闲端口。使用期间保持终端运行，结束时按 **Control + C** 停止服务。

若要一次性验证科学计算环境与模型数据均已就绪（在 M 系列 Mac 上约 25–45 秒，参考机实测 26 秒），可在另一终端窗口运行示例 1、2、4：

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head
```

浏览器连上本地服务后，右上角的**任务 / 队列**会显示等待中的任务数。队列为空时显示 `0`。

![首次打开浏览器工作区中文界面标注图：顶栏五大板块、任务队列连接状态、语言与主题切换以及三个起点入口](images/workspace-first-launch.zh-CN.svg)

## 安装完成后，每次怎么打开

在存放仓库的上一级文件夹中，运行：

```sh
cd EEGLayoutLab
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

命令会在浏览器中打开应用。更新源码后，运行 `cd webapp && npm run build` 重新构建界面。服务重启后，请从新打开的标签页进入。重复启动时，命令会打开正在运行的实例。其他启动选项可用 `.venv/bin/eeglayoutlab serve --help` 查看。开发界面时，在 `webapp/` 中运行 `npm run dev`。

旧版 Node 服务（`webapp/` 中的 `npm start`）仅作保留，服务器部署冻结在标签 `node-host-freeze`；当前界面不再打开它保存的研究项目。

操作流程见 [安装与使用](getting-started.zh-CN.md#使用顺序)。

## Linux x86_64

Linux 使用较小的计算环境：Python 3.11.14，numpy、scipy 与 Mac 版本相同，另含 cortech、numba、llvmlite 和 nibabel，不含 SimNIBS。锁文件为 [`manifest-linux-64.json`](../configs/runtime/manifest-linux-64.json)、[`conda-linux-64.explicit.txt`](../configs/runtime/conda-linux-64.explicit.txt) 和 [`pip-linux-64.txt`](../configs/runtime/pip-linux-64.txt)，每个包都记录 SHA-256，不从源码编译。

在 Linux 上，基础包 `base` 支持区域半径搜索（`search`）和第一代信号仿真。评价导入或新建的电极坐标（`evaluate`）需要名义头皮节点表（`scalp-node-table`，归档未压缩，归档与展开后的文件均约 1.40 GB）。跨头模研究还需要各头模包（`head-<id>`）。请使用维护者提供的模型镜像，或从构建这些文件的 Mac 复制。

需要 x86_64 Linux（glibc 2.28 或更新，例如 Ubuntu 24.04）、Node.js 22.18.0 或更新（源码检出仅在构建 `webapp/` 与运行跨语言对拍测试时需要，`eeglayoutlab` 命令行本身为纯 Python）、Python 3.9 或更新，以及 Miniforge 或 micromamba；不需要编译器。

先向维护者取得包含索引所对应 `base`、`scalp-node-table` 清单和归档的模型镜像。模块化数据包尚未全部公开上传；公开的旧基础压缩包不能单独支持 Linux 坐标评价。在已克隆的仓库中运行：

```sh
python3 scripts/setup_local.py --install-table --from /path/to/model-mirror --smoke
.venv/bin/eeglayoutlab quickstart --from /path/to/model-mirror
```

将镜像路径替换为维护者提供的实际目录。初始化会先安装并链接节点表，再运行坐标评价自检。完整流程见[复现论文中的四个示例](installation.zh-CN.md#复现论文中的四个示例)。

以下命令仅用于计算环境的预览与安装，不会创建 `.venv`、构建界面或安装节点表：

```sh
python3 scripts/bootstrap_runtime.py
python3 scripts/bootstrap_runtime.py --execute
```

完成上述完整初始化后，可用 `.runtime/compute-linux-64/bin/python scripts/build_scalp_node_table.py --verify` 核对已安装的节点表。

环境安装在 `.runtime/compute-linux-64/`。没有 `.runtime/simnibs-4.6.0/` 时，网页服务和命令行会自动选用它。2026-11-21 在 Docker `linux/amd64`（Apple M3 Ultra 上经 Rosetta 模拟）中验证，示例 1–3（当时的全部示例）与 `expected.json` 的差异都在 `1e-6` 以内，与 Mac 结果的最大差为 `4.1e-14`。2026-11-23 在实体 x86_64 机器（Ubuntu 26.04.1 LTS，Intel Core i9-14900K）上复验。模型数据通过 `eeglayoutlab data install` 安装并校验，示例 1–3 与 `expected.json` 一致，与同一代码的 Mac 结果最大差为 `3.5e-14`。坐标评价的峰值内存为 375 MiB，半径搜索为 699 MiB。

## Windows

暂不支持原生安装。用 WSL2（Ubuntu 24.04）时可参照 [Linux 安装步骤](#linux-x86_64)，该组合仍待实测。原生安装还需要 `win-64` 锁文件、适配 `python.exe` 与 `Lib/site-packages` 的运行时路径，以及替换 `reception_forward_provider.py` 使用的 `fcntl` 文件锁。这一改动会改变设计评价的缓存键。仓库用 `.gitattributes` 避免 Git for Windows 转换换行符导致数据清单校验失败。
