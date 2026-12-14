---
id: 1
type: story
title: "从讨论和研究走到可用简报"
parent: epic-guidance
covers: [E08-REQ-01, E08-REQ-02, E08-REQ-03, E08-REQ-04, E08-REQ-05, E08-REQ-06, E08-REQ-07, E08-REQ-08]
okrs: [OKR-4, OKR-5]
invariants: [INV-1, INV-4, INV-7, INV-10, INV-11, INV-12, INV-18]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: ['7.2', '7.3', '6.1']
refined: true
hitl: false
risk: high
---

# 从讨论和研究走到可用简报

## Description

在同一入口讨论玩法、按项目选择研究，再用引导和反问完成简报。

## Requirements

- **E08-REQ-01 — 入口.** WHEN the operator activates design guidance, the router shall present its proposed inputs and next step.
- **E08-REQ-02 — 讨论.** WHILE the operator explores ideas, the router shall preserve the unanswered workflow question.
- **E08-REQ-03 — 继续.** WHEN the operator types continue during an unanswered step, the router shall resume only that step.
- **E08-REQ-04 — 研究提示.** WHEN the project requests research without an existing report, the router shall suggest research before briefing.
- **E08-REQ-05 — 研究续接.** WHEN research finishes, the original child conversation shall display the complete report with citations.
- **E08-REQ-06 — 简报.** WHEN the operator accepts the guided brief, the service shall save a project brief with its sources.
- **E08-REQ-07 — 派工边界.** IF ordinary chat contains a workflow keyword, THEN the assistant shall await activation before dispatching that workflow.
- **E08-REQ-08 (OKR-4) — 续答计量.** WHEN discussion ends, the verifier shall compare the active question and recorded answers with the interrupted checkpoint.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-4 — Private execution detail、INV-7 — GDS capability boundary、INV-10 — Delegation-only assistant、INV-11 — 版本归属、INV-12 — 恢复无副作用、INV-18 — 受限委派。

只加载当下原生指引。发散按需用 gds-brainstorm-game，公开研究用 gds-domain-research。核对七项白名单和间接调用，默认新增阶段薄壳数为零。

## Verification

使用主会话、研究子会话与简报原件核对下表。对应 AC-01、AC-02、AC-04、AC-17、AC-19。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E08-REQ-04、E08-REQ-05、E08-REQ-06 | 项目选需要研究而暂无报告，另一个项目已跳过 | 仅前者获建议。研究同线程续接，聊天回读完整报告与引用。简报可见。 | 正向回读 |
| E08-REQ-02、E08-REQ-07 | 普通聊天命中关键词或讨论打断问答 | 不静默派工，不把讨论当答案。回流程仍可直接输入继续或修改。 | 反例与状态前后对照 |
| E08-REQ-01、E08-REQ-04、E08-REQ-07 | 分别输入普通关键词、模糊请求和明确选择。研究可从加号启动，在摘要和子标签续接，同一登录跨项目验证。 | 只有显式进入才激活 local01-design-flow。先澄清歧义，主区说明委派与可调整输入，右栏逐步展示首条回复。研究不自动夹带私有材料。用户跳过后可显式重开。 | 入口与记录对照 |
| E08-REQ-02、E08-REQ-03、E08-REQ-06 | 在待答中讨论，再切研究和普通会话。分别在待答和非待答时输入 c、continue 或修改意见。 | 只在等待答案时推进。讨论不丢原问题，未采纳不写回。gds-create-game-brief 围绕玩家、循环、范围和支柱追问并给简短示例，已有结论不重复问。 | 边界结果核对 |
| E08-REQ-08 | 简报提问中讨论另一话题，转研究、新开聊天再返回。 | 原待答问题和已答列表未变。只有明确采纳后，讨论结论才进入正式输入。 | 前后检查点对照 |
| E08-REQ-01、E08-REQ-02 | 进入总路由，先讨论再完成简报，询问下一步。 | 主会话仍在同一个路由内，根据缺口引导下一步。当前只建议选择简报或继续设计，不隐式跳到交付。11.1 至 11.4 沿用这条主会话回验 ROUTE-01。 | 主会话标识与下一步 |
| E08-REQ-04 | 选择需要研究但没有报告。 | 反复进入简报只建议一次，跳过后不再提醒。 | 重新打开与切换会话 |

Verify: 用研究和跳过研究两个项目完成简报。中途讨论后回来，核对原问题、聊天中的完整报告与简报原件。

## References

- parent — [所属 Epic](../epic-guidance.md#requirements)，切片 8.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-guidance.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，FLOW-01 FLOW-02 ROUTE-01 ROUTE-02 ROUTE-03，AC-01 AC-02 AC-04 AC-17 AC-19。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，8.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#guide)。

## Notes

- Decision: 2026-12-13 规划建议高风险。误派工可能把项目文字送入公开查询。额外核对另一项目里与公开主题同名的私有文本不会进入实际查询内容。
