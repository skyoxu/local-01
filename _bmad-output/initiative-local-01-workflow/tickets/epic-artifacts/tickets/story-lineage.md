---
id: 2
type: story
title: "核对旧稿、来源与复用记录"
parent: epic-artifacts
covers: [E06-REQ-07, E06-REQ-08, E06-REQ-09, E06-REQ-10, E06-REQ-11]
okrs: [OKR-5]
invariants: [INV-1, INV-8, INV-11, INV-15]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1]
refined: false
hitl: false
risk: high
---

# 核对旧稿、来源与复用记录

## Description

为旧稿和跨设计复用的材料登记可核对的版本关系。后续检查能定位原件。

## Requirements

- **E06-REQ-07 — 记录来源.** WHEN a derived artifact is saved, the catalog shall record each source version with its original filename and group.
- **E06-REQ-08 — 复用.** WHEN the creator verifies reuse, the service shall link the selected version without replacing earlier associations.
- **E06-REQ-09 — 旧稿查验.** WHEN a user imports an existing design, the service shall support direct verification of its unchanged original.
- **E06-REQ-10 — 拒绝认领.** IF lineage is unverified, THEN the service shall exclude the proposed association from trusted inputs.
- **E06-REQ-11 (OKR-5) — 选材计量.** WHEN a shared source changes, the verifier shall compare both designs against their originally recorded source versions.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-8 — Idempotent writes、INV-11 — 版本归属、INV-15 — 显式选材。

不推断来源，不展开共享来源的其他子树。正式交付资格由 11.1 复验。

## Verification

使用导入预览与来源记录核对下表。对应 AC-06、AC-20。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-07 | 同一简报供两份 GDD 使用，再修订简报 | 分别保留当时的来源名称与版本。显式复用建立新关联，原关系可追溯。 | 正向回读 |
| E06-REQ-09、E06-REQ-10 | 导入无可靠来源的旧 TXT，或同名同内容跨项目 | 可原样核验旧稿，但未核实的关联不能成为已选依据。 | 反例与状态前后对照 |
| E06-REQ-07、E06-REQ-08 | 更新共用简报，再让一版 GDD 明确复用另一份已核实材料。 | 逐项核对项目、逻辑 ID、版本、类型、时刻、文件名、来源名和版本、工作流、任务、摘要、所属 GDD 与成组关系。复用只新增关系。 | 入口与记录对照 |
| E06-REQ-09、E06-REQ-10 | 验证旧项目迁移中断并重复启动，再尝试把同名旧件作为已采用材料。 | 重复迁移不增加版本，旧文件只读，保留旧签认。来源待核对，允许直接验证。正式创作入口需另补简报。 | 边界结果核对 |
| E06-REQ-11 | 核对更新前后的两棵树和一次明确复用。 | 两稿仍引用原简报版本与当时文件名。仅经核对的复用增加关联，其他稿和旧关联均不改变。 | 源版本和关系差异 |

Verify: 导入旧 TXT，核对原文。让两版设计共用一份简报，更新简报后分别查看两份设计的来源。

## References

- parent — [所属 Epic](../epic-artifacts.md#requirements)，切片 6.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-artifacts.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ART-03 ART-04 FLOW-02，AC-06 AC-20。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，6.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#references)。

## Notes

- Decision: 2026-12-13 规划建议高风险。猜错旧件来源会让另一稿继承错误依据。额外核对先导入后更名的原件与内容相同的另一份旧件，均不得被自动合并。
