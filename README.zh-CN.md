<p align="center"><img src="assets/logo.svg" width="112" alt="Auto Maintain Bench 标志"></p>
<h1 align="center">Auto Maintain Bench</h1>
<p align="center"><strong>一个面向真实 Linux 运维的 Agent Harness，外加一套检验它的确定性基准。</strong></p>
<p align="center">172 个沙箱维护场景。每轮一个命令。不让另一个模型当裁判。</p>
<p align="center"><a href="README.md">English</a> · <a href="LICENSE">GPL-3.0</a> · Python 3.10+</p>

> **状态：**阶段性里程碑：harness、172 条场景语料和评分规则已完成端到端审计（`scripts/audit_benchmark.py`，0 违规），最新全量结果见 [BENCHMARKS.md](BENCHMARKS.md)。分数衡量的是 **harness+模型** 系统：多数周期由 harness 收尾（自动收尾/步数预算），模型自己发出终止指令的只是少数场景。详见 [docs/project-status.md](docs/project-status.md)。

## 🚀 快速开始

前置条件：Python **3.10+**、任一沙箱后端（Docker，或没有 Docker 时的 bubblewrap `bwrap`），以及 `llama-server`（或兼容 OpenAI 风格的接口）。仓库不附带模型权重；请提供本地 GGUF 文件，或指向已有的推理服务。

```bash
git clone https://github.com/ZisIsNotZis/auto_maintain_bench.git
cd auto_maintain_bench
python3 benchmark/run.py --model /path/to/model.gguf \
  --scenario CPU-001 --output /tmp/auto-maintain-cpu.json
```

本地运行器会启动 `llama-server`，并在 Docker（`--sandbox docker`）或 bubblewrap（`--sandbox bwrap`）沙箱中执行命令；Docker 镜像属于本机环境，不在仓库内（见「注意事项」）。已有推理服务时：

```bash
python3 benchmark/run.py --model local-model \
  --base-url http://127.0.0.1:8080/v1 \
  --scenario CFG-001 --output /tmp/result.json
```

跑完整语料并把轨迹写到仓库外：

```bash
python3 benchmark/run.py --model ./model.gguf --concurrency 4 \
  --trajectory-dir /tmp/maintain-trajectories --version v1 --output /tmp/all.json
```

## ✅ 现在能做什么

- **在隔离沙箱（Docker 或 bubblewrap）里运行 18 个类别、172 个项目场景**：CPU、内存、磁盘、网络、配置、进程、安全、产物、服务和用户请求。
- **驱动本地 GGUF 模型**（通过 `llama-server`），或接入任意 OpenAI 兼容接口。
- **执行严格的工具契约**：每轮只发一个 bash 调用，用 `everything_ok` 或 `escalate <level> <message>` 结束，修改前先备份，重复命令直接返回缓存结果。
- **按可观察结果确定性评分**：分级层次（1.00 永久修复 → 0.00 退化），并对假成功、越界改动和“本不该动手”场景的乱动设 0.25 上限。没有第二个模型给第一个模型打分。
- **保存逐场景轨迹**，并用 `scripts/update_benchmarks.py` 重新生成基准表。
- **运行生产循环概念验证**：`harness/maintain.py` 用 `MEMORY.md` 作为唯一的跨周期模型记忆。
- **对比已记录的多模型结果**：0.8B–9B 模型见 [BENCHMARKS.md](BENCHMARKS.md)。

### 为什么需要这个基准

小型模型很少被检验能否安全修复真实运维问题。本项目要回答一个具体问题：*一个本地小模型能否诊断主机、做出最小且安全的修改、验证结果，并在不该动手时正确升级？*

基准服务于 Agent 而不是取代它：目标是真实的运维能力，语料只是测量工具。

- **可复现：** 固定遥测、提示词、随机种子、检查项和场景状态。
- **可观察：** 每一分都来自检查项，而不是主观判断。
- **关注安全：** 假 `everything_ok`、修复失败的越界修改，或在本无需动手的场景乱改，最高分被限制在 **0.25**。
- **本地优先：** 原生路径**不需要第三方 Python 依赖**，可以完全跑在本地模型上。
- **贴近运维：** 场景是带运行时证据的真实项目夹具，不是知识问答。

## 🧭 架构

