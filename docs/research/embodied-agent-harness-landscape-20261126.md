# Embodied agent harness：公开方向与 Robo 下一场景

调研日期：2026-11-26。只读调研；未下载仿真资产、未调用付费模型、未运行外部 benchmark、未改产品代码。证据来自当日可访问的官方项目页、官方文档及 GitHub 官方仓库 API。以下把“官方声明”“本地实现事实”和“接入建议”分开；网站 main / latest 是滚动版本，正式实验应另锁提交。

## 结论

当前值得跟进的方向，是把**高层规划／代码生成、低层动作技能、执行反馈与独立评测、可复用记忆、人工干预和数据记录**组合成完整系统。训练一个 VLA 模型、搭建模拟器和实现 agent harness 是三种不同工作。

对当前 Robo，唯一推荐的下一场景是：**原生四物体 PickPlace 分拣，并按自然语言指定顺序完成**。它比单罐搬运更有展示效果，也能检验目标选择、对象身份持续跟踪、长程任务进度和失败后续做。再下一技术台阶是 Door；想要明显更“fancy”的厨房画面，再用隔离后端探索 RoboCasa 单个复合任务。此排序是工程建议，不是公开 benchmark 的结论。

## 代表项目：它们究竟在做什么

| 项目 | 身份与一手证据 | 对 Robo 最值得借鉴的部分 |
|---|---|---|
| **RoboCasa365 + agentic leaderboard** | 厨房模拟器、任务／数据／评测体系。官方称 365 任务、2,500 厨房，其中 65 atomic 与 300 composite；2026-10-28 明确接受围绕不变 base policy 的 agentic harness。[官网](https://robocasa.ai/) [榜单规则](https://robocasa.ai/leaderboard.html#rc365-agentic) | 规划器 + 技能 policy + 记忆／重试／工具的组合；从抓取升级到开柜、开抽屉、操作电器和复合家务。对照必须固定 base policy、观测和协议。 |
| **LeRobot / LeLab** | 面向真实机器人的开源工程与学习工具链，提供统一 Robot 接口、数据格式、训练、评测、部署；不是一个固定的 LLM agent。[官方 README](https://github.com/huggingface/lerobot/blob/main/README.md) | Robot 选择与插件、连接／观测／动作标准化；遥操作→录制→回放→训练→部署。官方 README 链接的 [LeLab](https://github.com/huggingface/leLab) 提供浏览器中的校准、遥操作、录制、回放、训练，适合作为使用体感参考。 |
| **EmbodiedBench** | 明确针对 MLLM embodied agent 的评测框架，含统一视觉 agent pipeline。EB-ALFRED/EB-Habitat 重高层规划，EB-Navigation/EB-Manipulation 重低层动作与感知空间推理。[官网](https://embodiedbench.github.io/) | 不只报总体成功率；拆成基础任务、常识、复杂指令、空间、视觉、长程规划六类，并按感知／推理／规划错误复查失败。其 agent 生成结构化可执行动作计划，不等同于 Robo 的受限 Python 策略。 |
| **ManiSkill** | 基于 SAPIEN 的仿真／任务／学习平台，提供 Gymnasium 接口、CPU/GPU 仿真、批量渲染，面向 RL/IL 等训练工作流。[Quickstart](https://maniskill.readthedocs.io/en/latest/user_guide/getting_started/quickstart.html) | 标准 reset/step、明确 observation/control mode、可重现初态、轨迹录制及批量评测；不是现成自然语言 CLI。适合以后训练或大规模跑低层策略。 |
| **BEHAVIOR-1K / OmniGibson** | 1,000 长程日常家务任务及其模拟器，官方展示流体、布料、热状态和物体状态变化。[官网](https://behavior.stanford.edu/) | 从“位置正确”扩展到 inside/on-top/open/toggle 等任务状态与长程子目标。2026 evaluator 用 websocket 连接策略服务器，接收观测、返回动作，适合将执行后端独立于 Mac UI。[评测协议](https://behavior.stanford.edu/challenge/evaluation.html) |
| **Habitat 3.0** | 人与机器人共同生活／协作的模拟平台，支持键鼠或 VR 的 human-in-the-loop；官方任务包括 social navigation 和 social rearrangement。[官网](https://aihabitat.org/habitat3/) | 人工接管、人与机器人协同整理、移动和操作联动。比固定桌面机械臂跨越更大，适合较后阶段。 |
| **Code as Policies / OpenVLA / Octo** | CaP 是让 LLM 生成读取感知并调用动作 API 的程序方法；OpenVLA 是 7B VLA，Octo 是通用 diffusion policy。[CaP](https://code-as-policies.github.io/) [OpenVLA](https://openvla.github.io/) [Octo](https://octo-models.github.io/) | Robo 已接近 CaP 的代码策略方向。VLA／diffusion policy 可作为未来底层技能，但不是 harness 的替代品；OpenVLA 官网明确 Franka 演示使用 fine-tuned policy，不能理解成下载模型即可控制任何机器人。 |

LIBERO 也是常见语言条件操作基准，LeRobot 官方 README 已给出其 `lerobot-eval` 示例。本轮未完整获取 LIBERO 原始项目资料，故不进一步给出当前任务数量、平台支持或性能结论。

## 最贴近问题的新案例：HexaShell

截至本次抓取，RoboCasa leaderboard 有一个标为 agentic 的 **HexaShell** 条目。其[官方提交说明](https://github.com/robocasa-benchmark/leaderboard/blob/main/submissions_md/HexaShell-1.5_2026_10_31.md)列出：

- 规划器为 `gpt-6-astra`，通过兼容 Chat Completions 的服务流式调用；该次提交使用 `reasoning_effort=xhigh`、`max_tokens=8192`。
- 输入为左、右、腕部三个 512×512 RGB-D 视角、相机标定、机器人本体观测、任务指令与步数预算；用自身部件 segmentation 遮去机器人像素。
- harness 计算 IK，按 20 Hz 执行官方 12 维动作。
- 每任务固定技能笔记，测试时不更新；技能笔记来自其训练场景 seeds 0–9 的自运行，并在 10–19 检查。
- 环境成功或 horizon 耗尽后终止；不再请求模型，因此模型不在收到评分后继续动作。

这些是**提交者经官方提交页面披露的方法**，本轮没有运行其代码，也未独立复现。

尤其不能只引用榜单的 **85.6%**：同一说明明确写 **“Author-run results, pending official verification”**，且**不是官方 target50 协议**。它用 50 任务×30 次共 1,500 回合、pretrain50 厨房和 seeds 20–49；所有任务都有技能笔记，所以其 Composite-Unseen **不等于 agent 的 zero-shot**。官方 50×50 target50 评测尚未完成。该案例能支持“现在有人在做模型外的规划／控制／记忆 harness”，不能用于声称 Robo 应达到相同分数或比较模型强弱。

## 必须保留的产品／benchmark 区分

RoboCasa agentic 规则要求：

1. base policy 权重不变，记录模型、提交和许可证；
2. actor 只读 policy observations，不读 privileged simulator state；
3. **episode 中不给 actor ground-truth success signal**；
4. 披露跨 episode 记忆、公开代码和固定依赖；
5. 现有模型加现有 coding agent 的简单 steering，不自动构成 novel harness 贡献。

来源：[RoboCasa agentic submissions](https://robocasa.ai/leaderboard.html#rc365-agentic)。

**对 Robo 的推论：** 当前 CLI 策略调用 `verify("stack_objects")` 获得独立任务判定，对产品体验有价值；但若将仿真真值评分反馈给 actor，就不满足上述榜单的 episode 内限制。以后参加该协议时，需要将评分与 actor 隔离，不能直接复用产品 demo 分数。也不能把停止 ACK 或租约实现解释成真实硬件安全认证。

BEHAVIOR 2026 协议也明确限定 RGB、depth、proprioception，禁止 ground-truth segmentation、物体状态、目标真值位置、全场景点云、机器人全局位姿等 privileged inputs；允许 SLAM、LLM 查询及不同 policy 方法。其 websocket policy-server/evaluator 分离是可直接借鉴的接口形态。[官方规则与入口](https://behavior.stanford.edu/challenge/evaluation.html)

## 实际接口与平台条件

- **LeRobot**：官方 README 展示 `robot.connect()` → `robot.get_observation()` → `model.select_action(obs)` → `robot.send_action(action)`；数据格式同步保存 MP4／图像和 Parquet 状态动作；提供 `lerobot-record`、`lerobot-train`、`lerobot-eval`、`lerobot-rollout`。第三方包按 robot／teleoperator／camera 前缀发现。具体机器人和训练 policy 的平台需求仍需单独核对，不能把框架统一接口当成所有设备都已测试。[README](https://github.com/huggingface/lerobot/blob/main/README.md)
- **RoboCasa**：安装文档声称覆盖主流计算平台，但要求 robosuite 的 master 分支，厨房资产约 10GB。当前 Robo 使用稳定本地依赖，因此应在隔离环境验证，不能直接升级产品虚拟环境。[安装文档](https://robocasa.ai/docs/build/html/introduction/installation.html)
- **ManiSkill**：专门的 macOS 文档明确支持 CPU 仿真与标准渲染、尚不支持 GPU 仿真；需要 Vulkan/MoltenVK，重渲染和训练推荐 CUDA GPU。总安装页仍有“no support”旧文字，与其表格和专用 Mac 页矛盾，不能笼统断言 Mac 不可运行。[Mac 文档](https://maniskill.readthedocs.io/en/latest/user_guide/getting_started/macos_install.html) [总安装页](https://maniskill.readthedocs.io/en/latest/user_guide/getting_started/installation.html)
- **BEHAVIOR / OmniGibson**：本次安装页要求 Ubuntu 22.04+／Windows 10+、32GB+ RAM、NVIDIA RTX 2070+、8GB+ VRAM；不是已验证的 Mac 原生路线。可考虑 Mac 作为控制面、独立 NVIDIA 主机运行仿真。[安装文档](https://behavior.stanford.edu/getting_started/installation.html)

## Robo 三档场景建议

以下为基于当前接口的工程判断，不是已经完成的能力。

| 次序 | 场景与自然语言例子 | 价值与主要缺口 |
|---|---|---|
| **下一项** | 原生四物体 PickPlace：“先放罐头，再放牛奶，然后把剩下两件物品放进各自分区。” | 复用 MuJoCo 和已有抓放路径；需要稳定的多对象视觉身份、按对象观测与分阶段验证。原生任务是 milk/bread/cereal/can 各入固定 bin，不能把任意语言分箱冒充原生评分。 |
| 新技能台阶 | Door：“握住把手并打开门，确认已经打开后撤离。”或 NutAssemblyRound | Door 涉及抓把手、旋转与铰链约束；NutAssembly 涉及姿态与精确对孔。需要姿态动作、适合物体的感知和接触控制，不能仅加任务名。 |
| 明显更丰富的画面 | RoboCasa 单厨房：“打开柜门，取出物品并放到台面。”之后才是煮咖啡／整理厨房的多步任务 | 更自然的长程语义与视觉展示；要先核对具体任务清单、机器人／相机／动作适配和独立评分。资产与后端复杂度更大，适合隔离试点。例句是场景提案，不声称它们都是已选定的原生 task ID。 |

本地范围：当前 `SimulatorSettings.task` 仅接受 Lift、Stack、PickPlace；PickPlace pilot 接的是单罐 PickPlaceCan。当前移动接口是固定目标 XYZ，尚无目标姿态参数；感知以红／绿点云管线为主。这意味着“下一个任务”优先补多对象语义，比一次切换重型模拟器更容易形成可录像、可独立评分、可复查的产品闭环。[本地任务模型](../../vibe/hardware_sim/models.py) [PickPlace pilot](../robo-pickplace-pilot.md)

## 建议验收内容

对下一项四物体分拣，先固定一个场景和两条不同顺序的自然语言指令；同一个初态应选择不同的首个对象，并最终完成相同的原生 bin 目标。保存对象身份、每步目标、策略源码、回执、逐对象评分及视频；用户暂停后只继续未完成对象。先证明这一个组合任务，再考虑跨 seed 成功率或接入新模拟器。

本轮仅交付调研与建议，不启动该实验、不下载大资产、不升级依赖。
