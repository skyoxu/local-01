---
id: 2
type: story
title: "从选定简报形成并行设计分支"
parent: epic-guidance
covers: [E08-REQ-09, E08-REQ-10, E08-REQ-11, E08-REQ-12, E08-REQ-13, E08-REQ-14, E08-REQ-15]
okrs: [OKR-4, OKR-5]
invariants: [INV-1, INV-4, INV-7, INV-10, INV-11, INV-15]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1, '6.2']
refined: true
hitl: false
risk: high
---

# 从选定简报形成并行设计分支

## Description

以简报产生明确版本的 GDD，按需要显示叙事，同时引导视觉交互。

## Requirements

- **E08-REQ-09 — 简报选择.** WHEN one usable brief exists, the router shall show it as the default input unless another valid choice exists.
- **E08-REQ-10 — 缺少来源.** IF the brief is missing or ambiguous, THEN the router shall request a selection or preparation before formal GDD creation.
- **E08-REQ-11 — 并行.** WHEN the saved draft contains its loop, mechanics and target experience, the service shall enable parallel design branches.
- **E08-REQ-12 — 叙事.** WHEN narrative affects a design decision or the creator requests it, the router shall expose the narrative stage.
- **E08-REQ-13 — 拒绝优先.** IF the creator declines narrative, THEN the service shall ignore late suggestions until explicit reopening.
- **E08-REQ-14 — 视觉交互.** WHEN interaction design begins, the router shall guide verification of actions, information hierarchy, states and feedback.
- **E08-REQ-15 (OKR-5) — 来源计量.** WHEN a branch saves, the verifier shall compare its recorded GDD and companion group against the inputs at dispatch.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-4 — Private execution detail、INV-7 — GDS capability boundary、INV-10 — Delegation-only assistant、INV-11 — 版本归属、INV-15 — 显式选材。

游戏 PRD 兼容入口按 OQ-9 处理，不是必做项。前后稿不串选。访谈邀请另由 8.3 负责。

## Verification

使用设计路由与原生配套文件核对下表。对应 AC-01、AC-03、AC-17、AC-20。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-09、E08-REQ-11、E08-REQ-12 | 先一份后多份简报，成稿后分别选择有叙事和无叙事 | 单份展示采用，多份先选。保存初稿后并行，原生配套文件与来源可查。 | 正向回读 |
| E08-REQ-10、E08-REQ-13 | 无初稿、拒绝叙事后收到迟到结果、旧 TXT 缺简报 | 禁止提前正式派生，不强开叙事。旧稿可直接核验，新签认需补齐。 | 反例与状态前后对照 |
| E08-REQ-09、E08-REQ-10、E08-REQ-11 | 核对显式选源优先、无简报时从已有内容整理、旧 TXT 原样核验、初稿前讨论和初稿后并行。 | gds-gdd 保存原生配套和决定。仅含核心循环、主要机制、目标体验的已存初稿开放正式分支。改稿期间旧任务保留启动版本。 | 入口与记录对照 |
| E08-REQ-12、E08-REQ-13、E08-REQ-14 | 叙事改变反馈或结局、用户要求、拒绝后迟到三组对照。另从核心操作提问到状态和反馈。 | 按理由或用户要求启用 gds-create-narrative，不依赖支柱。已拒绝只由用户重开。gds-ux 从简短例子追问信息层级、状态及反馈，采用独立成果时记录配组。 | 边界结果核对 |
| E08-REQ-15 | 视觉与叙事任务执行中另存一版 GDD，再读旧任务成果。 | 旧成果绑定启动时的稿件和配组，未替换新稿所选材料。其他版本未完成任务不占当前进度。 | 版本与来源比对 |
| E08-REQ-12 | 叙事只影响支柱。 | 显示具体适用理由，可明确拒绝。 | 入口与恢复 |

Verify: 先在多份简报中选一份，再保存初稿。核对叙事和视觉能并行，明确拒绝后不会被自动重开。

## References

- parent — [所属 Epic](../epic-guidance.md#requirements)，切片 8.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-guidance.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，FLOW-02 FLOW-03 ROUTE-02 ROUTE-03 FLOW-01，AC-01 AC-03 AC-17 AC-20。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，8.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#guide)。

## Notes

- Decision: 2026-12-13 规划建议高风险。错误选源会污染整个版本树。额外核对同一简报被修订时已打开的选源页，必须保留明确选中的原版本或提示重选。
