---
id: 3
type: story
title: "在阶段收尾选择是否追问"
parent: epic-guidance
covers: [E08-REQ-16, E08-REQ-17, E08-REQ-18, E08-REQ-19, E08-REQ-20]
okrs: [OKR-4]
invariants: [INV-1, INV-3, INV-8, INV-10, INV-12]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [2, '7.2']
refined: true
hitl: false
risk: medium
---

# 在阶段收尾选择是否追问

## Description

使用现有定向访谈方式追问具体决定，随时跳过、暂停或带着答案返回。

## Requirements

- **E08-REQ-16 — 邀请.** WHEN an eligible design stage ends, the router shall offer one optional interview before exit.
- **E08-REQ-17 — 材料.** WHEN interviewing a brief author, the interviewer shall accept that brief without a GDD.
- **E08-REQ-18 — 中断.** WHEN an interview resumes, the interviewer shall continue from the first unanswered material decision.
- **E08-REQ-19 — 跳过.** IF the operator closes or declines an invitation, THEN the workbench shall release the stage immediately.
- **E08-REQ-20 — 采纳.** WHEN the operator adopts an answer, the service shall create a traceable revision of the chosen material.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-8 — Idempotent writes、INV-10 — Delegation-only assistant、INV-12 — 恢复无副作用。

既有访谈不新装全局技能。预审前邀请和失败后的针对性访谈在 11.2 接入。

## Verification

使用访谈原问题与版本历史核对下表。对应 AC-04、AC-05。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-16、E08-REQ-17、E08-REQ-20 | 分别在简报、GDD、已启用叙事、视觉交互结束处接受或跳过 | 每处只邀请一次，简报无 GDD 也可访谈。恢复轮次和剩余问题，采纳后才形成修订。 | 正向回读 |
| E08-REQ-19 | 强制退出、重复恢复或同一决定未变 | 不强留、不重问、不替用户应用结论。每次至多三轮，每轮至多六问。 | 反例与状态前后对照 |
| E08-REQ-16、E08-REQ-17、E08-REQ-18 | 在简报、GDD、已启用叙事、视觉交互结束时各走一次同意和跳过。重复打开原步骤。 | 邀请按阶段与输入去重，local01-grill 可定位材料和决定。每次至多三轮，每轮最多六问。暂停后从待答处继续。 | 入口与记录对照 |
| E08-REQ-19、E08-REQ-20 | 访谈中途关闭，再回来拒绝采纳。另一次选择采纳，重新核对材料。 | 关闭即时生效。未采纳时内容和版本不变，采纳后只新增指定修订，回到原步骤。 | 边界结果核对 |
| E08-REQ-18 | 在第二轮暂停，用户要求继续，再重复打开。 | 仍从原待答问题续接，已答问题不重复提出，关闭后不自动激活。 | 问题与轮次回读 |
| E08-REQ-20 | 两个实例各自邀请，重复提交同一采纳操作，再刷新。 | 仅新增一次修订，各实例独立，恢复新增模型调用为零。 | 版本、邀请与派工计数 |

Verify: 分别跳过和接受各阶段邀请，在无 GDD 的简报上暂停并续答。仅采纳具体回答时新增修订。

## References

- parent — [所属 Epic](../epic-guidance.md#requirements)，切片 8.3。先后顺序见[票据表](tickets.toml)与[决定](../epic-guidance.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ROUTE-04 STATE-02，AC-04 AC-05。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，8.3。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#guide)。

## Notes

- Decision: 2026-12-13 规划建议中风险。多次邀请会妨碍用户退出。回看跳过后再由本人主动打开的体验，不能吞掉原待答问题。
