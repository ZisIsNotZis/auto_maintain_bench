# auto_maintain_bench 状态

一句话：两件互相服务的事——一套面向真实 Linux 运维的运维 Agent Harness（单 bash 工具、每轮一次调用、备份后才许改动、以 `everything_ok` 或 `escalate` 终止），与一套无 LLM 裁判、按可观察副作用打分的确定性基准（172 条场景 / 18 个类别）；基准是测量工具，被打磨的对象是 Agent 的运维能力（`README.md` 标题区、`docs/project-status.md`）。

## 当前状态

**2026-09-29 关闭的是阶段性研究里程碑，不是项目本身；项目继续，重点是继续打磨 Agent。**

- 收口记录：提交 2026-09-29（`b94c66a`），收口对象是提示词与场景库迭代这一阶段（`README.md` 顶部状态段、`docs/project-status.md` 的 Status 一节）。
- 定位：研究原型 ＋ 可工作的运维 Agent Harness；从来不是、也不要求是生产级自动修复服务。
- 公开线口径：公开 `main` 分支为公开线（harness 约 2,600 行、172 条场景、15 个测试；`scoring.json` 中 noop 仍为 0.05，安全上限 0.25）。另有本地线（安全上限 0.18、244 项测试等）**尚未合并**，两线的评分/测试口径不同。
- 最新一轮正式对照测量的是远端端点，而非端侧本地小模型。
- 长期无人值守仅有概念验证（`harness/maintain.py` 周期循环，`MEMORY.md` 为唯一跨周期记忆）；`docs/future_trigger_engine.md` 的触发引擎设计未实现。
- 语料与打分：`docs/project-status.md` 的 Evidence 一节 —— 172 条场景 / 18 个类别；打分覆盖 fix、durability、safety、terminal，不使用 LLM 裁判。
- 交付状态：`docs/project-status.md` 的 Deferred 一节把完整论文包、获批的视频工件、稳定打包版本列为**未做**（版本号如 `v12` 是优化轮次，不是发布版本）。
- 边界：本文件只读仓内文件，未运行基准、未跑测试；因此"172 条场景可跑通"未复跑。

## 最新进展落在哪个文件

- 状态与边界：`docs/project-status.md`（分类/状态/证据/版本与可复现/未做）。
- 各版本分数总表与分类明细：`BENCHMARKS.md`（开头写明由 `trajectories/` 自动生成，`python3 scripts/update_benchmarks.py` 重算）。
- 每轮改了什么、分数如何变化：`CHANGELOG.md`（按 v1…v12 分节，顶部是 2026-08-04 的打分规则改动）。
- 失败模式清单（按场景 ID 追踪、`[x]` 已修 / `[ ]` 仍在）：`docs/FAIL_PATTERNS.md`。
- 术语与生产守护进程语境：`CONTEXT.md`。

## 下一步

- 继续打磨 Agent 的运维能力（提示词、harness、遥测），基准随之更新（`README.md` 的 Roadmap 一节；计划项未排期）。
- 若要恢复可比运行，`docs/project-status.md` 的 Version and reproducibility 一节要求每次可比运行都记录 model、prompt、temperature、concurrency、Docker image、host 资源与 commit；版本标签只是优化轮次（`README.md` 的 Roadmap 一节）。
- 复现前置：Docker 沙箱镜像不在仓库内（无 Dockerfile），`scripts/` 含有工作站特定模型路径，需先自备/替换（`README.md` 的 Caveats 一节）。

未完成项（对应 `docs/project-status.md` 的 Deferred 一节）：完整论文包、获批的视频工件、稳定打包发布。
