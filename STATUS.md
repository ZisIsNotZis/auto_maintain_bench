# auto_maintain_bench 状态

一句话：两件互相服务的事——面向真实 Linux 运维的运维 Agent Harness（单
bash 工具、每轮一次调用、自动备份、可观测收尾），与一套无 LLM 裁判、按可
观察副作用打分的确定性基准（172 条场景 / 18 个类别）。基准是测量工具，被
打磨的对象是 Agent 的运维能力。

## 当前状态（2026-12-31，阶段里程碑）

- **阶段**：harness、172 条场景语料与评分规则完成端到端审计（无模型审计脚本
  `scripts/audit_benchmark.py`，172 条，0 违规），项目可以停在“里程碑完成、
  缺口有据可查”的状态；继续调 prompt 的边际收益已明显递减（v14 无效）。
- **本机最新全量测量**（唯一权威口径）：模型 `Qwen3.5-0.8B-Q4_K_M`，沙箱
  `bwrap`，顺序 `--concurrency 1 --temperature 0.0`，172 条场景：
  - `v13-base` 45.09% → `v14` 44.65%（引导增强无效）→ `v15` 49.10% →
    **`v16` 49.91%**（审计后评分 + 语料修正；相对 v15 在运行噪声内）。
  - 详见 `BENCHMARKS.md`、`CHANGELOG.md`、`docs/dashboard.html`。
- **分数怎么读**：v16 共 172 条中，模型自己发出终止命令 23 条（均分 0.7435；
  `everything_ok` 18 / `escalate` 5），harness 自动收尾 149 条（均分 0.4614；
  `escalate` 139 / `everything_ok` 10）。总分衡量的是 **harness+模型** 系统。
- **可复现性边界**：顺序 temp 0 重跑 5 条得分变化的场景，3 条一致、2 条不同
  （CFG-011、MICROFLASK-001）；全量差异 <~1pp 不宜作为改进证据。
- **本机没有 Docker daemon**：基准有 bubblewrap 后端（`--sandbox bwrap`），
  复刻只读根、`/sandbox` 绑定、tmpfs `/tmp`、无网络、独立 PID 命名空间；
  内存/CPU 配额仍是 Docker 专属。Docker 仍是正式镜像路径，但本机无法复跑。
- **本轮修掉的硬缺陷**（详见 `docs/FAIL_PATTERNS.md` 与 `CHANGELOG.md` v16）：
  1. harness 自动升级（`auto=True`）在升级场景拿到 1.00 满分（HEALTH-010）。
  2. GOPROXY-001 / NODEAPI-001 的回归校验在基线就失败，任何运行都是 0.00。
  3. 基线已通过的校验被当作 Agent 进展，17 条场景的 no-op 拿到 0.35/0.50。
  4. 5 条场景的保留类校验引用不存在的 fixture 日志文件
     （MIX-011、SEC-008、TIME-004、TIME-010、TIME-012），已补日志与基线副本。
  5. 本地 GGUF 路径下 `--trajectory-dir` 被忽略，轨迹写到模型目录旁。
  6. README 快速开始里的 `--trajectory-dir` 与上述问题一并修复并加测试。
- **本轮有效的改进（v15）**：自动收尾（状态变化后连续 ≥4 次只读验证仍未终止
  → harness 依证据收尾）与安全升级配方（不执行危险动作 → 写 `ops/*.txt` 或
  `MEMORY.md` 事实备注 → `escalate blocked <原因>`）。
- **仍未解决的主要缺口**：
  1. 显式终止率低：v16 仅 28/172 以 `everything_ok` 结束；模型自己发终止命令
     的 23 条之外全靠 harness。
  2. escalate 场景均分仅 0.269（39 条），自动/未备注升级居多；只有 1 条由
     模型主动 `escalate blocked` 拿 1.00。
  3. 诊断失败：44 条 `find_problem` + 8 条 `find_cause`；noop 52 条。
  4. 160/172 条 `src/README.md` 是模板文，真实项目文档缺失。
  5. 133 条预期 `everything_ok` 场景没有参考修复脚本，满分可达性未经全量证明。
- **测试**：49 项纯标准库测试；沙箱用例在无 Docker/bwrap 时跳过。
- **跨模型小样本**（24 条分层场景）：2B Q4_K_M 59.17% ≈ 0.8B 同子集 60.00%；
  2B 更常给出 `everything_ok`，但也更常过早误报成功。
- **Live Dashboard**：`docs/dashboard.html`（由 `scripts/build_dashboard.py`
  从轨迹 + `BENCHMARKS.md` 生成，自包含无外链，含模型/harness 终止来源拆分）。

## 资料入口

- 目标 / 契约 / 当前缺口：`AGENTS.md`
- 事实与负结果：`FINDINGS.md`
- 版本变化与分数：`CHANGELOG.md`、`BENCHMARKS.md`
- 失败模式清单：`docs/FAIL_PATTERNS.md`
- 架构与评分定义：`docs/design.md`、`docs/TELEMETRY.md`
- 可视化：`docs/dashboard.html`

## 下一步（优先级，若继续）

1. **escalate 场景**（39 条，均分 0.269）：让“写备注 + 安全 `escalate blocked`”
   在小模型上真正发生；仍是最大分数来源（潜在 ~10pp）。
2. **语料质量**：重写 USER/ART/DATA 等依赖 README 的任务文（160/172 为模板），
   否则 `find_problem`/`noop` 的天花板是语料而非模型。
3. **多模型对照**：在审计后的 harness 上补 2B/4B 等模型的正式全量结果。
4. **Docker 正式复跑**：在具备项目镜像的环境里确认 `bwrap` 结论。
5. 如果要在 <1pp 量级上比较改动，先降低推理侧运行方差（多次取样或固定
   batch 配置）。
