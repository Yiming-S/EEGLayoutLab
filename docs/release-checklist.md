# Release Checklist (`v0.4.0`)

这份清单用于 **EEG Layout Lab `v0.4.0`** 的本地预检与手动发布。`0.4.0` 是 `0.3.0` 之后的版本，发行名由 `compact-eeg` 改为 `eeglayoutlab`。它包含第 4 阶段的身份变更：请求键与记录格式变了，结果按新键重算一次，`0.3` 及更早的记录只读不改写。它还包含暂定的公开 Python API（`1.0` 之前其接口仍可能变），以及 15 个数据包的新清单。详见 [`CHANGELOG.md`](../CHANGELOG.md)。`1.0.0` 等插件 API 稳定后再发（第 4 阶段计划，决定 F10）。

`0.3.0` 从未打标签：远端标签只有 `v0.1.1`、`v0.1.2`、`v0.2.0` 和 `architecture-v1.0`。因此 `v0.4.0` 是 `v0.2.0` 之后的第一个版本标签，Release 说明应同时引用 `CHANGELOG.md` 的 `0.4.0` 与 `0.3.0` 两节。

本地预检只读不改文件。推送 `main` 会触发网站部署，推送版本标签会触发版本文档和 GitHub Release 草稿流程，最终发布由维护者手动确认。

## 1. 运行本地自动预检

在仓库根目录运行预检脚本。它核对以下各项：7 处版本字段；15 个数据包的 `accepts_code` 范围（`>=0.2.0,<2.0.0`），以及每个包的清单指纹、内容指纹与大小；`base` 的 21 个文件；三行安装与前端提示接线；GitHub Actions 工作流；发行元数据；`CHANGELOG.md` 标题。

```bash
.venv/bin/python scripts/prepare_release.py --check
```

`CHANGELOG.md` 首个 `## ` 标题为 `## 0.4.0 — YYYY-MM` 且全部通过时，末行输出 `[READY]`（否则输出 `[NEXT]` 并提示待补标题）。

数据包清单与归档的本地核验只读不写。`0.4.0` 的清单与 `0.3.0` 的归档分放两处，所以要分别指定：

```bash
.venv/bin/python scripts/prepare_release.py \
  --verify-archives /path/to/release-0.4.0/packages \
  --archive-dir /path/to/softwarex-release-candidate/packages
```

脚本按 `data/packages.json` 核对每个清单（`<名>-1.0.0.json`）的 SHA-256，再按清单核对其归档的大小与 SHA-256。`base` 与 `scalp-node-table` 必须齐全，其余包有则核验，缺则列出。两个颅骨电导率表包没有归档，会列为"清单已核验、归档不在"。

## 2. 数据包：新清单，内容与归档不变（决定 F8）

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

> 10 个 IXI 头模包（`head-ixi*`）组合了 CC BY-SA 3.0 与 CC BY-NC 4.0 条款，待许可决定后再公开上传。在此之前只用于本地镜像或私有 CI 缓存。

## 3. 版本号、发行名与发行元数据

以下 7 处版本字段须统一为 `0.4.0`：

- [`pyproject.toml`](../pyproject.toml)（`version = "0.4.0"`，同时 `name = "eeglayoutlab"`，与 `src/eeglayoutlab/data/store.py` 的 `DISTRIBUTION` 一致）
- [`webapp/package.json`](../webapp/package.json)（`"version": "0.4.0"`）
- [`webapp/package-lock.json`](../webapp/package-lock.json) 顶层及 `packages[""]` 的 `"version"`（手动改两行，不跑 `npm install`）
- [`packaging/conda-forge/eeglayoutlab/recipe.yaml`](../packaging/conda-forge/eeglayoutlab/recipe.yaml)（`context.version: "0.4.0"`）
- [`CITATION.cff`](../CITATION.cff)（`version: 0.4.0` 及发版日期 `YYYY-MM-DD`）
- [`.zenodo.json`](../.zenodo.json)（`"version": "0.4.0"`）

同时核对以下各处：`packaging/conda-forge/eeglayoutlab/run_test.py` 的默认版本；[`SECURITY.md`](../SECURITY.md)（`0.4.x`）；`.github/workflows/release.yml` 的试运行标签与文档版本（`0.4`）；README；[`CHANGELOG.md`](../CHANGELOG.md) 已将条目归入 `## 0.4.0 — YYYY-MM`（不留空的 `## Unreleased`）。

随后复检：

```bash
.venv/bin/python scripts/prepare_release.py --check
PYTHONPATH=src .venv/bin/python -m pytest -m 'not data_bundle and not native_runtime' -q
```

## 4. 维护者手动执行的步骤

1. **推送 `main`**：由维护者决定时机，触发 `checks.yml`。
2. **打标签**：`git tag -a v0.4.0` 并推送。`release.yml` 会构建 Conda 包、客户端/展示站归档与校验文件，用 `mike` 发布 `0.4`（`latest`）文档，并创建 **Draft GitHub Release**。
3. **发布数据包**：把 15 个新清单与归档放在同一处（GitHub Release 资产，或 Zenodo），每个 `<名>-1.0.0.json` 旁边是 `<名>-1.0.0.tar`，即 `eeglayoutlab data install --from` 期望的布局。13 个归档取自 `0.3.0` 镜像，两个颅骨表归档按第 2 节写出。IXI 头模包待许可决定。上传前用第 1 节的 `--verify-archives` 核对。若要让 `data install` 无需 `--from`，须把公开地址写入 `data/packages.json` 的 `urls`（`data build --url-base`）。这会改变索引，须另行提交。
4. **刷新 CI 数据缓存**：`data.yml` 与 `package.yml` 的缓存键由 `base` 与 `scalp-node-table` 的 `manifest_sha256` 组成，新清单使键改变。请手动触发 `data.yml`（`seed_cache=true`，`release_tag` 指向含新清单与归档的标签）；`package.yml` 的 `data_release_tag` 同理。
5. **Zenodo**：`.zenodo.json` 已为 `0.4.0`；若已启用 GitHub 与 Zenodo 的集成，Release 发布时会按它归档代码。数据包若上传 Zenodo，15 个包共约 17.93 GB、30 个文件（含清单），一个记录即可（默认上限 50 GB、100 个文件）。
6. **最终人工核验**：在干净的 Mac 或 Linux 环境中，按[安装手册](installation.zh-CN.md)安装构建产物，跑通 `eeglayoutlab quickstart` 与 `eeglayoutlab doctor --smoke` 后，再发布 Release。
