---
id: 3
type: story
title: "停止或重连后核对原操作"
parent: epic-continuity
covers: [E07-REQ-15, E07-REQ-16, E07-REQ-17, E07-REQ-18, E07-REQ-19, E07-REQ-20]
okrs: [OKR-4, OKR-6]
invariants: [INV-1, INV-3, INV-4, INV-8, INV-10, INV-12, INV-13]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [2]
refined: true
hitl: false
risk: high
---

# 停止或重连后核对原操作

## Description

在聊天和研究中按任务找回原生回复，区分停止时未发与可能已发。

## Requirements

- **E07-REQ-15 — 未发重试.** WHEN the operator retries a confirmed unsent operation, the service shall reuse its original identity.
- **E07-REQ-16 — 未知先查.** IF dispatch remains uncertain, THEN the service shall reconcile the original receipt before permitting another dispatch.
- **E07-REQ-17 — 完成回读.** WHEN an operation completes late, the service shall attach its result to the original task and revision.
- **E07-REQ-18 — 身份冲突.** IF the native scope differs from its recorded binding, THEN the service shall reject continuation.
- **E07-REQ-19 — 按需回读.** WHEN asked about a child task, the main assistant shall receive only verified results relevant to that question.
- **E07-REQ-20 (OKR-4) — 回执计量.** WHEN an operator stops a task, the verifier shall compare dispatch counts and receipt identities for that task.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-4 — Private execution detail、INV-8 — Idempotent writes、INV-10 — Delegation-only assistant、INV-12 — 恢复无副作用、INV-13 — 单人操作。

提供方失败、额度不足与本地拒绝分别记录。不得自动改执行器或创建替代会话。

## Verification

使用Edge 原会话、任务回执与 CLI核对下表。对应 AC-09、AC-19。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-15、E07-REQ-16、E07-REQ-17 | 一次确定未派工，一次已提交但回执延迟 | 前者可按原操作重试。后者先回读，确认完成后不重派。迟到结果回原任务。 | 正向回读 |
| E07-REQ-18 | 不同项目、错误原生会话或模型身份不符 | 拒绝错误续接，不静默换执行器。未能确定结果时提供核对入口。 | 反例与状态前后对照 |
| E07-REQ-15、E07-REQ-16、E07-REQ-17 | 分别停止确定未派工和结果未知的请求，模拟迟到的成功、超时、取消。核对同一操作在原执行器续接。 | 未知结果不可直接重派。已完成只回读，原生会话、目录、执行器、模型、任务和输入身份一致。迟到消息不替换另一任务。 | 入口与记录对照 |
| E07-REQ-18、E07-REQ-19 | 以不同请求复用标识，向另一子会话索取原文，再由用户向主会话询问具体事实。 | 错误标识报冲突。子会话互不可读，主会话不自动收到正文。仅询问后取回必要、可核实的内容，不含工具明细。 | 边界结果核对 |
| E07-REQ-20 | 对未派发、未知、已完成三组分别执行停止和回读。 | 未派发在明确重试前计数为零，重试后仅一次。未知不得新增派工，已完成的回执 ID 保持不变。 | 按任务比对派工与回执 |
| E07-REQ-17、E07-REQ-20 | 对原任务的 V1 派工后选 V2，再收到 V1 的迟到结果或停止回执，含 CLI 先见完成。 | 结果只归 V1，V2 的选择与正文保持不变。完成结果不可降级。比较操作、原生会话、输入修订、事件游标与调用增量。 | Edge 和 CLI 交错核对 |
| INV-13、OKR-6 | 沿用 7.1 观察者身份检查，尝试停止、重试及写入型核对。 | 越权写入和派工为零。新增入口同样拒绝，未变入口复用已有证据。 | 对照 [7.1](story-operator.md) 和定向反例 |

Verify: 对同一任务分别观察未发与可能已发的停止回执。前者可重试，后者只能先核对，完成后只回读。

## References

- parent — [所属 Epic](../epic-continuity.md#requirements)，切片 7.3。先后顺序见[票据表](tickets.toml)与[决定](../epic-continuity.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，STATE-04 ACCESS-03，AC-09 AC-19。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，7.3。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#resume)。

## Notes

- Decision: 2026-12-13 规划建议高风险。回执覆盖可能重复派工。额外核对 CLI 已读到完成结果后，网页迟到的停止回执不能把原结果改成可重试。
