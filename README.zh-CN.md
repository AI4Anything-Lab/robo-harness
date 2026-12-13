# Robo Harness

**六个运动目标都到了，机械臂为什么还会抓空？**

**[下载免安装双路回放](docs/assets/stack-1203.zip?raw=true)** · [看 10 秒录像](docs/assets/robo-stack-1203.mp4) · [改一份策略试试](docs/offline-lab.md#compare-your-own-policies)

解压后用桌面浏览器打开 `stack-1203.html`，画面会停在仿真时间 4.40 秒。看两边红色方块的位置，点动作检查对应代码。回放来自两次已录制的仿真，无需安装 Python、模拟器或配置 API Key。

Robo 是 AI4Anything-Lab 基于 Mistral Vibe 开发的开源机器人智能体运行框架。当前预览版面向 Apple Silicon Mac 上的 MuJoCo / Robosuite Panda 仿真。想先试一下，可以直接用已保存的策略，**无需 API Key**。

[English](README.md) · [自主任务录像](https://ai4anything-lab.github.io/robo-showcase/) · [接入视觉模型](docs/getting-started.md) · [实验记录](docs/release/evidence.md)

[![Stack 仿真回放，画面、动作和对应的策略源码同步高亮](docs/assets/robo-stack.gif)](docs/offline-lab.md)

## 先让机械臂叠一次积木

安装 Git 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。已有包含本文的源码时，从第三行开始。旧标签 `robo-v0.1.2` 尚未提供这些离线命令。

```sh
git clone https://github.com/AI4Anything-Lab/robo-harness.git
cd robo-harness
uv sync --locked --extra simulator --no-dev
uv run --no-sync robo demo stack --open
```

Robo 会启动一个新仿真，用种子 1202 执行当时模型写下的两段策略，最后打开本地报告。点第 7 个动作，就能看到放置瞬间和第二段策略对应的代码。往下看，可以分开确认积木是否稳定、停止是否收到回应、租约是否释放。

想看抓取和分拣，可以把 `stack` 换成 `lift` 或 `pickplace`。遇到安装问题，先试 `uv run --no-sync robo doctor`。运行产物默认保存在 `robo-runs/`，完整报告内含源码和相机画面，分享前请检查。

## 在本机复现抓空

[看 10 秒并排录像](docs/assets/robo-stack-1203.mp4)。换到 1203 的布局后，原策略沿用模型在 1202 里选的坐标，夹爪抓了个空。手写示例从 RGB-D 点云估计两块积木的顶面，再计算抓取和放置位置。两套策略都到达了六个运动目标，只有后一套通过了堆叠验收。

```sh
uv run --no-sync robo compare stack --seeds 1202 1203 \
  --candidate examples/robo/stack-rgbd.py.txt --open
```

每组都会核对起始相机画面、深度、标定、关节和夹爪读数。1202 两边都通过。把 1204 加进去，还能复现一次下降动作未到位。完整的 [12 组记录](docs/assets/stack-comparison.json) 包括未完成验收的样本。小样本结果只描述这些布局。

在对照表中选择 **Replay pair** 可以查看双路画面。复制[示例策略](examples/robo/stack-rgbd.py.txt) 后可用 `--baseline` 指定原版，`--candidate` 指定修改版。将生成的 `comparison.md` 检查后贴到 PR，其他人就能看到每组结果和复现命令。[实验说明](docs/offline-lab.md) · [贡献指南](CONTRIBUTING.md)

**[第一个贡献任务 · 让 1225 堆稳](docs/offline-lab.md#first-challenge)**。两个示例都能抓起红色积木，最后都没通过独立验收。可以先提交失败发生的时间和原因，再尝试改动策略。[查看 24 组对照数据](docs/assets/stack-clearance.json)

## 一条命令跑九次仿真

[![九次仿真及其中一次抓空的相机画面和独立验收结果](docs/assets/robo-variation.png)](docs/assets/robo-variation.zip?raw=true)

**[下载免安装评测报告](docs/assets/robo-variation.zip?raw=true)**，解压后打开 `robo-variation.html`。选 **Failed** 查看两次堆叠失败，也可以点缩略图逐帧检查。每个场景用同一份已保存策略跑三个布局，抓取通过 3 次，堆叠通过 1 次，分拣通过 3 次。

```sh
uv run --no-sync robo bench variation --open
uv run --no-sync robo bench variation --policy stack=examples/robo/stack-axis.py.txt --open
```

第一条在本次记录中因两次未通过验收返回 1。第二条只替换堆叠策略，使用[根据积木相对位置调整夹爪方向的手写示例](examples/robo/stack-axis.py.txt)。两条命令都不调用模型。报告会保留失败、报错和未运行的样本。提交 PR 时可附上检查过的 `bench.md`，CI 可以读取 `junit.xml`。[评测说明](docs/offline-lab.md#run-a-suite) · [参考项目](docs/robotics-references.md)

这次更换示例后，九次初始观测与原运行一致，九次均通过。这些堆叠布局参与过开发。另有 [18 组配对记录](docs/assets/stack-axis.json)，其中 12 组是固定代码后追加的布局。结果仅代表所列仿真。

## 让模型现场写策略

按照[首次运行指南](docs/getting-started.md)配置视觉模型和仿真服务，再启动交互界面。模型服务可能收费。

```sh
VIBE_HOME="$HOME/.robo" uv run --no-sync robo --legacy-harness --workdir .
```

使用 Lift 配置时，可以输入下面的任务。

> 连接仿真 Panda，申请租约并启用控制。根据 RGB-D 观测抓取并抬起红色方块，独立验证 lift_object。最后停止，确认收到停止 ACK，解除武装并释放租约。分别汇报任务验收和设备收尾结果。

当前演示仅覆盖仿真。H1 几何能力库保持冻结，候选策略需要人工评审，不会自动替换基线。请勿据此判断真实硬件安全性。

[Apache-2.0](LICENSE) · [上游与素材来源](NOTICE.md) · [安全说明](SECURITY.md)
