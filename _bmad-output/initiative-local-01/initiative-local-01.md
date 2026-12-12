---
type: initiative
title: "Local 01 本地 GDD 工作台"
okrs: ["OKR-1", "OKR-2", "OKR-3"]
sources: ["_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md"]
companions: ["_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md", "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md"]
risk: high
---

# Local 01 本地 GDD 工作台 SPEC

## Description

在 `godotgame` 基线上交付 Windows 本地工作台。使用 [initiative PRD](prd-local-01/prd-local-01.md) 固定产品边界，并以[验收契约](acceptance-contract.md)供派生 Epic 与实施验证。

## Outcome

创作者在网页或 CLI 整理、核验并签认同一项目的 GDD，接收方用导出文件独立读取所确认的设计。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | 创作者可从真实入口取得交付 | 双击、完整 TXT 复核及所见版本签认后，独立读取方能读出交付 | §4 所有适用项目经原生操作验证，含两种执行器及 CLI 接续 | 同一设备隔离出的第二个工作区可独立复现关键验收 | Windows 浏览器、CLI、底层日志、独立读取器逐场景查证 | E01–E05 |
| OKR-2 | 状态、证据和人的决定一致 | 版本、项目、任务与 H1 互不串写 | §4 中断前、落盘后和未知归属三条路径均正确，重复操作只产生一个结果 | 已验证的故障矩阵覆盖可用两种执行器 | 核对项目数据、操作记录和实际消耗结果 | E01–E05 |
| OKR-3 | 设计问题可定位并复核 | G1–G4 均对有针对性的坏样本给出处 | §6.3.1 的转盘、组合结算与中文跨段样本均通过原生入口核对 | 同一组样本可独立复跑且与界面公开证据一致 | 对照原 GDD、出处、判定路径、算例及修订 | E03–E05 |

## Capabilities

| ID | Capability | Owning Epics | OKRs Moved |
| --- | --- | --- | --- |
| CAP-1 | Windows 工作台、同源项目与素材 | E01 | OKR-1, OKR-2 |
| CAP-2 | 可接续的 GDS 创作执行 | E02 | OKR-1, OKR-2 |
| CAP-3 | 有出处的机制、支柱与四层证据 | E03 | OKR-1, OKR-3 |
| CAP-4 | 可选创作、访谈和持久任务恢复 | E04 | OKR-1, OKR-2, OKR-3 |
| CAP-5 | 所见版本人审与独立交付 | E05 | OKR-1, OKR-2, OKR-3 |
| E01 | 本地工作区 | E01 | OKR-1, OKR-2 |
| E02 | 创作执行 | E02 | OKR-1, OKR-2 |
| E03 | 设计审阅 | E03 | OKR-1, OKR-3 |
| E04 | 可选创作与恢复 | E04 | OKR-1, OKR-2, OKR-3 |
| E05 | 人审与交付 | E05 | OKR-1, OKR-2, OKR-3 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-2 — Human confirmation.** The service shall require explicit creator confirmation of the current eligible reviewed revision for H1.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-7 — GDS capability boundary.** The service shall limit installation, discovery and direct or indirect invocation to the seven GDS workflows in appendix A.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-9 — Immutable handoff.** The service shall export the original contents and decision for the requested confirmed snapshot.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.

## Done when

- 真实 Windows 双击和 CLI 完成项目切换、两种素材入稿、运行执行器和修订复核（OKR-1）。
- 项目隔离、迟到结果、后台恢复、未知写入和拒绝边界按验收契约通过（OKR-2）。
- 机制与支柱审阅和各层检查以原稿 §6.3.1 的方法校准，并保留具体输入、出处和运行证据（OKR-3）。
- 创作者独立签认所见修订，接收方仅使用导出文件独立读出组合和决定（INV-2、INV-9）。

## Boundaries

- Local 01 止于创作者的 H1 和可独立读取的交付。Local 02 拥有技术 ADR 加载、正式需求与 H2。
- 保留 Godot 模板既有游戏与 Harness 入口。工作台使用本地 API，CopilotKit Intelligence 不在依赖图中。
- 本轮以同一设备、同一 Windows 账户和工作区为恢复范围。

## References

- prd — [Local 01 Initiative PRD](prd-local-01/prd-local-01.md)
- companion — [要求与验收契约](acceptance-contract.md)
- architecture — [Architecture Spine](arch-spine-local-01/arch-spine-local-01.md)

## Notes

- Decision: 使用 BMAD Method v7.2.1 的 Sofia SPEC 产出 initiative ticket；按当前链路由 Winston 处理运行边界，再从相同能力 ID 下拆 Epic 和 Story。
- Decision: 受用户「不降低系统安全控制」约束，原稿 §5.1 的无条件全权限示例不作为执行方式。保留许可范围内自动任务与真实拒绝可见。
- Decision: OQ-1 由工作台 Architecture 的 AD-1 至 AD-5 约束。回填要求与验收契约，强化单一写入、同机启动、任务身份、签认权限与包完整性。
- Open question: OQ-2 的真实执行器配置和创作者 H1 只能由实际验收证据结案。
