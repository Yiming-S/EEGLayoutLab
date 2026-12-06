# Release Checklist (`v0.3.0`)

这份本地发布操作清单对应 **EEG Layout Lab `v0.3.0`** 的准备与手动发布流程。`0.3.0` 是 `0.2.0` 之后的第一个版本，包含本地 Python 服务与命令行（设计 0001 第 2–3 阶段）以及 8–64 导工作流（计划 0005）：8–63 个电极的搜索与评价、最小电极间距 4–12 mm、搜索种子与参数扫描、会话鲁棒性 `standard/2`、相近头模、由 MRI 构建的个人头模、在个人头模上搜索，以及 8 导示例（示例 4）。完整条目见 [`CHANGELOG.md`](../CHANGELOG.md) 的 `## 0.3.0` 一节。

本地预检只读取文件。维护者推送 `main` 后会触发网站部署。推送版本标签会触发版本文档构建和 GitHub Release 草稿流程。正式发布 Release 由维护者确认。

## 1. 运行本地自动预检

在仓库根目录执行无副作用预检脚本。它读取 `pyproject.toml` 中的版本号，核对 7 处版本字段是否一致、15 个数据包的 `accepts_code` 范围是否覆盖该版本、`base` + `scalp-node-table` 的 SHA-256 指纹、三行安装与前端提示接线、全部 7 个 GitHub Actions 工作流和发行元数据（`CITATION.cff`、`.zenodo.json`、`SECURITY.md`、`THIRD_PARTY_NOTICES.md`、`CHANGELOG.md`），以及 `CHANGELOG.md` 的版本标题：

```bash
.venv/bin/python scripts/prepare_release.py --check
```

全部通过时输出 `[ OK ]` 行；`CHANGELOG.md` 的第一个 `## ` 标题为 `## 0.3.0 — YYYY-MM` 时最后一行为 `[READY]`，否则为 `[NEXT]` 并给出要补的标题（退出码仍为 0，脚本只报告是否就绪，不阻断开发中的工作）。

如果本地归档目录已构建好数据包 `.json` 清单与 `.tar` 归档文件，可一并校验归档字节大小与清单指纹：

```bash
.venv/bin/python scripts/prepare_release.py --verify-archives /path/to/staged-data-packages
```

## 2. 数据包保持不变（无需重打归档）

`data/packages.json` 中 15 个模块化数据包的 `accepts_code` 均为 `>=0.2.0,<1.0.0`，覆盖 `0.3.0`。仅修改软件版本号时可继续使用同一批数据包。当前索引中的模块包下载地址为空，安装时使用维护者提供的镜像或已验证的缓存。公开的 `v0.2.0` 资源包含旧版基础数据归档 `eeglayoutlab-data-v1.tar.gz` 和校验文件。 [公开的 v0.2.0 资产](https://github.com/Yiming-S/EEGLayoutLab/releases/expanded_assets/v0.2.0)

| 数据包 | 版本 | 解压体积 | 归档文件与配套清单 | Manifest SHA-256（前 16 位） | 用途与公开状态 |
| --- | --- | --- | --- | --- | --- |
| `base` | `1.0.0` | `0.41 GB`（21 文件） | `eeglayoutlab-data-base-1.0.0.tar` + `.json` | `defe75a4df548ed0` | 区域半径搜索、基础电极编辑与 v1 信号仿真。镜像分发须保留 Ernie 数据署名和许可 |
| `scalp-node-table` | `1.0.0` | `1.40 GB`（依赖 `base`） | `eeglayoutlab-data-scalp-node-table-1.0.0.tar` + `.json` | `aad25cffa9bc875f` | 可在表覆盖的头皮区域评估新坐标，无需运行 SimNIBS 求解。也用于电极删减重评和鲁棒性研究 |

> 其余 10 个 IXI 个体头模包（`head-ixi*`）受 `U20`（CC BY-SA + Ernie CC BY-NC 组合条款决策）约束，在完成许可确认前仅用于本地镜像或私有 CI 缓存，不随公开 Release 暴露。

## 3. 版本号与发行元数据

以下 7 处版本字段须一致（`0.3.0`），预检脚本逐一核对：

- [`pyproject.toml`](../pyproject.toml)（`version = "0.3.0"`）
- [`webapp/package.json`](../webapp/package.json)（`"version": "0.3.0"`）
- [`webapp/package-lock.json`](../webapp/package-lock.json) 顶层的 `"version"` 与 `packages[""]` 的 `"version"`（两行手工修改，不运行 `npm install`）
- [`packaging/conda-forge/eeglayoutlab/recipe.yaml`](../packaging/conda-forge/eeglayoutlab/recipe.yaml)（`context.version: "0.3.0"`）
- [`CITATION.cff`](../CITATION.cff)（`version: 0.3.0`；`date-released` 为携带版本提交的完整日期 `YYYY-MM-DD`）
- [`.zenodo.json`](../.zenodo.json)（`"version": "0.3.0"`）

同时核对：

- `packaging/conda-forge/eeglayoutlab/run_test.py` 的默认版本、[`SECURITY.md`](../SECURITY.md) 的受支持版本（`0.3.x`）与 `.github/workflows/release.yml` 的试运行版本标签；
- [`CHANGELOG.md`](../CHANGELOG.md) 中原 `## Unreleased` 下的条目已归入 `## 0.3.0 — YYYY-MM`（只写年月，与 `0.2.0`、`0.1.2` 一致），不保留空的 `## Unreleased`，下一次改动再加回；
- `CITATION.cff` 与 `.zenodo.json` 的作者只列实际作者；致谢写在 README 与网页的“关于与版权”说明（页脚链接到它）。

随后再次执行：

```bash
.venv/bin/python scripts/prepare_release.py --check
PYTHONPATH=src .venv/bin/python -m pytest -m 'not data_bundle and not native_runtime' -q
```

## 4. 推送、CI 与草稿 Release 审核（维护者手动执行）

1. **推送 `main`**：`checks.yml` 在 `ubuntu-24.04` 与 `macos-15` 上运行前端构建与 Python 快速检查。数据和浏览器检查使用预先准备的默认数据缓存。手动触发 `data.yml`，勾选 `seed_cache=true`，并把 `release_tag` 填为实际包含 `base` 和 `scalp-node-table` 两组 `.tar` 与 `.json` 文件的发布标签。
2. **创建并推送带注释的 Tag**：`git tag -a v0.3.0` 后推送。`release.yml` 构建 `cortech`（`linux-64`、`osx-arm64`）与 `eeglayoutlab`（`noarch: python`）Conda 包、客户端静态包与 Showcase 归档、`THIRD_PARTY_WEB_LICENSES.txt` 及 `SHA256SUMS.txt`，用 `mike` 将文档版本 `0.3`（取自 Tag，别名 `latest`）写入 `docs-versions` 分支，并创建 **Draft GitHub Release**（标题 `EEG Layout Lab v0.3.0`，说明由提交标题生成，发布前由维护者改写）。
3. **最终人工核验**：在干净的 Mac 或 Linux 环境中按[本地通道安装说明](installation.zh-CN.md)安装构建出的软件包。使用与索引相符的数据镜像或缓存，验证 `eeglayoutlab quickstart` 和 `eeglayoutlab doctor --smoke` 后，再手动发布 Release。
