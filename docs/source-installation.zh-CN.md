# 源码安装说明

按这份指南可以在本机从源码运行或开发网页版。界面在浏览器里打开，本地 Python 服务（`eeglayoutlab serve`）和 Python／SimNIBS 计算进程运行在同一台电脑上。

[完整安装手册](installation.zh-CN.md) · [完整使用手册（图文版）](user-manual.zh-CN.md)

下文先介绍 **Apple Silicon macOS**。**Linux x86_64** 依靠头皮节点表计算，见文末 [Linux 安装步骤](#linux-x86_64)。**Intel 芯片的 Mac** 在 Docker 里运行 Linux 版，见 [Intel Mac](#intel-mac)。**Windows** 暂不支持原生安装，请用 WSL2（尚未测试）。旧版托管服务冻结在 `node-host-freeze`。

## 准备条件

- Apple Silicon（M 系列芯片）Mac，macOS **14 或更新版本**。
- 内存：日常使用 `8 GB`；直接有限元求解（峰值 `3.9–4.3 GiB`）建议 `16 GB`；构建个人头模需要 `64 GB` 或更大内存的 Mac（见[硬件配置](installation.zh-CN.md#硬件配置内存磁盘与处理器)）。
- Node.js **22.18.0 或更新版本**（含 npm），用于构建前端界面。1.0.0 之后的正式版本，只要源码未改动（`git clone --branch vX.Y.Z`）就不需要：安装脚本会下载该版本已构建好的界面并核对 SHA-256。
- 任意系统自带的 **Python 3.9+**（`python3`），用来运行 `scripts/setup_local.py`。**不用另装 Python 3.11 或 `gh`**：初始化脚本会自动配置锁定版本的 **Python 3.11** 计算环境（[运行环境清单](../configs/runtime/manifest.json)），并用它创建 `.venv`。
- 原生 Apple Silicon 版 Miniforge 或 Conda（无需提前激活）。
- Git、Apple 命令行工具和网络连接。

以上工具请全部用原生 Apple Silicon 版本。只有在用 `charm` [构建个人头模](user-manual.zh-CN.md#由-mri-构建个人头模robustness)时，才需要安装 Rosetta 2 来运行 SimNIBS 自带的 x86_64 工具。

### 安装并检查 Miniforge 与 Node.js

1. 从 [Miniforge 官方发布页](https://github.com/conda-forge/miniforge/releases/latest)下载 **`Miniforge3-MacOSX-arm64.sh`**，运行 `bash "$HOME/Downloads/Miniforge3-MacOSX-arm64.sh"` 并使用默认目录 `~/miniforge3`（如装到别处，初始化时加 `--conda /实际路径/bin/conda`）。
2. 从 [Node.js 官网](https://nodejs.org/en/download)安装 macOS 长期支持版（**22.18.0+**），装完重新打开终端。
3. 克隆仓库前先核对工具版本和架构：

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

两次架构检查都应输出 `arm64`，Python ≥ 3.9，Node ≥ 22.18.0。

## 一键快速配置（推荐，3 行命令）

`scripts/setup_local.py` 会自动完成全部初始化：下载并校验 `v0.2.0` 基础数据包、配置 `.runtime/` 计算环境、创建 `.venv` 并安装 `eeglayoutlab`、构建 `webapp/` 界面，最后跑一遍计算自检：

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git && cd EEGLayoutLab
python3 scripts/setup_local.py --smoke
.venv/bin/eeglayoutlab quickstart --base-only
```

重跑 `scripts/setup_local.py` 会跳过已完成的步骤，加 `--plan` 可先预览计划。[Linux 安装](#linux-x86_64)需要的头皮节点表（`scalp-node-table`）和 Ernie 头模（`head-ernie_xh`）已发布在 GitHub 发布页 [`data-1.0.0`](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/data-1.0.0)，可按名称安装。使用 Apple 芯片的 Mac 复跑[图 2 和表 1](installation.zh-CN.md#复现论文中的四个示例)只需 Ernie 基础包。可选的示例 3 还需要 10 套尚未公开的 IXI 头模。

## 分步手动安装（参考）

![本地源码安装四阶段流程与一键脚本示意图](images/install-flow.zh-CN.svg)

### 1. 克隆仓库

```sh
git clone https://github.com/Yiming-S/EEGLayoutLab.git
cd EEGLayoutLab
```

后续命令都在仓库根目录（含 `scripts/` 和 `webapp/` 的文件夹）执行。修改代码前请先新建分支。

### 2. 安装模型数据

从 [v0.2.0 版本页面](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)下载 `eeglayoutlab-data-v1.tar.gz`（压缩约 282.5 MiB，展开 387.41 MiB）和 `eeglayoutlab-data-v1.tar.gz.sha256` 到 `releases/` 目录（无需登录 GitHub）：

```sh
mkdir -p releases
eeglayoutlab_release=https://github.com/Yiming-S/EEGLayoutLab/releases/download/v0.2.0
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz" -o releases/eeglayoutlab-data-v1.tar.gz
curl -fL "$eeglayoutlab_release/eeglayoutlab-data-v1.tar.gz.sha256" -o releases/eeglayoutlab-data-v1.tar.gz.sha256
(cd releases && shasum -a 256 -c eeglayoutlab-data-v1.tar.gz.sha256)
```

校验通过后，**在仓库根目录运行（不要在 `webapp/` 里运行）**：

```sh
python3 scripts/data_bundle.py install releases/eeglayoutlab-data-v1.tar.gz
python3 scripts/data_bundle.py verify
```

数据包共 21 个文件，总计 406,226,293 字节（387.41 MiB）。

### 3. 安装 Python 计算环境

在仓库根目录运行：

```sh
python3 scripts/bootstrap_runtime.py --execute
```

网页服务会自动识别该环境，不用手动激活 Conda。

### 4. 安装 `eeglayoutlab` 命令、构建界面并启动应用

在仓库根目录用第 3 步的环境创建 `.venv`、构建界面，再为**工作区**（保存任务列表、电极名称、稳健性研究和研究项目的目录）启动服务：

```sh
.runtime/simnibs-4.6.0/bin/python -m venv .venv
.venv/bin/python -m pip install -e '.[service]'
(cd webapp && npm ci && npm run build)
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

![终端安装各步骤成功输出检查点示意图：数据包校验、真机计算自检与本地工作区启动](images/install-terminal-checkpoints.zh-CN.svg)

服务就绪后会在空闲端口打印 `http://127.0.0.1:<端口>/open?token=…` 并自动打开浏览器。使用期间保持终端开着，结束时按 **Control + C** 停止。

要端到端验证计算环境与数据（M 系列 Mac 约 25–45 秒，参考机实测 26 秒），可在另一终端运行示例 1、2、4：

```sh
.venv/bin/eeglayoutlab examples run --skip-cross-head
```

连上本地服务后，右上角**任务 / 队列**会显示等待任务数（空闲时为 `0`）。

![首次打开浏览器工作区中文界面标注图：顶栏五大板块、任务队列连接状态、语言与主题切换以及三个起点入口](images/workspace-first-launch.zh-CN.svg)

## 安装完成后，每次怎么打开

在存放仓库的上级目录运行：

```sh
cd EEGLayoutLab
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace
```

拉取前端更新后运行 `cd webapp && npm run build` 重新构建。每次重启都会生成新端口和令牌，请用新打开的标签页；服务已运行时重跑命令会直接切回现有实例。其他选项见 `.venv/bin/eeglayoutlab serve --help`，开发界面可在 `webapp/` 运行 `npm run dev`。

旧版 Node 服务已在第四阶段移出仓库，保留在标签 `node-host-freeze` 中；托管部署从该标签的检出运行。操作流程见[安装与使用](getting-started.zh-CN.md#使用顺序)。

## Linux x86_64

Linux 使用不含 SimNIBS 的精简环境：Python 3.11.14，与 Mac 相同的 `numpy`/`scipy`，外加 `cortech`、`numba`、`llvmlite` 和 `nibabel`。全部依赖按 SHA-256 锁定在 [`manifest-linux-64.json`](../configs/runtime/manifest-linux-64.json)、[`conda-linux-64.explicit.txt`](../configs/runtime/conda-linux-64.explicit.txt) 和 [`pip-linux-64.txt`](../configs/runtime/pip-linux-64.txt) 中，无需编译。

`base` 包支持区域半径搜索（`search`）和一代信号仿真；评价外部坐标（`evaluate`）需要 `scalp-node-table`（约 1.40 GB）；跨头模研究需要各 `head-<id>` 包。`scalp-node-table` 和 `head-ernie_xh` 可从 GitHub 发布页 `data-1.0.0` 按名称安装；颅骨电导率节点表和 IXI 头模尚未公开发布，需从维护者提供的模型镜像安装（`--from`）。也可以从已构建的 Mac 复制。

前置要求：x86_64 Linux（`glibc >= 2.28`：Ubuntu 22.04 / 24.04、Debian 12、RHEL 8 / 9）、Node.js `>= 22.18.0`（仅构建 `webapp/` 与对拍测试需要，`eeglayoutlab` CLI 为纯 Python）、Python `>= 3.9`，以及 Miniforge 或 micromamba。内存 `8 GB`；`4 GB` 估计可用（见[硬件配置](installation.zh-CN.md#硬件配置内存磁盘与处理器)）。

在仓库根目录运行（`--install-table` 从 GitHub 发布页 `data-1.0.0` 下载 `scalp-node-table`；改从离线镜像安装时加 `--from /path/to/model-mirror`）：

```sh
python3 scripts/setup_local.py --install-table --smoke
.venv/bin/eeglayoutlab quickstart
```

初始化会先装好节点表，再运行坐标评价自检。运行全部四个示例请看[跨头模安装步骤](installation.zh-CN.md#复现论文中的四个示例)。

若只想单独配置 `.runtime/compute-linux-64/` 计算环境（不建 `.venv`、不构建前端、不装节点表）：

```sh
python3 scripts/bootstrap_runtime.py
python3 scripts/bootstrap_runtime.py --execute
```

完成后可用 `PYTHONPATH=src .runtime/compute-linux-64/bin/python -m eeglayoutlab.workers.build_scalp_node_table --verify` 校验节点表。该检查从源码仓读取节点表，因此节点表需已安装并放进源码仓（`setup_local.py --install-table` 两步都会做；只运行了 `data install` 时，再运行 `.venv/bin/eeglayoutlab data compose`）。当 `.runtime/simnibs-4.6.0/` 不存在时，服务和命令行会自动选用 `.runtime/compute-linux-64/`。

**CI 每周检查：** Install routes 工作流（[`install.yml`](../.github/workflows/install.yml)）每周在全新的 Ubuntu 22.04、24.04、Debian 12、Rocky Linux 8、9 容器里以 root 从零安装：发行版自带的 `python3`（Rocky Linux 8 的 `python3` 是 3.6，改用 `python39`）、最新 Miniforge、Node.js 24.22.3、克隆当前提交，再用公开的 base 数据运行 `setup_local.py --smoke`；然后按 [Intel Mac](#intel-mac) 一节的转发启动服务，从容器外打开界面。Rocky Linux 8 是 RHEL 8 的重建版，glibc 为 2.28。

**实测记录：** 2026-11-21 在 Docker `linux/amd64`（M3 Ultra Rosetta 模拟）中验证，示例 1–3 与 `expected.json` 误差均在 `1e-6` 内（与 Mac 最大差 `4.1e-14`）；2026-11-23 在实体 Ubuntu 26.04.1 LTS（Intel Core i9-14900K）上复验，与 Mac 最大差 `3.5e-14`，坐标评价峰值内存 375 MiB，半径搜索 699 MiB。

## Intel Mac

Intel 芯片的 Mac（`osx-64`）没有原生版本：运行环境锁文件、Conda 包和 `setup_local.py` 只覆盖 Apple Silicon 与 Linux x86_64。在 Intel Mac 上，请在 Docker 容器里运行 [Linux 版](#linux-x86_64)。Intel Mac 运行 `linux/amd64` 容器不需要转译，功能范围与 Linux 相同：新坐标靠已安装的头皮节点表计算；直接有限元求解、`charm` 和构建节点表需要 Apple Silicon Mac。

先安装 [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/)，再启动一个 Ubuntu 24.04 容器。`-p 127.0.0.1:8765:8765` 只让本机浏览器访问应用，网络上的其他机器访问不到。有模型镜像时，再加 `-v /path/to/model-mirror:/mirror:ro`。

```sh
docker run -it --name eeglayoutlab -p 127.0.0.1:8765:8765 ubuntu:24.04 bash
```

在容器里安装基础工具、Miniforge 和 Node.js，然后运行 Linux 安装脚本。脚本会下载公开的基础包；需要头皮节点表时按 [Linux 安装步骤](#linux-x86_64) 加上 `--install-table`（挂载了镜像时再加 `--from /mirror`）。

```sh
apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git python3 xz-utils socat
curl -fsSLo /tmp/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
bash /tmp/miniforge.sh -b -p /opt/miniforge3
curl -fsSL https://nodejs.org/dist/v24.22.3/node-v24.22.3-linux-x64.tar.xz | tar -xJ -C /opt
export PATH=/opt/miniforge3/bin:/opt/node-v24.22.3-linux-x64/bin:$PATH
git clone https://github.com/Yiming-S/EEGLayoutLab.git /work/EEGLayoutLab && cd /work/EEGLayoutLab
python3 scripts/setup_local.py --smoke
```

服务只接受来自本机回环地址的连接，而 Docker 把映射的端口送到容器的网卡上。用 `socat` 在容器里把它转到 `127.0.0.1`，再在同一端口启动服务：

```sh
socat TCP-LISTEN:8765,bind="$(hostname -i)",fork,reuseaddr TCP:127.0.0.1:8765 &
.venv/bin/eeglayoutlab serve ~/eeglayoutlab-workspace --no-browser --port 8765
```

在 Mac 的浏览器里打开终端打印的 `http://127.0.0.1:8765/open?token=…`。以后再用时，运行 `docker start -ai eeglayoutlab`，然后依次运行 `export PATH=…` 那一行、`cd /work/EEGLayoutLab` 和上面两条命令。

Linux 安装步骤已在 `linux/amd64` 的 Ubuntu 24.04 容器里验证过（见上文实测记录）。2026-12-08 用同样的容器验证了转发：经过 `socat`，令牌链接、界面和 `/api/data-status` 都能正常返回。这组命令还没有在 Intel Mac 实机上跑过。

## Windows

暂不支持原生安装；使用 WSL2（Ubuntu 24.04）时可参照 [Linux 安装步骤](#linux-x86_64)（尚未实测）。原生支持还需补齐 `win-64` 锁文件、Windows 路径适配（`python.exe` 与 `Lib/site-packages`），以及替换 `reception_forward_provider.py` 中的 `fcntl` 锁（该改动会影响全平台设计评价的缓存键）。仓库已通过 `.gitattributes` 禁用 CRLF 转换，避免数据清单校验失败。
