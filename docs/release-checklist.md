# Release Checklist (`v0.3.0`)

这份本地发布操作清单对应 **EEG Layout Lab `v0.3.0`** 的准备与手动发布流程。`0.3.0` 是 `0.2.0` 之后的第一个版本，包含本地 Python 服务与命令行（设计 0001 第 2–3 阶段）以及 8–64 导工作流（计划 0005）：8–63 个电极的搜索与评价、最小电极间距 4–12 mm、搜索种子与参数扫描、会话鲁棒性 `standard/2`、相近头模、由 MRI 构建的个人头模、在个人头模上搜索，以及 8 导示例（示例 4）。完整条目见 [`CHANGELOG.md`](../CHANGELOG.md) 的 `## 0.3.0` 一节。

> 仓库策略（`U28`）：所有推送、打 Tag、创建/发布 GitHub Release 与上传数据包均由维护者本人执行，自动化脚本绝不主动推送或公开任何内容。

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

`data/packages.json` 中全部 15 个数据包均声明 `"accepts_code": ">=0.2.0,<1.0.0"`，覆盖 `0.3.0`。版本号不进入任何请求或缓存键，因此升级代码版本**不需要重新构建 `.tar` 数据包**。数据包继续托管在 `v0.2.0` Release 资产上：`data/packages.json`、`data/manifest.json` 与文档中的 `v0.2.0` 下载链接保持不变，`data/packages.json` 的 `code_version` 仍为构建数据索引时的 `0.2.0`。

| 数据包 | 版本 | 解压体积 | 归档文件与配套清单 | Manifest SHA-256（前 16 位） | 用途与公开状态 |
| --- | --- | --- | --- | --- | --- |
| `base` | `1.0.0` | `0.41 GB`（21 文件） | `eeglayoutlab-data-base-1.0.0.tar` + `.json` | `defe75a4df548ed0` | 区域半径搜索、基础电极编辑与 v1 信号仿真（可公开，含 Ernie CC BY-NC 署名） |
| `scalp-node-table` | `1.0.0` | `1.40 GB`（依赖 `base`） | `eeglayoutlab-data-scalp-node-table-1.0.0.tar` + `.json` | `aad25cffa9bc875f` | 免 SimNIBS 任意新坐标评估、电极删减重评与鲁棒性研究（与 `base` 同批公开） |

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

1. **推送 `main`**：`checks.yml` 在 `ubuntu-24.04` 与 `macos-15` 上运行前端构建与 Python 全量校验；`data.yml` 与 `browser.yml` 在默认数据缓存已种下后运行示例 1、2、4 与真实 Chrome 工作流（首次需对 `data.yml` 手动触发一次 `workflow_dispatch`，勾选 `seed_cache=true`，`release_tag` 填持有 `.tar` + `.json` 的 `v0.2.0`）。
2. **创建并推送带注释的 Tag**：`git tag -a v0.3.0` 后推送。`release.yml` 构建 `cortech`（`linux-64`、`osx-arm64`）与 `eeglayoutlab`（`noarch: python`）Conda 包、客户端静态包与 Showcase 归档、`THIRD_PARTY_WEB_LICENSES.txt` 及 `SHA256SUMS.txt`，用 `mike` 将文档版本 `0.3`（取自 Tag，别名 `latest`）写入 `docs-versions` 分支，并创建 **Draft GitHub Release**（标题 `EEG Layout Lab v0.3.0`，说明由提交标题生成，发布前由维护者改写）。
3. **最终人工核验**：数据包不需要重新上传（仍在 `v0.2.0` 资产上）。在一台干净的 Mac 或 Linux 环境中实测三行安装（`conda create` -> `eeglayoutlab quickstart`，再运行 `eeglayoutlab doctor --smoke`）通过后，再手动点击 Publish Release。
