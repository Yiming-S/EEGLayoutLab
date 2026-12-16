# Release Checklist (`v1.0.0`)

这份清单用于 **EEG Layout Lab `v1.0.0`** 的本地预检与手动发布。`1.0.0` 是 `0.5.0` 之后的版本（[计划 0007](design/0007-one-zero-plan.md)）。从它起公开接口冻结：Python API（`eeglayoutlab.api`）、插件 API（`eeglayoutlab.plugins`，`API_VERSION` 为 `1.0.0`）及其一致性检查工具、命令行及其退出码、文档列出的环境变量和锁定文件中的格式，1.x 只增不改（[稳定性与版本](stability.zh-CN.md)，`contracts/public-surface.json`）。插件 API 的版本变更是 `0.5.0` 以来唯一的身份变更：坐标评价（及建在其上的研究）、v2 信号仿真与原生正演缓存的键各变一次，选择插件的请求也换新键；电极编辑、半径搜索、其他头模与联合搜索、v1 信号仿真与个人头模评价的键不变；数值与 `0.5.0` 逐位相同。`0.5` 时选择插件写出的记录照常可读。数据包与 `0.4.0` 相同。详见 [`CHANGELOG.md`](../CHANGELOG.md)。

`v0.4.0` 与 `v0.5.0` 尚未打标签。按计划 0007 的决定 Q9，二者先于 `v1.0.0`：`v0.4.0` 打在 `907fb55` 上，`v0.5.0` 打在 `7f50817` 上，二者都须先推送（第 5 节第 1、2 步）。

本地预检只读不改文件。推送 `main` 会触发网站部署，推送版本标签会触发版本文档和 GitHub Release 草稿流程，最终发布由维护者手动确认。

## 1. 运行本地自动预检

在仓库根目录运行预检脚本。它核对以下各项：7 处版本字段；15 个数据包的 `accepts_code` 范围（`>=0.2.0,<2.0.0`），以及每个包的清单指纹、内容指纹与大小；`base` 的 21 个文件；三行安装与前端提示接线；GitHub Actions 工作流；发行元数据；`CHANGELOG.md` 标题。

```bash
.venv/bin/python scripts/prepare_release.py --check
```

`CHANGELOG.md` 首个 `## ` 标题为 `## 1.0.0 — YYYY-MM`、`base`、`scalp-node-table` 与 `head-ernie_xh` 在 `data/packages.json` 中都有 https 地址，且全部通过时，末行输出 `[READY]`；否则每缺一项输出一行 `[NEXT]`（计划 0007，Q9）。

数据包清单与归档的本地核验只读不写。`0.4.0` 的清单与 `0.3.0` 的归档分放两处，所以要分别指定：

```bash
.venv/bin/python scripts/prepare_release.py \
  --verify-archives /path/to/release-0.4.0/packages \
  --archive-dir /path/to/softwarex-release-candidate/packages
```

脚本按 `data/packages.json` 核对每个清单（`<名>-1.0.0.json`）的 SHA-256，再按清单核对其归档的大小与 SHA-256。`base` 与 `scalp-node-table` 必须齐全，其余包有则核验，缺则列出。两个颅骨电导率表包没有归档，会列为"清单已核验、归档不在"。

## 2. 数据包：沿用 `0.4.0` 的清单与归档

`1.0.0` 不改数据包：15 个清单的 `accepts_code` 为 `>=0.2.0,<2.0.0`，已包含 `1.0.0`；清单、内容与归档都与 `0.4.0` 相同，`scripts/prepare_release.py` 的 `EXPECTED_PACKAGES` 未变。`data/packages.json` 的 `code_version` 是写出该索引的代码版本，仍为 `0.4.0`，不必改。以下为 `0.4.0` 时的说明，供尚未发布数据包时参考。

- **改了什么**：15 个数据包的清单只改 `accepts_code`，由 `>=0.2.0,<1.0.0` 改为 `>=0.2.0,<2.0.0`，`0.4.0` 及以后直到 `2.0.0` 之前的代码都能安装。数据包版本仍为 `1.0.0`，文件、内容指纹与归档均不变。`eeglayoutlab data build` 默认写出的范围也改为 `>=0.2.0,<2.0.0`。
- **索引**：`data/packages.json` 及其资源副本 `src/eeglayoutlab/resources/data/packages.json` 按 SHA-256 指向新清单，`code_version` 为 `0.4.0`，`urls` 仍为空。
- **新清单在哪**：维护者研究目录的 `reproduction/release-0.4.0/packages/`，内有 15 个清单、`packages.json`、生成它们的 `make_packages.py`（可重跑，`--check` 只比较不写），以及列出全部指纹的 `README.md`。该脚本从 `0.3.0` 镜像读取 13 个清单。两个颅骨表包的清单从含其文件的科学根目录重建。每个旧清单先核对 `0.3.0` 索引的指纹，再改范围。
- **归档在哪**：不复制。13 个包的归档就是 `0.3.0` 本地镜像 `reproduction/softwarex-release-candidate/packages/` 中的 `.tar` 字节。`scalp-node-table-skull_x0.5` 与 `scalp-node-table-skull_x2` 从未打成归档。它们的归档是确定性的，可用 `eeglayoutlab data build --root <含其文件的科学根目录> --out <新的空目录> --only <名> --archive <名>` 写出，大小与 SHA-256 须与下表一致。`--out` 必须是新的空目录：`data build` 会在其中写一份只含这一个包的 `packages.json`（以及 `catalog.json`、`report.md`），不能指向 `release-0.4.0/packages/` 或 `0.3.0` 镜像；从中只取 `.tar`。
- **已安装的包**：用 `0.3.0` 清单安装的包照常使用，`data install` 按名称、版本与内容指纹认出它们，不重装也不拒绝。

