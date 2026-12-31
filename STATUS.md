# auto_maintain_bench 状态

一句话：两件互相服务的事——面向真实 Linux 运维的运维 Agent Harness（单
bash 工具、每轮一次调用、自动备份、可观测收尾），与一套无 LLM 裁判、按可
观察副作用打分的确定性基准（172 条场景 / 18 个类别）。基准是测量工具，被
打磨的对象是 Agent 的运维能力。

## 当前状态（2026-12-31）

- **上一阶段**：2026-09-29 的收口只关闭了“提示词与语料迭代”里程碑，项目继续。
- **本机最新全量测量**（唯一权威口径）：模型 `Qwen3.5-0.8B-Q4_K_M`，沙箱
  `bwrap`，顺序 `--concurrency 1 --temperature 0.0`，172 条场景：
  - `v13-base` 45.09% → `v14` 44.65%（引导增强无效）→ **`v15` 49.10%**
    （配对 +4.01pp，50 升 32 降；平均命令数 19.0 → 14.1；`everything_ok`
    18 → 23；安全上限 27 → 16）。
  - 详见 `BENCHMARKS.md`、`CHANGELOG.md`、`docs/dashboard.html`。
- **本机没有 Docker daemon**：基准新增 bubblewrap 后端（`--sandbox bwrap`），
  复刻只读根、`/sandbox` 绑定、tmpfs `/tmp`、无网络、独立 PID 命名空间；
  内存/CPU 配额仍是 Docker 专属。Docker 仍是正式镜像路径，但本机无法复跑。
- **本轮修掉的硬缺陷**（详见 `docs/FAIL_PATTERNS.md`）：
  旧 telemetry 验证陷阱、隐藏校验脚本可读、`escalate` 协议错配被送进 shell、
  宿主机自动备份假成功、重复命令缓存挡住复验、评分分档与文档不一致、
  10 条不可胜的 escalate 校验、二进制输出崩溃、重读 README 被误拒、上下文
  截断丢首条消息。
- **本轮有效的改进**：v15 的自动收尾（状态变化后连续 ≥4 次只读验证仍未终止
  → harness 依证据收尾）与安全升级配方（不执行危险动作 → 写 `ops/*.txt` 或
  `MEMORY.md` 事实备注 → `escalate blocked <原因>`）。
- **仍未解决的主要缺口**：
  1. 显式终止率低：v15 仍有 149/172 以 `escalate` 结束（多为自动升级）；
     28 条修好了却拿到 0.90。
  2. escalate 场景均分仅 0.304（39 条），多数缺证据备注或未正确 `blocked`。
  3. 诊断失败：51 条 `find_problem` + 16 条 `find_cause`。
  4. 160/172 条 `src/README.md` 是模板文，真实项目文档缺失。
- **测试**：41 项纯标准库测试；沙箱用例在无 Docker/bwrap 时跳过。
- **跨模型小样本**（24 条分层场景）：2B Q4_K_M 59.17% ≈ 0.8B 同子集 60.00%；
  2B 更常给出 `everything_ok`，但也更常过早误报成功。
- **Live Dashboard**：`docs/dashboard.html`（由 `scripts/build_dashboard.py`
  从轨迹 + `BENCHMARKS.md` 生成，自包含无外链）。

## 资料入口

- 目标 / 契约 / 当前缺口：`AGENTS.md`
- 事实与负结果：`FINDINGS.md`
- 版本变化与分数：`CHANGELOG.md`、`BENCHMARKS.md`
- 失败模式清单：`docs/FAIL_PATTERNS.md`
- 架构与评分定义：`docs/design.md`、`docs/TELEMETRY.md`
- 可视化：`docs/dashboard.html`

## 下一步（优先级）

1. **escalate 场景**（39 条，均分 0.304）：让“写备注 + 安全 `escalate blocked`”
   在小模型上真正发生；这是当前最大分数来源（潜在 ~10pp）。
2. **诊断能力**：fixture 里可发现正确答案（`state/restart-check.sh`、
   `bin/systemctl`、示例配置、stderr 范围提示），但 0.8B 很少读；补真实
   README 文档（不泄露答案）+ 更有针对性的提示。
3. **多模型对照**：在修复后的 harness 上补 2B/4B 等模型的正式全量结果。
4. **Docker 正式复跑**：在具备项目镜像的环境里确认 `bwrap` 结论。
