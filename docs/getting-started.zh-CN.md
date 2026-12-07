# EEG Layout Lab 网页版使用指南

EEG Layout Lab 是面向实验范式与头戴硬件研发的脑电电极布局数字仿真开源平台，支持三维有限元头模、8–64导场景化区域搜索、EEG/fMRI 功能先验映射、个体头型几何拟合、成人 S/M/L 硬件尺码公差评估、电极编辑、方案对比和信号仿真。

项目目前集中维护网页版。界面在浏览器中使用，由本地 Python 服务 `eeglayoutlab serve` 提供，计算由 Python／SimNIBS 工作进程完成。

[完整安装手册](installation.zh-CN.md) · [完整使用手册（图文版）](user-manual.zh-CN.md) · [源码安装](source-installation.zh-CN.md)

## 运行方式

| 方式 | 当前状态 | 说明 |
| --- | --- | --- |
| 在线展示版 | 直接打开 | 从[展示站](https://eeglayout.org/)浏览布局、三维头模和已有结果。 |
| 本机源码版 | 当前公开安装方式 | 按[源码安装说明](source-installation.zh-CN.md)安装，再在浏览器里计算自己的布局。 |
| 本机 Conda 打包版 | 本地通道测试 | 打包维护者可按[安装手册](installation.zh-CN.md)使用本地通道安装。 |
| 服务器网页版 | 冻结 | 使用旧版 Node 服务，冻结在标签 `node-host-freeze`。 |

Mac 桌面版已停止维护，桌面外壳和打包工具已从当前源码中移除。[v0.1.2 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.1.2)保留最后一个桌面版的发布记录。当前使用的基础数据包见 [v0.2.0 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)。

## 在本机打开网页版

在 Apple Silicon Mac 上，按[源码安装说明](source-installation.zh-CN.md)在仓库根目录运行 `python3 scripts/setup_local.py --smoke`，随后运行：

```sh
.venv/bin/eeglayoutlab quickstart --base-only
```

命令会在浏览器中打开应用；工作区目录 `~/eeglayoutlab-workspace` 保存任务列表、研究项目等，可以换成任意目录。使用期间保持终端运行；结束使用时，在终端按 **Control + C** 停止服务。每次启动的地址都不同：上一次运行留下的标签页会提示重新运行命令。

源码与基础数据包均可直接公开获取（数据包及校验文件位于 [v0.2.0 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)，无需登录 GitHub；完整历史计算缓存不包含在基础数据包内）。首次安装后可运行 `.venv/bin/eeglayoutlab examples run --skip-cross-head`（示例 1、2、4）验证本机计算环境与模型数据。

![首次打开浏览器工作区中文标注示意图：顶栏五大功能板块、任务队列连接角标、中英与主题切换以及三大起点入口](images/workspace-first-launch.zh-CN.svg)

## 使用顺序

> 含完整配图、九大头皮解剖区域代码、三项保留率指标解读、真实脑电先验/通道子集与命令行批处理脚本的系统教程，请参阅 **[完整使用手册（图文版）](user-manual.zh-CN.md)**。

![端到端六阶段科研工作流全景图：方案生成、精细调优、对比判据、假设检验、接收仿真与离线交付](images/research-workflow-map.zh-CN.svg)

1. **工作区**：首页列出新建布局的入口、最近的布局、计算任务、稳健性研究和研究项目。
2. **布局 → 布局列表**：每个布局一行；“查看布局”打开布局详情页，列出同一组坐标在各条件下的评价，并从这里进入对比、信号仿真和稳健性研究。
3. **布局 → 区域设计／坐标导入／电极编辑**：结合实验场景、8–64导通道预算、电极直径与最小间距（默认 4 mm，可选 6–12 mm，计算前显示各区容量）与可选 EEG/fMRI 先验搜索最佳布局；导入外部 8–64 点坐标评价，或按头围/头长宽指数与正侧面头型照片把布局几何拟合到个体头型，并在三个相近头模上评分；也可对已保存 8–64 点布局做电极增删微调。搜索种子（0–9）与参数扫描（电极数 × 半径 × 区域组合 × 先验 × 种子）用来考察结果随种子的变化，Pareto 视图把同一设置的多个种子合并为均值与范围。区域设计也可在其他头模上搜索，包括由 MRI 构建的个人头模，布局仍保存为 Ernie 坐标（见[在其他头模上搜索](user-manual.zh-CN.md#在其他头模上搜索design)）。
4. **分析 → 方案对比／稳健性研究／信号仿真／通道子集**：对照场景参考线 `τ` 并排比较两套方案并导出坐标或报告；在稳健性工作台执行多案例批处理或计算成人 S/M/L 头围分档与弹簧顶针行程 CAD 参考；在信号仿真页对比接收信号；从录音摘要中筛选最优通道子集。坐标评价可附带跨会次稳健性（64 导用 `standard/1`，8–63 导用 `standard/2`）。在稳健性研究页可由本机的 T1（T2 可选）MRI 构建个人头模（charm，仅 macOS，至少 48 GiB 可用内存，约45分钟；见[由 MRI 构建个人头模](user-manual.zh-CN.md#由-mri-构建个人头模robustness)），建成后可单独评价，也可加入 `heads` 研究。
5. **研究结果**：总面积研究的结果，以及两个历史批次。
6. **工作区 → 研究项目**：将布局、编辑结果和信号实验保存为独立快照，记录研究备注与参考条件。项目保存在工作区目录的 `projects/` 中，页面列出此工作区的全部项目，打开时不需要访问密钥。项目内的存档独立于计算队列，原始布局库仍共享。
7. **项目交付**：下载包含原始结果、说明、对比参考条件、版本与校验值的完整交付包。
8. **文档**：在应用里打开“使用指南”，或到[完整使用手册](user-manual.zh-CN.md)查看操作步骤和[评分指标说明](user-manual.zh-CN.md#核心评分指标)。

右上角可切换简体中文和英语。“场景参考线 `τ`”（全头 64 导记作 `100%` 物理归一化刻度，内置轻便穿戴 `35%`、靶向脑区 `60%`、全脑高密 `85%` 快捷预设）仅用于更新现有评分的对照标尺，修改该值不会启动新计算。

## 开发与部署

开发环境和启动命令见[源码安装说明](source-installation.zh-CN.md)。安装后可按[安装手册](installation.zh-CN.md)运行计算自检。

## 版权与第三方材料

本项目以非营利方式开发并免费提供，用于脑电研究、教育与科研协作。原创源代码及配套文档采用 [GNU 通用公共许可证第 3 版，仅限此版本（GPL-3.0-only）](../LICENSE)。该许可证允许商业使用。分发修改版时须遵守 GPL，包括提供对应源码的要求。第三方软件、头模及数据保留各自的许可条款。Ernie 数据来自 [SimNIBS 示例数据集 v4.1](https://github.com/simnibs/example-dataset/releases/tag/v4.1)，版权归 SimNIBS 开发者（2024 年），其派生材料同样遵循 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)。

## 致谢

- David Degras-Valabregue, PhD
- Yi Wang, PhD
- Xi(Chase) Jiang, PhD
