# EEG Layout Lab 网页版使用指南

脑电（EEG）电极贴在头皮哪里，会直接决定你能采到多少脑信号。**EEG Layout Lab** 让你在浏览器里直接对着三维仿真头模排布 8–64 颗电极，看看不同摆法能保留多少信号、哪里有盲区、换到不同人的头型上表现如何，还能播放模拟脑电波形动画。

界面在浏览器中打开，由本机的 Python 服务（`eeglayoutlab serve`）驱动计算。

[完整安装手册](installation.zh-CN.md) · [完整使用手册（图文版）](user-manual.zh-CN.md) · [源码安装](source-installation.zh-CN.md)

## 运行方式

| 方式 | 当前状态 | 适合谁 |
| --- | --- | --- |
| 在线展示版 | 直接打开 | 想先逛逛界面、旋转 3D 头模、体验浏览器端功能（[eeglayout.org](https://eeglayout.org/)） |
| 本机应用 | 一条命令，或用 Conda | 想在自己电脑或服务器上搜索新布局、评价坐标（见[安装手册](installation.zh-CN.md#3-安装应用)；日常使用 `8 GB` 内存就够，见[硬件配置](installation.zh-CN.md#硬件配置内存磁盘与处理器)） |
| 本机源码版 | 需先装开发工具 | 开发，或在 Mac 上直接跑有限元求解、新的单偶极子仿真（见[源码安装说明](source-installation.zh-CN.md)） |
| 服务器网页版 | 冻结 | 旧版 Node 服务，冻结在 `node-host-freeze` |

Mac 桌面版已停止维护（最后记录见 [v0.1.2 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.1.2)）；当前基础数据包见 [v0.2.0 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)。

## 在本机打开网页版

按[安装手册](installation.zh-CN.md#3-安装应用)装好应用后启动：

```sh
eeglayoutlab quickstart
```

从源码安装的，在仓库根目录改用 `.venv/bin/eeglayoutlab quickstart --base-only`。

1. 浏览器会自动打开工作区首页，右上角看到**绿点 + `0`** 就说明连接成功。
2. 你的项目和任务记录保存在工作区目录（默认 `~/eeglayoutlab-workspace`，可换成任意目录）。
3. 使用期间保持终端开着，结束时在终端按 **Control + C** 停止。每次启动端口都会变化，旧标签页不能继续用。

源码和基础数据包均可直接公开下载（[v0.2.0 版本页](https://github.com/Yiming-S/EEGLayoutLab/releases/tag/v0.2.0)，无需登录 GitHub）。装好后可以运行 `.venv/bin/eeglayoutlab examples run --skip-cross-head`（示例 1、2、4）自检。

![首次打开浏览器工作区中文标注示意图：顶栏五大功能板块、任务队列连接角标、中英与主题切换以及三大起点入口](images/workspace-first-launch.zh-CN.svg)

## 使用顺序

> 想看一步步的点击操作（包括 10 分钟上手的双耳周 8 导案例、九大区域代码和三项指标通俗解读），请看 **[完整使用手册（图文版）](user-manual.zh-CN.md)**。

![端到端六阶段科研工作流全景图：方案生成、精细调优、对比判据、假设检验、接收仿真与离线交付](images/research-workflow-map.zh-CN.svg)

第一次打开软件，按这个顺序逛最容易上手：

1. **先看现成例子（研究结果 → 总面积研究）**：点任意一行右侧的**查看布局与指标**，鼠标拖动旋转 3D 头模，直观感受贴片位置和三项得分。
2. **动手搜一套自己的布局（布局 → 区域设计）**：选 `2` 个区域（比如左右耳周 `AL + AR`）、`8` 颗电极、半径 `35 mm`，点**开始搜索**；想针对特定任务（如视觉 SSVEP、运动想象、前额专注），展开下方的**认知范式预设**一键切换；还可以拉到页面底部做多参数扫描，或切换成其他头模搜索（[详情](user-manual.zh-CN.md#在其他头模上搜索design)）。
3. **试试导入坐标、换头型或删电极（布局 → 坐标导入 / 电极编辑）**：
   - 传一份 10-05 电极名表就能评分，或者在页面下方拉动头围/头长宽指数滑块（或上传正侧面照片点 7 个点）看布局如何贴合不同头型，并在 3 个相近头模上打分。
   - 在任意布局页点**编辑电极**，取消勾选某颗电极立刻看掉多少分。
4. **左右比高下、测稳健性与看波形（分析）**：
   - **方案对比**：把两套方案放左右两边，对照参考线 `τ` 看优劣并导出报告。
   - **稳健性研究**：批量测试多随机种子、戴帽偏移或跨 11 个头模，也可直接用浏览器里的**成人 S/M/L 顶针公差面板**算硬件行程，或在 macOS 上用本机 MRI 构建个人头模（[详情](user-manual.zh-CN.md#由-mri-构建个人头模robustness)）。
   - **信号仿真 / 通道子集**：选一个脑区点播放看 3D 电位动画；在**通道子集**页点**载入示例协方差摘要**，无需真实录音就能体验通道优选曲线。
5. **打包分享（工作区 → 研究项目 / 交付包）**：把满意的结果存进项目（保存在 `<工作区>/projects/`，无需密码），点**下载项目交付包**得到单个 `.json`，对方打开 `eeglayout.org/deliveries` 就能离线查看 3D 头模和波形。

右上角可随时切换中英文。拖动参考线 `τ`（以全头 64 导为 `100%`，预设轻便穿戴 `35%`、靶向脑区 `60%`、全脑高密 `85%`）只会刷新对照状态，不会重新计算。

## 开发与部署

开发环境与启动方式见[源码安装说明](source-installation.zh-CN.md)，计算自检见[安装手册](installation.zh-CN.md)。

## 版权与第三方材料

本项目免费开源。原创代码和文档采用 [GNU 通用公共许可证第 3 版（GPL-3.0-only）](../LICENSE)。第三方软件和数据沿用各自许可：Ernie 头模及派生数据来自 [SimNIBS 示例数据集 v4.1](https://github.com/simnibs/example-dataset/releases/tag/v4.1)（© SimNIBS developers 2024），遵循 [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)（非商业使用并保留署名）。

## 致谢

- David Degras-Valabregue, PhD
- Yi Wang, PhD
- Xi(Chase) Jiang, PhD
