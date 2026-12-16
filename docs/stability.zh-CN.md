# 稳定性与版本

本页说明 EEGLayoutLab 哪些部分是公开的、新版本可以改什么、哪些文件始终可读。1.0.0 之前，0.x 的次版本仍可能改动公开接口；从 1.0.0 起公开接口冻结，只有主版本才会做不兼容的改动（[计划 0007](design/0007-one-zero-plan.md)，决定 Q1 至 Q6）。

公开接口记录在 [`contracts/public-surface.json`](../contracts/public-surface.json) 中，由 `scripts/public_surface.py` 从代码生成；两者不一致时有测试会失败。改动公开接口时，要和改动它的代码一起提交，并写进[更新日志](../CHANGELOG.md)。

## 哪些是公开的

- **Python API：** `eeglayoutlab.api` 的 `__all__` 中的名字、它们的参数和抛出的异常（[Python API](python-api.md)）。
- **插件 API：** `eeglayoutlab.plugins` 和 `eeglayoutlab.plugins.testing`（各自 `__all__` 中的名字）；`python -m eeglayoutlab.plugins.testing` 及其答复 `eeglayoutlab-plugin-kit/1`；入口点组 `eeglayoutlab.noise_models`、`eeglayoutlab.metrics` 和 `eeglayoutlab.coordinate_formats`；插件声明的语法及其 reason 码（[插件](plugins.md)）。
- **命令行：** 各命令及其参数、选项、退出码、写出的文件，`eeglayoutlab doctor --json` 和 `eeglayoutlab --version`（[命令行](command-line.md)）。
- **reason 码：** 拒绝的 `reason`，无论它出现在异常类型、结果文件还是答复里。
- **环境变量：**

<!-- public-environment:start -->
| 变量 | 含义 |
| --- | --- |
| `EEGLAYOUTLAB_DATA_DIR` | 数据目录：数据包、记录和缓存 |
| `EEG_REPOSITORY_ROOT` | 科学根目录，即源码检出（同 `--root`） |
| `EEG_COMPUTE_PYTHON` | 执行计算的解释器（同 `--python`） |
<!-- public-environment:end -->

- **用户保存或交换的文件格式，** 以其 `schema` 成员命名，列出代码中出现的每个版本。凡是作为输入的格式，列出的每个版本都能读取；除非 [API 格式](../contracts/api-formats.md)另有说明，同一格式的最后一个版本是当前写出的版本：

<!-- public-formats:start -->
| 类别 | 格式及其版本 |
| --- | --- |
| 设计与坐标 | `eeg-electrode-design/1`; `electrode-coordinate-source/1`, `electrode-coordinate-source/2`, `electrode-coordinate-source/3`, `electrode-coordinate-source/4`; `eeg-personalized-montage/1`; `eeg-hardware-sizing-reference/1` |
| 请求 | `design-submission/1`; `eeg-robustness-study/1`, `eeg-robustness-study/2` |
| 结果与记录 | `design-evaluation/1`, `design-evaluation/2`, `design-evaluation/3`; `electrode-editor/1`, `electrode-editor/2`; `source-reception/1`, `source-reception/2`; `source-reception-v1/2`; `source-reception-v2/2`; `eeglayoutlab-radius-sweep/1`, `eeglayoutlab-radius-sweep/2` |
| 研究与项目 | `eeg-robustness-study-export/2`; `research-project/1`, `research-project/2`; `research-project-snapshot/1`, `research-project-snapshot/2` |
| 复现包与交付 | `eeg-reproducibility-bundle/1`, `eeg-reproducibility-bundle/2`; `eeg-research-delivery/1`, `eeg-research-delivery/2` |
| 记录与先验 | `eeg-covariance-summary/1`; `eeg-data-prior/1`; `eeg-channel-subset/1` |
| 命令行 | `eeglayoutlab-cli-run/1`, `eeglayoutlab-cli-run/2`; `eeglayoutlab-cli-study/2`; `eeglayoutlab-cli-pareto/1`; `eeglayoutlab-doctor/2` |
| 数据包 | `eeglayoutlab-data-package/1`; `eeglayoutlab-data-index/1` |
| 插件 | `eeglayoutlab-plugin-kit/1`; `extension/1` |
<!-- public-formats:end -->