| 数据包 | 解压体积 | 归档字节 | 清单 SHA-256（`0.4.0`，前 16 位） | 内容 SHA-256（前 16 位） | 归档 SHA-256（前 16 位） |
| --- | ---: | ---: | --- | --- | --- |
| `base` | 0.41 GB（21 文件） | 406261760 | `803d7ac1034279c6` | `01083d8e504feee2` | `f2c6e49730831339` |
| `scalp-node-table` | 1.40 GB | 1395752960 | `74834349ff97433b` | `9a99d6420362fe06` | `b8220bed6074f622` |
| `scalp-node-table-skull_x0.5` | 1.40 GB | 1395763200 | `41787544f7eb9900` | `10235c1c03fcc0ea` | `30b2f25512890837`（尚未写出） |
| `scalp-node-table-skull_x2` | 1.40 GB | 1395742720 | `1481d18590145407` | `0e8f744af8591468` | `f013de2eda72a824`（尚未写出） |
| `head-ernie_xh` | 1.40 GB | 1399316480 | `257099e51789e933` | `7733154c872c217a` | `c30f658561d6ec03` |
| `head-ixi002` | 1.12 GB | 1124014080 | `23b0c35d8bef0044` | `f26ce38a0d428a52` | `e0303324d4cadaa9` |
| `head-ixi012` | 1.26 GB | 1257205760 | `d0849d5ab49d9ffe` | `22d522b5cf240b32` | `78fc6bab09e4c576` |
| `head-ixi013` | 1.24 GB | 1238036480 | `5c73f6052b7def52` | `70cc11a784eda6c7` | `6b9c2c074dc84564` |
| `head-ixi015` | 1.18 GB | 1181378560 | `d9824e1939ad41d2` | `47ed0e70eb9baf49` | `f6b79a798fda244f` |
| `head-ixi017` | 1.19 GB | 1189376000 | `58a32e5e30edbc47` | `2aa5fc7eb8f2a477` | `b904302796d69346` |
| `head-ixi019` | 1.27 GB | 1268971520 | `3203964ebe5302c0` | `924600970cef0913` | `69865ac7b7cd5127` |
| `head-ixi020` | 1.23 GB | 1231656960 | `62404d73c92654e2` | `d38d1c810195e4d1` | `c030b52faa890db8` |
| `head-ixi035` | 1.20 GB | 1203732480 | `b8f15f62674f7442` | `01c1f63053f2ada0` | `30b6ddc1ce1568d2` |
| `head-ixi230` | 1.13 GB | 1127669760 | `476666a9cf560f9e` | `3568465ea6fa4ab1` | `55ffb6a59632b6e9` |
| `head-ixi231` | 1.11 GB | 1114634240 | `56f78790e7571a71` | `60cc785e9c341c50` | `3b3c55c8674a8642` |

完整指纹见 `scripts/prepare_release.py` 的 `EXPECTED_PACKAGES` 与上述目录的 `README.md`。

> 10 个 IXI 头模包（`head-ixi*`）组合了 CC BY-SA 3.0 与 CC BY-NC 4.0 条款，待许可决定（U20）后再公开上传，作为同一 Zenodo 记录的新版本。在此之前只用于本地镜像或私有 CI 缓存，索引中不写它们的地址（`data build --unpublished`）。

## 3. 版本号、发行名与发行元数据

以下 7 处版本字段须统一为 `1.0.0`：

- [`pyproject.toml`](../pyproject.toml)（`version = "1.0.0"`，同时 `name = "eeglayoutlab"`，与 `src/eeglayoutlab/data/store.py` 的 `DISTRIBUTION` 一致）
- [`webapp/package.json`](../webapp/package.json)（`"version": "1.0.0"`）
- [`webapp/package-lock.json`](../webapp/package-lock.json) 顶层及 `packages[""]` 的 `"version"`（手动改两行，不跑 `npm install`）
- [`packaging/conda-forge/eeglayoutlab/recipe.yaml`](../packaging/conda-forge/eeglayoutlab/recipe.yaml)（`context.version: "1.0.0"`）
- [`CITATION.cff`](../CITATION.cff)（`version: 1.0.0` 及发版日期 `YYYY-MM-DD`，发版当天核对）
- [`.zenodo.json`](../.zenodo.json)（`"version": "1.0.0"`）

