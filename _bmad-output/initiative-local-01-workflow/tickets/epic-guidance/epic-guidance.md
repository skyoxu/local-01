---
type: epic
status: done
title: "E08 一个入口引导创作"
parent: initiative-local-01-workflow
covers: ["CAP-8","E08"]
okrs: ["OKR-4","OKR-5"]
invariants: ["INV-1","INV-3","INV-4","INV-7","INV-8","INV-10","INV-11","INV-12","INV-15","INV-18"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: ["epic-artifacts","epic-continuity"]
refined: true
risk: high
---

# E08 一个入口引导创作

## Description

主会话沿用已存输入、检查点和回执，带用户从讨论走到简报、GDD 与条件分支。每次采纳修订都为后续核验与选材保留明确版本。

## Outcome

创作者能在同一入口整理想法、选择输入并从中断的原问题继续创作。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-7 — GDS capability boundary.** The service shall limit installation, discovery and direct or indirect invocation to the seven GDS workflows in appendix A.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-18 — 受限委派.** The service shall enforce the existing project and material restrictions on every delegated action.

## Requirements

- **E08-REQ-01 — 入口.** WHEN the operator activates design guidance, the router shall present its proposed inputs and next step.
- **E08-REQ-02 — 讨论.** WHILE the operator explores ideas, the router shall preserve the unanswered workflow question.
- **E08-REQ-03 — 继续.** WHEN the operator types continue during an unanswered step, the router shall resume only that step.
- **E08-REQ-04 — 研究提示.** WHEN the project requests research without an existing report, the router shall suggest research before briefing.
- **E08-REQ-05 — 研究续接.** WHEN research finishes, the original child conversation shall display the complete report with citations.
- **E08-REQ-06 — 简报.** WHEN the operator accepts the guided brief, the service shall save a project brief with its sources.
- **E08-REQ-07 — 派工边界.** IF ordinary chat contains a workflow keyword, THEN the assistant shall await activation before dispatching that workflow.
- **E08-REQ-08 (OKR-4) — 续答计量.** WHEN discussion ends, the verifier shall compare the active question and recorded answers with the interrupted checkpoint.
- **E08-REQ-09 — 简报选择.** WHEN one usable brief exists, the router shall show it as the default input unless another valid choice exists.
- **E08-REQ-10 — 缺少来源.** IF the brief is missing or ambiguous, THEN the router shall request a selection or preparation before formal GDD creation.
- **E08-REQ-11 — 并行.** WHEN the saved draft contains its loop, mechanics and target experience, the service shall enable parallel design branches.
- **E08-REQ-12 — 叙事.** WHEN narrative affects a design decision or the creator requests it, the router shall expose the narrative stage.
- **E08-REQ-13 — 拒绝优先.** IF the creator declines narrative, THEN the service shall ignore late suggestions until explicit reopening.
- **E08-REQ-14 — 视觉交互.** WHEN interaction design begins, the router shall guide verification of actions, information hierarchy, states and feedback.
- **E08-REQ-15 (OKR-5) — 来源计量.** WHEN a branch saves, the verifier shall compare its recorded GDD and companion group against the inputs at dispatch.
- **E08-REQ-16 — 邀请.** WHEN an eligible design stage ends, the router shall offer one optional interview before exit.
- **E08-REQ-17 — 材料.** WHEN interviewing a brief author, the interviewer shall accept that brief without a GDD.
- **E08-REQ-18 — 中断.** WHEN an interview resumes, the interviewer shall continue from the first unanswered material decision.
- **E08-REQ-19 — 跳过.** IF the operator closes or declines an invitation, THEN the workbench shall release the stage immediately.
- **E08-REQ-20 — 采纳.** WHEN the operator adopts an answer, the service shall create a traceable revision of the chosen material.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 8.1 | 从讨论和研究走到可用简报 | E08-REQ-01、E08-REQ-02、E08-REQ-03、E08-REQ-04、E08-REQ-05、E08-REQ-06、E08-REQ-07、E08-REQ-08 | INV-1、INV-4、INV-7、INV-10、INV-11、INV-12、INV-18 | OKR-4、OKR-5 | FLOW-01 FLOW-02 ROUTE-01 ROUTE-02 ROUTE-03 · AC-01 AC-02 AC-04 AC-17 AC-19 |
| 8.2 | 从选定简报形成并行设计分支 | E08-REQ-09、E08-REQ-10、E08-REQ-11、E08-REQ-12、E08-REQ-13、E08-REQ-14、E08-REQ-15 | INV-1、INV-4、INV-7、INV-10、INV-11、INV-15 | OKR-4、OKR-5 | FLOW-02 FLOW-03 ROUTE-02 ROUTE-03 FLOW-01 · AC-01 AC-03 AC-17 AC-20 |
| 8.3 | 在阶段收尾选择是否追问 | E08-REQ-16、E08-REQ-17、E08-REQ-18、E08-REQ-19、E08-REQ-20 | INV-1、INV-3、INV-8、INV-10、INV-12 | OKR-4 | ROUTE-04 STATE-02 · AC-04 AC-05 |

## Done when

- 8.1　在同一入口讨论玩法、按项目选择研究，再用引导和反问完成简报。
- 8.2　以简报产生明确版本的 GDD，按需要显示叙事，同时引导视觉交互。
- 8.3　使用现有定向访谈方式追问具体决定，随时跳过、暂停或带着答案返回。
- 对应 OKR-4、OKR-5 的本组贡献达到 Good。比较中断前后的问题、答案和成稿依据。旧版任务不串入新稿。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

保留一个总路由和原生七项白名单，不改原生技能。游戏 PRD 不属于主流程。预审入口归 E11。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-8、E08。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-6、AD-8、AD-9。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- Decision: 2026-12-14 按用户授权和[工程复盘](epic-guidance-retrospective.md)关闭本组工程票据。E08 三张票与 20 项需求均已核对，五项修复已复验。真实身份联调与签认仍单列。

- Decision: 2026-12-13 旧访谈依赖 GDD，旧叙事判断依赖支柱。按 v0.2 在简报开放定向访谈，在初稿判断叙事。
- Decision: 2026-12-13 8.1。使用 7.2 恢复、7.3 回执和 6.1 归档，在原有聊天入口完成可回读简报。
- Decision: 2026-12-13 8.2。在 8.1 成稿与 6.2 来源之上选取简报，产出带来源的初稿，提供并行分支输入。
- Decision: 2026-12-13 8.3。在 8.2 的四种材料与 7.2 检查点上验证中断、拒绝和采纳后的修订，预审前的邀请由 11.2 接入。
- Assumption: OQ-9 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