## 哪些不是公开的

- **网页端与本地服务之间的 HTTP API。** 它有文档（[API 格式](../contracts/api-formats.md)），并用请求头 `X-EEG-API-Version` 标明版本，版本变化时页面会要求刷新；但次版本可以改动它（Q2）。
- **`eeglayoutlab` 的其他所有模块，** 以及公开模块中未列入 `__all__` 的名字。
- **数据目录和工作区的内部布局。** 请通过命令、应用和 Python API 读取和修改。
- **其他环境变量，** 例如托管版、网页端构建和测试所用的变量。
- **`python -m eeglayoutlab.workers.*`，** 即服务和命令行启动的计算进程。
- **给人看的文字：** 消息、进度、帮助和报告的措辞与语言，例如 `eeglayoutlab plugins check` 输出的各行（Q6）。程序应依赖的是类型、`reason` 码、退出码和格式名。
- **应用各页面的地址。** 旧地址在整个 1.x 期间都会重定向（0004 第 9 节）。

## 版本可以改什么

版本号为 主版本.次版本.修订版本（MAJOR.MINOR.PATCH）。

- **修订版本** 只修复缺陷，不改动任何公开的名字、参数、选项、退出码、reason 码或格式。
- **次版本** 可以新增：函数、带默认值的参数、命令、选项、reason 码、格式或某个格式的新版本。它也可以改动非公开的部分，以及下文所说的 key 和数值。
- **主版本** 可以删除或改动公开的部分。
- **弃用。** 要删除的公开名字、选项或格式，先在某个次版本中弃用：给出 `DeprecationWarning`（命令行上为一条提示），并写进更新日志。直到下一个主版本才真正删除。

插件接口有自己的版本号 `eeglayoutlab.plugins.API_VERSION`，规则相同；插件用 `api` 声明它接受的版本范围。

## key 与数值

记录的 key 涵盖了产生它的一切：请求、代码、数据和数值计算库。key 和数值不属于公开接口（Q5）。次版本可以改动某项计算，或只改动它的代码，从而改变其结果的 key。每一次这样的改动都会写在更新日志的“Scientific and identity changes”一节中。这种改动前后，已存的结果不会被复用：再次需要时会重新计算。

要在不同机器或版本之间比较，请比较数值，而不是 key（`eeglayoutlab examples run` 按 1e-6 的容差检查）。

## 始终可读

已发布版本写出的每一份记录、设计、复现包、先验和项目，后续版本都能读取，即上面格式表中列出的各版本（0001 第 8 节）。读取旧版本时也可能转换它：0.3 的扫描结果在被修改时保存为 `/2`。`eeglayoutlab workspace import-legacy` 会把 0.3 及更早版本 Node 主机的记录复制到工作区。

## 平台

- **支持：** Apple 芯片（arm64）的 macOS 和 x86_64 的 Linux。不支持原生 Windows。
- **Python：** 源码安装支持 3.11 至 3.13；conda 包使用 Python 3.11。
- **数值一致：** 在 macOS arm64 上，各版本之间的结果按逐位一致检查；在 Linux 上，按各测试记录的容差检查。

## 已知限制

- 运行插件的计算进程中途退出时，报告的失败信息不会指出是哪个插件。
- 一致性检查工具对 `standard64` 的两次噪声调用，在报告中共用标签 `scene standard64`。
- 服务关闭时被取消的请求，可能在服务日志中留下一段 traceback。
- 服务和 Python API 用运行它们的 Python 所带的 Unicode 版本比较文件名，因此只有较新 Unicode 才视为相同的两个名字，会都交给文件系统。
- 搜索的拒绝如果没有附带消息，命令行会显示为 `undefined`。
- 取消个人头模构建时，偶尔会收到意料之外的状态码。
- 重新构建已发布的头模时，每个阶段都会重新计算，不会复用已发布构建中的阶段。
- 在英文界面下，命令行的部分拒绝消息仍以中文显示。
