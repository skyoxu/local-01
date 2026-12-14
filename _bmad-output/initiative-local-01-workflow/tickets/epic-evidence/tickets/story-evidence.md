---
id: 1
type: story
title: "保存设计稿后查看分层与机制证据"
parent: epic-evidence
covers: [E09-REQ-01, E09-REQ-02, E09-REQ-03, E09-REQ-04, E09-REQ-05, E09-REQ-06, E09-REQ-07]
okrs: [OKR-4, OKR-5]
invariants: [INV-1, INV-3, INV-5, INV-8, INV-11, INV-12, INV-15]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: ['6.2', '8.2', '8.3', '7.3']
refined: true
hitl: false
risk: high
---

# 保存设计稿后查看分层与机制证据

## Description

从已保存的设计稿查看分层检查与机制出处，能在局部修订后定位失效项。

## Requirements

- **E09-REQ-01 — 保存事件.** WHEN a GDD version commits, the service shall register one layer assessment and one mechanics extraction for that input.
- **E09-REQ-02 — 重复保护.** IF a save fails or its event repeats, THEN the dispatcher shall create no additional assessment or extraction.
- **E09-REQ-03 — 分层证据.** WHEN verification finishes, the workbench shall show each layer’s applicability, outcome, source and next step.
- **E09-REQ-04 — 规则来源.** WHEN extraction finishes, the service shall distinguish source statements, inferences and unresolved values for each mechanic.
- **E09-REQ-05 — 过期.** IF an input changes, THEN the service shall exclude affected old evidence from current passing results.
- **E09-REQ-06 (OKR-5) — 证据计量.** WHEN reusing evidence, the verifier shall record which inputs and rules remained unchanged.
- **E09-REQ-07 (OKR-4) — 事件计量.** WHEN a saved event reappears, the verifier shall count dispatches per revision and check type.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-5 — Current evidence、INV-8 — Idempotent writes、INV-11 — 版本归属、INV-12 — 恢复无副作用、INV-15 — 显式选材。

沿用 7.3 的回执核对。不让模型猜数值，不把回读、意见记录或无效写入当作保存。

## Verification

使用保存事件、任务记录与摘要核对下表。对应 AC-03、AC-10、AC-14。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-01、E09-REQ-06、E09-REQ-07 | 保存初稿、重放回执，再修改一个共用数值 | 初稿及新稿分别触发，重复事件不重派。G1 至 G4 展示适用性与出处，未变证据须有复用理由。 | 正向回读 |
| E09-REQ-02、E09-REQ-04、E09-REQ-05 | 保存失败、推断无依据或旧任务迟到 | 失败写入不触发。无依据内容留为未决，旧结果不计当前通过。 | 反例与状态前后对照 |
| E09-REQ-03、E09-REQ-04 | 分别使用结构缺项、定义错用、不可达分支、组合数值错误及有理由不适用的样本。 | G1 恒适用。G2 至 G4 逐层显示适用性、理由、原文和结果。定位 DBT、RT、LED 等适用证据。机制按操作列触发、条件、结果、限制、例外和依据。 | 入口与记录对照 |
| E09-REQ-02、E09-REQ-05、E09-REQ-07 | 重放事件、逐字输出、写入失败、启动时核对未决任务、授权过期、取消后收到旧结果。 | 每个已保存版本与规则、输入最多一次有效派工。重连不派工，失效授权不续发。过期证据无通过资格。失败允许定向重试，复用须列未变依据。 | 边界结果核对 |
| E09-REQ-06、E09-REQ-07 | 只改共用上限，重放同一保存并比较前一稿。 | 新稿对应每类任务各登记一次。依赖旧值的证据失效，沿用部分能列明未变输入和规则。 | 任务去重及证据差异 |
| E09-REQ-02、E09-REQ-07 | 保存后取消或超时，再重放同一事件。 | 已存原稿和必要规则表不变。按项目、版本、任务种类、输入及规则指纹分别计数。 | 核对两类派工与原件 |

Verify: 保存初稿、重放相同记录，再经访谈修订。核对各版任务次数、四层来源以及局部变更的影响。

## References

- parent — [所属 Epic](../epic-evidence.md#requirements)，切片 9.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-evidence.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，CHECK-01 CHECK-02 FLOW-03，AC-03 AC-10 AC-14。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，9.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#evidence)。

## Notes

- Decision: 2026-12-13 规划建议高风险。旧证据复用可能掩盖数值错误。额外核对只改变检查规则而不改设计正文时，旧通过结果不能直接计入新规则。
