# Release Checklist (`v0.3.0`)

这份清单用于 **EEG Layout Lab `v0.3.0`** 的本地预检与手动发布。`0.3.0` 是 `0.2.0` 之后的首个正式版本，包含本地 Python 服务与命令行，以及完整的 8–64 导工作流（最小间距 4–12 mm、搜索种子与参数扫描、`standard/2` 稳健性、相近头模、MRI 个人头模、跨头模搜索及示例 4；详见 [`CHANGELOG.md`](../CHANGELOG.md)）。

本地预检只读不改文件；推送 `main` 会触发网站部署，推送版本标签会触发版本文档和 GitHub Release 草稿流程，最终发布由维护者手动确认。

## 1. 运行本地自动预检

在仓库根目录运行预检脚本，核对 7 处版本字段、15 个数据包的 `accepts_code` 范围、`base` + `scalp-node-table` 指纹、三行安装与前端提示接线、7 个 GitHub Actions 工作流、发行元数据及 `CHANGELOG.md` 标题：

```bash
.venv/bin/python scripts/prepare_release.py --check
```

`CHANGELOG.md` 首个 `## ` 标题为 `## 0.3.0 — YYYY-MM` 且全部通过时，末行输出 `[READY]`（否则输出 `[NEXT]` 并提示待补标题）。若本地已打好数据包归档，可顺便核验归档字节和清单指纹：

```bash
.venv/bin/python scripts/prepare_release.py --verify-archives /path/to/staged-data-packages
```

## 2. 数据包保持不变（无需重打归档）

`data/packages.json` 中全部 15 个数据包的 `accepts_code` 均为 `>=0.2.0,<1.0.0`，已覆盖 `0.3.0`，升级软件版本号无需重打数据包。公开的 `v0.2.0` 资产提供旧版基础压缩包 `eeglayoutlab-data-v1.tar.gz` 与校验文件（[v0.2.0 资产页](https://github.com/Yiming-S/EEGLayoutLab/releases/expanded_assets/v0.2.0)）。

| 数据包 | 版本 | 解压体积 | 归档文件与配套清单 | Manifest SHA-256（前 16 位） | 说明 |
| --- | --- | --- | --- | --- | --- |
| `base` | `1.0.0` | `0.41 GB`（21 文件） | `eeglayoutlab-data-base-1.0.0.tar` + `.json` | `defe75a4df548ed0` | 区域搜索、基础电极编辑与 v1 信号仿真；分发须保留 Ernie 署名与许可 |
| `scalp-node-table` | `1.0.0` | `1.40 GB`（依赖 `base`） | `eeglayoutlab-data-scalp-node-table-1.0.0.tar` + `.json` | `aad25cffa9bc875f` | 免 SimNIBS 评价新坐标、电极删减重评与稳健性研究 |

> 其余 10 个 IXI 头模包（`head-ixi*`）待 CC BY-SA + CC BY-NC 组合条款确认后再公开上传，当前仅用于本地镜像或私有 CI 缓存。

## 3. 版本号与发行元数据

以下 7 处版本字段须统一为 `0.3.0`：

- [`pyproject.toml`](../pyproject.toml)（`version = "0.3.0"`）
- [`webapp/package.json`](../webapp/package.json)（`"version": "0.3.0"`）
- [`webapp/package-lock.json`](../webapp/package-lock.json) 顶层及 `packages[""]` 的 `"version"`（手动改两行，不跑 `npm install`）
- [`packaging/conda-forge/eeglayoutlab/recipe.yaml`](../packaging/conda-forge/eeglayoutlab/recipe.yaml)（`context.version: "0.3.0"`）
- [`CITATION.cff`](../CITATION.cff)（`version: 0.3.0` 及发版日期 `YYYY-MM-DD`）
- [`.zenodo.json`](../.zenodo.json)（`"version": "0.3.0"`）

同时核对 `packaging/conda-forge/eeglayoutlab/run_test.py` 默认版本、[`SECURITY.md`](../SECURITY.md)（`0.3.x`）、`.github/workflows/release.yml` 试运行标签，以及 [`CHANGELOG.md`](../CHANGELOG.md) 已将条目归入 `## 0.3.0 — YYYY-MM`（不留空的 `## Unreleased`）。

随后复检：

```bash
.venv/bin/python scripts/prepare_release.py --check
PYTHONPATH=src .venv/bin/python -m pytest -m 'not data_bundle and not native_runtime' -q
```

## 4. 推送、CI 与草稿 Release 审核（维护者手动执行）

1. **推送 `main`**：触发 `checks.yml`。若需刷新数据缓存，手动触发 `data.yml` 并勾选 `seed_cache=true`，把 `release_tag` 指向含 `base` 与 `scalp-node-table` 归档的标签。
2. **创建并推送带注释的 Tag**：`git tag -a v0.3.0` 并推送。`release.yml` 会构建 Conda 包、客户端/展示站归档与校验文件，用 `mike` 发布 `0.3`（`latest`）文档，并创建 **Draft GitHub Release**。
3. **最终人工核验**：在干净的 Mac 或 Linux 环境中按[安装手册](installation.zh-CN.md)安装构建产物，跑通 `eeglayoutlab quickstart` 和 `eeglayoutlab doctor --smoke` 后再发布 Release。
