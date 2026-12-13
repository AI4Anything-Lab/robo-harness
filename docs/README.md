# Robo 文档

欢迎阅读 Robo 文档。基础安装与使用方式请查看[主 README](../README.md)。

## 文档目录

- [在线 3D 堆叠实验室](https://ai4anything-lab.github.io/robo-showcase/lab/#lang=zh&mode=both) · [下载离线版](assets/robo-lab.zip?raw=true) · 双路旋转、逐帧源码和独立验收。
- [释放参数和离群点](release-lab.md) · [在线选参数](https://ai4anything-lab.github.io/robo-showcase/lab/#seed=2025&mode=both&lang=zh&panel=tune)，从 35 个组合中找到最快通过的策略，复查 1,000 次后续评测。
- [Stack100](stack100.md) · 复现 700 次仿真，核对每个布局的稳定周期和运行代价。
- [免安装双路回放](assets/stack-1203.zip) · 解压后用浏览器打开 HTML，查看抓空和成功堆叠的差异。
- [本地仿真与策略对照](offline-lab.md) · 从改动一份策略到复现实验结果。
- **Architecture Decision Records** - Agent-facing architecture decisions in `adr/`; see [AGENTS.md](../AGENTS.md#architecture-decisions) for the routing table.
- **[ACP 配置](acp-setup.md)** - 在支持 Agent Client Protocol 的编辑器和 IDE 中使用 Robo。
- **[硬件 Harness 本地运行](robo-harness-local-runbook.md)** - 在 Mac 上运行模拟设备、CaP-X Bridge 和测试。
- **[硬件 Harness 黄金场景](robo-hardware-harness-golden-cases.md)** - 用真实任务描述设备接入、观察、修复和安全恢复。
- **[硬件 Harness 方案](robo-hardware-harness-plan.md)** - 架构、边界和分阶段实现方案。
- **[Proxy Setup](proxy-setup.md)** - Configure proxy and SSL certificate settings for corporate networks or firewalls.
