# Robo Harness

**两个机械臂都到达了六个运动目标，为什么只有一个抓起了积木？**

Robo 是一个开源机器人智能体运行框架。用 MuJoCo 执行策略，逐帧追溯到 Python 源码，再由独立验收器判断任务是否完成。你可以重跑模型写下的策略、改一行代码做对照，或接入视觉模型生成新策略。

**[打开 3D 堆叠实验室](https://ai4anything-lab.github.io/robo-showcase/lab/#lang=zh&mode=both)** · [下载离线版](https://ai4anything-lab.github.io/robo-showcase/lab/robo-lab.zip) · [English](README.md) · [参与贡献](CONTRIBUTING.md)

[![同一初始布局的两次 Panda 仿真。左侧抓空，右侧抓起了红色积木。点击打开 3D 回放。](docs/assets/robo-lab.gif)](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=1203&f=88&mode=both&lang=zh)

画面停在 **4.40 秒**。A 沿用上一布局的固定坐标，B 从深度数据估算两块积木的位置。拖动旋转视角，切到「俯视」看夹指位置，或点击动作对应的源码。网页回放的是已记录的仿真，无需安装、注册或配置 API Key。

已经克隆了仓库？运行 **`./robo lab --open`** 即可离线查看全部六组回放，只需 `unzip` 和浏览器。

[试 35 组释放参数](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=zh&panel=tune) · [找出离群点](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=zh&panel=cloud) · [查 1,700 次评测](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=zh&panel=scores&layout=2297&policy=selected) · [自主任务录像](https://ai4anything-lab.github.io/robo-showcase/) · [接入视觉模型](docs/getting-started.md#2-configure-a-vision-model-and-simulator)

## 在本机复现抓空

当前源码预览版面向 Apple Silicon Mac。先装 Git 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。已在新版仓库目录里时，从第三行开始。

```sh
git clone --depth 1 https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
./robo compare stack --seeds 1203 --candidate examples/robo/stack-rgbd.py.txt --orbit --open
```

首次运行会在独立的 `.venv-robo` 中安装 Python 3.12 仿真依赖，本次 Mac 环境约占 1 GB。Robo 会重新运行两次仿真，核对初始观测，在完成后打开 3D 对照页。[下载缓慢时的处理方法](docs/getting-started.md#slow-package-downloads) · [离线指南](docs/offline-lab.md)

| 命令 | 可以看到什么 |
|---|---|
| `scripts/macos/build.sh` | [安装 Robo.app](docs/live.md#mac-app)，适用于 Apple Silicon 和 macOS 14 及以上版本。在对话框里选择积木堆叠或四件分拣，预览动作并查看验收结果。内置仿真环境，支持 3D 点选、本机听写和 GPT-6.3 Astra 图像规划 |
| `scripts/macos/Release.command` | [一键生成 Mac 候选包](docs/release/mac.md)，自动测试、解压试运行并输出校验值 |
| `./robo live --scene PickPlaceAll --seed 2702 --open` | [四件分拣](docs/live.md#four-item-sorting)，运行中改序、逐件验收、回放和固定种子评测 |
| `./robo live --open` | [实时操控仿真机械臂](docs/live.md)。点方块预览悬停，输入「把红块叠到绿块上」，按 Esc 接管，关闭页面保存回放。语音可选 |
| `./robo demo stack --open` | 在第 7 个动作查看放置目标和模型当时写的代码 |
| `./robo demo lift --open` | 从点云到抓取的过程 |
| `./robo demo pickplace --viewer` | 机械臂把易拉罐放到指定料箱 |
| `./robo bench smoke --no-video` | 不调用模型，验证三个任务 |
| `./robo doctor --json` | 依赖版本和归档策略完整性 |

运行产物默认保存在 `robo-runs/`。完整 HTML 包含策略源码和相机采样，分享前请检查。只需要摘要时使用 `./robo report RUN_DIR --summary-only --out summary.html`。

## 能比 134 个周期更快吗？

[选一个高度和等待步数](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=zh&panel=tune)，查看它与基线的回放，或者点「对比代码」从源码跳到对应动作。布局 2025 上有四组参数并列最快，都是 134 个控制周期。**29 毫米、等 4 步**刚好达到连续稳定 20 个周期的要求。在本机重新跑这一对仿真只需一条命令。

```sh
./robo compare stack --seeds 2025 --release-mm 29 --settle-steps 4 --orbit --open
```

在 100 个新布局上，这组参数和两条旧策略都通过了 99 次。它们在布局 2297 上都没动。[切换过滤前后的深度采样](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=zh&panel=cloud)，可以看到一个孤立点把红块在 Y 轴上的跨度拉到了 90.28 毫米。去掉它后跨度为 42.32 毫米，[机械臂完成了堆叠](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2297&mode=both&lang=zh&f=90)。

[过滤策略](examples/robo/stack-trim.py.txt)参考了 2297 的失败记录。随后在 2300 至 2399 的新布局上，过滤前后都通过了 100 次。[实验数据与复现方法](docs/release-lab.md) · [从一对仿真开始贡献](docs/release-lab.md#first-contribution)

<details>
<summary><strong>前期实验 · 降低 6 毫米改变了什么</strong></summary>

在[布局 2025](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&f=117&lang=zh) 中，红块松开后会晃动。独立验收要求连续稳定 20 个周期。把释放目标降低 6 毫米后，连续稳定周期从 14 增至 25，这一次总控制周期增加了 2 个。

[对比改动的代码](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=zh&panel=changes)，点 B 第 68 行旁的 **5.25 秒**，按播放查看松开夹爪后两块积木的状态。

| 手写堆叠策略 | 通过次数（共 100 次） | 验收失败 | 动作中止 |
|---|---:|---:|---:|
| [RGB-D 基线](examples/robo/stack-rgbd.py.txt) | 78 | 15 | 7 |
| 仅改变夹爪方向 | 83 | 17 | 0 |
| 仅增加两个稳定周期 | 92 | 1 | 7 |
| [两项合用](examples/robo/stack-axis.py.txt) | 99 | 1 | 0 |
| [两项合用并降低释放高度](examples/robo/stack-gentle.py.txt) | 100 | 0 | 0 |

上表使用固定布局 2000 至 2099。低位释放策略参考过 2025。在随后测试的 2100 至 2199 上，**最后两种策略都通过了 100 次**，低位释放平均多用 0.83 个控制周期。这 700 次仿真只评估同一工位上的已保存策略，全程使用 RGB-D，关闭 H1，未调用模型。

**[第一次贡献 · 能否用更少的控制周期完成任务？](docs/stack100.md#first-contribution)** 可以从一对仿真开始，也可以跑完整评测。[逐项数据](docs/assets/stack100.json) · [复现方法](docs/stack100.md) · [参考项目](docs/robotics-references.md)

```sh
./robo bench stack100 --policy stack=examples/robo/stack-gentle.py.txt --no-video --open
```

</details>

<details>
<summary><strong>早期实验和免安装报告</strong></summary>

[![九次仿真及其中一次抓空的相机画面和独立验收结果](docs/assets/robo-variation.png)](docs/assets/robo-variation.zip?raw=true)

[下载九次仿真报告](docs/assets/robo-variation.zip?raw=true)，解压后打开 `robo-variation.html`，选择 **Failed** 查看两次堆叠失败。三个场景各跑三次，归档策略通过 7 次，只替换堆叠策略后通过 9 次。这些布局参与过开发。

```sh
./robo bench variation --open
./robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

第一条在本次记录中返回 1。[12 组对照](docs/assets/stack-comparison.json) · [18 组配对记录](docs/assets/stack-axis.json) · [固定相机回放](docs/assets/stack-1203.zip?raw=true) · [10 秒录像](docs/assets/robo-stack-1203.mp4)

</details>

## 让模型现场写策略

按照[首次运行指南](docs/getting-started.md)配置视觉模型和仿真服务，再启动交互界面。模型服务可能收费。

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

使用 Lift 配置时，可以输入下面的任务。

> 连接仿真 Panda，申请租约并启用控制。根据 RGB-D 观测抓取并抬起红色方块，独立验证 lift_object。最后停止，确认收到停止 ACK，解除武装并释放租约。分别汇报任务验收和设备收尾结果。

当前演示仅覆盖仿真。H1 几何能力库保持冻结，候选策略需要人工评审，不会自动替换基线。请勿据此判断真实硬件安全性。

[Apache-2.0](LICENSE) · [上游与素材来源](NOTICE.md) · [安全说明](SECURITY.md)