同时核对以下各处：`packaging/conda-forge/eeglayoutlab/run_test.py` 的默认版本；[`SECURITY.md`](../SECURITY.md)（`1.0.x`）；`.github/workflows/release.yml` 的试运行标签与文档版本（`1.0`）；README（`v1.0.0`）；[`CHANGELOG.md`](../CHANGELOG.md) 已将条目归入 `## 1.0.0 — YYYY-MM`（不留空的 `## Unreleased`）；[计划 0007](design/0007-one-zero-plan.md) 各切片均有 Result；`pyproject.toml` 的分类为 `Development Status :: 5 - Production/Stable`。

随后复检：

```bash
.venv/bin/python scripts/prepare_release.py --check
PYTHONPATH=src .venv/bin/python -m pytest -m 'not data_bundle and not native_runtime' -q
```

## 4. 发布前的证据（计划 0007，决定 Q9、Q10）

本地核验只在 macOS arm64 上做过（计划 0007 各切片的 Result）。打 `v1.0.0` 标签前还须：

- **CI 各层**：在发布提交上全部通过且无跳过：Fast checks（ubuntu 与 macOS）；安装形态（`package.yml`）；数据层（`data.yml`）；浏览器层（`browser.yml`，手动运行一次）。数据层与浏览器层需要先播种数据缓存（第 5 节第 3 步）。Linux 由这些 CI 层核验（Q10），不再单独比较两棵代码树。
- **数据包**：由 Ernie 构建的包带 DOI 公开，其地址写入索引（第 5 节第 5、6 步）。
- **不是门槛**：conda-forge（U22，等 cortech 上游）、IXI 头模包（U20）、Safari、PyPI。

## 5. 维护者手动执行的步骤

1. **推送 `main`**：由维护者决定时机，触发 `checks.yml`。
   - **推送前刷新 Action 的固定版本**（计划 0007，Q11；不用 dependabot）。各工作流按提交固定 action，写作 `uses: owner/repo@<40 位 sha> # vX.Y.Z`。逐行核对 `grep -n 'uses:' .github/workflows/*.yml` 列出的每一行：用 `gh api repos/<owner>/<repo>/git/matching-refs/tags/vN.`（`vN` 为该行的主版本；`actions/cache/restore` 与 `actions/cache/save` 查的是仓库 `actions/cache`）列出同一主版本的标签，按版本号（而非文本顺序，如 `sort -V`）取最新的 `vX.Y.Z`，取它指向的提交（对象类型为 `tag` 时，再用 `gh api repos/<owner>/<repo>/git/tags/<sha>` 解引用）；与该行不同时，sha 和注释里的标签一起更新。主版本不变，换主版本另行决定。这样的改动单独提交，CI 各层在其上运行。
2. **先打 `v0.4.0` 与 `v0.5.0`**（Q9）：若仍未打，在 `907fb55` 上 `git tag -a v0.4.0`，在 `7f50817` 上 `git tag -a v0.5.0`，依次推送。
3. **播种 CI 数据缓存并跑完第 4 节的 CI 各层**：手动触发 `data.yml`（`seed_cache=true`，`release_tag` 指向含 `base` 与 `scalp-node-table` 清单和归档的标签；私有预发布标签即可）；`package.yml` 的 `data_release_tag` 同理。
4. **写出两个颅骨表的归档**（若要随 `1.0.0` 一起发布）：按第 2 节用 `data build --only <名> --archive <名>` 写到新的空目录，大小与 SHA-256 须与表中一致。
5. **发布由 Ernie 构建的数据包**（Q9）：`base`、`scalp-node-table`、`head-ernie_xh`，以及已写出归档的颅骨表，放进一个 Zenodo 记录并取得 DOI。每个 `<名>-1.0.0.json` 旁边是 `<名>-1.0.0.tar`，即 `eeglayoutlab data install --from` 期望的布局。13 个归档取自 `0.3.0` 镜像。上传前用第 1 节的 `--verify-archives` 核对。
6. **把地址写入索引**（单独提交）：在 `data/packages.json` 中给已发布的包写上清单的 https 地址（逐项填写 `urls`；或用 `data build --url-base <记录的文件地址> --unpublished <未发布的包> ...` 重写索引，再核对清单指纹未变），然后运行 `python -m eeglayoutlab.adapters.resources --write` 更新资源副本，`prepare_release.py --check` 不再为数据包输出 `[NEXT]`。索引中的地址不进入任何缓存键。
7. **打标签**：`prepare_release.py --check` 输出 `[READY]` 后，`git tag -a v1.0.0` 并推送。`release.yml` 会构建 Conda 包、客户端/展示站归档与校验文件，用 `mike` 发布 `1.0`（`latest`）文档，并创建 **Draft GitHub Release**。
8. **Zenodo**：`.zenodo.json` 已为 `1.0.0`；若已启用 GitHub 与 Zenodo 的集成，Release 发布时会按它归档代码。
9. **最终人工核验**：在干净的 Mac 或 Linux 环境中，按[安装手册](installation.zh-CN.md)安装构建产物，跑通 `eeglayoutlab quickstart` 与 `eeglayoutlab doctor --smoke`（数据包已发布后无需 `--from`），并装一个[示例插件](../examples/plugins/README.md)跑通 `eeglayoutlab plugins enable` 与 `plugins check` 后，再发布 Release。