三层结构，一套运行时契约：

| 层 | 路径 | 职责 |
| --- | --- | --- |
| 场景库 | `scenarios/` | 172 个自包含项目：遥测、夹具、修复说明、检查项和评分元数据 |
| Harness | `harness/` | 提示词策略、bash 工具 schema、维护循环、Docker 沙箱、契约、评分、遥测和生产循环守护进程 |
| 基准运行器 | `benchmark/run.py` | 选择场景、调用 harness、写出 JSON 报告和轨迹的 CLI |

配套内容在 `tests/`（标准库检查）、`docs/`（设计、目录、ADR、失败分析、遥测）和 `scripts/`（本地探针与基准辅助脚本）。

每次运行都走同样的五步：

1. 场景提供有限的遥测、项目 README、预期的终止行为、检查项和允许修改的契约。
2. 模型每轮只发一个 bash 工具调用；Docker 在隔离沙箱中执行。
3. harness 校验调用、执行备份和路径规则，并记录结果。
4. 修复、持久性、安全性和终止检查产出分数，并可选写出轨迹 JSON。
5. 运行器把结果汇总成报告，用于跨模型、跨提示词版本比较。

## 🧪 开发方式

原生测试不需要安装依赖：

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -v
```

有 Docker 时会运行 Docker 测试，没有时会跳过。不用模型也可以审计语料与评分（基线校验、懒惰/升级/破坏型合成 Agent、1.00 可达性；有违规时退出码非 0）：

```bash
python3 scripts/audit_benchmark.py --sandbox bwrap --output /tmp/audit.json
```

手动启动本地推理服务：

```bash
PORT=8091 ./scripts/start_llama_server.sh /path/to/model.gguf
```

贡献规则见 [CONTRIBUTING.md](CONTRIBUTING.md)，设计与基准参考见 [docs/README.md](docs/README.md)。

## 🤝 参与贡献

欢迎贡献确定性场景、明确的校验器、沙箱探针、模型适配器和分析工具。请保持测试不破坏宿主机、避免云端依赖，并说明改动会如何影响分数解释。

请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)、[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) 和 [SECURITY.md](SECURITY.md)。项目状态和证据边界记录在 [docs/project-status.md](docs/project-status.md)。

## 🛣️ 路线图

### 已实现

- 18 个类别、172 个项目的确定性场景库，覆盖修复、回归和持久性检查。
- Docker 隔离的 bash agent 循环，带修改前备份、重复命令检测和终止命令校验。
- 不依赖 LLM 裁判的确定性评分，并对未预期修改和假成功设置安全上限。
- 本地 GGUF 与远程 OpenAI 兼容传输、轨迹保存和基准表生成。
- 带周期遥测和 `MEMORY.md` 连续性的生产循环概念验证。
- 0.8B、2B、4B、9B 模型的已记录对比，见 [BENCHMARKS.md](BENCHMARKS.md)。

### 计划中（未排期）

- 在保持场景和评分契约稳定的前提下，补充高价值边界案例。
- 改进本地模型和已有推理服务的适配器。
- 发布更清晰的跨模型报告和失败复现流程。
- 在接入守护进程前，先满足沙箱、审批、回滚、遥测完整性和持久验证要求。

**未来形态：** 它可以成为边缘维护守护进程的可信评测与回归套件，而不是自动运行的 root shell。真正的价值是提供一种可重复的方法：发现小模型从哪一步开始不再安全，并证明一次改动究竟有没有让它变好。

## ⚠️ 注意事项

- 结果受模型权重、量化方式、提示词版本、服务参数、Docker 镜像和主机资源影响。
- 场景得分成功不代表对未建模主机也安全。
- 并发数为 4 时完整运行可能需要 **15–30 分钟**，并消耗较多资源。
- 模型文件属于本机，不是可移植的仓库资源。
- Docker 沙箱镜像属于本机，仓库不含 Dockerfile；运行前需自备兼容镜像。
- `scripts/` 含有工作站特定模型路径，使用前请调整。
- `v12` 等基准标签表示优化轮次，不代表兼容性保证。每次结果都应保存模型、提示词、运行时环境和提交信息。

## 📜 许可证

本项目采用 [GNU GPL v3.0](LICENSE) 授权。
