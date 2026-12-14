---
id: 2
type: story
title: "机制变化后阅读支柱建议"
parent: epic-evidence
covers: [E09-REQ-08, E09-REQ-09, E09-REQ-10, E09-REQ-11]
okrs: [OKR-4, OKR-6]
invariants: [INV-1, INV-3, INV-5, INV-8, INV-16]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1]
refined: true
hitl: false
risk: high
---

# 机制变化后阅读支柱建议

## Description

查看当前机制版本的支柱评审，允许保留原设计，不引发自动改稿或递归评审。

## Requirements

- **E09-REQ-08 — 支柱评审.** WHEN a mechanics revision commits, the service shall register one pillar review for that revision.
- **E09-REQ-09 — 软建议.** WHEN the creator retains a conflicting design, the workbench shall record the decision without starting another review.
- **E09-REQ-10 — 失败处理.** IF review execution fails, THEN the workbench shall show incomplete status and offer targeted retry.
- **E09-REQ-11 (OKR-6) — 资格计量.** WHEN only unadopted advice remains, the verifier shall count mandatory blockers attributed to that advice.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-5 — Current evidence、INV-8 — Idempotent writes、INV-16 — 反馈单向。

E09 验证可消费的资格判据。后续 11.1、11.3 用同一批样本复验预审与签认。

## Verification

使用机制修订与评审结果核对下表。对应 AC-10、AC-14。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E09-REQ-08、E09-REQ-09 | 单独修订机制，再记录保留冲突的理由 | 新版本仅一次评审。单项、改写、覆盖、冲突、补充与机制适配分别可追溯。 | 正向回读 |
| E09-REQ-10 | 评审服务失败、意见未逐条处置或核心证据缺失 | 分别显示可重试、仅提醒、材料阻断。建议未采纳本身不影响资格。 | 反例与状态前后对照 |
| E09-REQ-09、E09-REQ-11 | 分别查看单项表述、改写、覆盖、冲突、补充及机制适配，记录采纳、拒绝或有意保留。 | 意见均有出处。处理意见、报告自身及打开摘要都不改原稿、不触发新评审。未处理建议带来的强制阻断数为零。 | 入口与记录对照 |
| E09-REQ-10、E09-REQ-11 | 对同一版分别制造评审服务失败、支柱意见未采纳、必需机制依据损坏。 | 仅任务失败显示未完成和定向重试。未采纳仅提醒。证据损坏按材料原因阻断，不能把偏好改称矛盾。 | 边界结果核对 |
| E09-REQ-08、E09-REQ-11 | 重放机制保存，再次打开摘要并记录拒绝建议。 | 同一机制修订只有一次有效评审，GDD 原文不变。未采纳意见新增的强制阻断为零。 | 报告、阻断和修订计数 |
| E09-REQ-10 | 评审失败后刷新，再明确重试。 | 刷新无重发，只有该项重试一次，成功前仍为未完成。 | 计数与状态复核 |

Verify: 修订一处机制并保留冲突建议。确认评审仅执行一次，意见不进入必改项，失败仍显示未完成。

## References

- parent — [所属 Epic](../epic-evidence.md#requirements)，切片 9.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-evidence.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，CHECK-01 CHECK-02 CHECK-03，AC-10 AC-14。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，9.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#evidence)。

## Notes

- Decision: 2026-12-13 规划建议高风险。建议与阻断混用会长期锁住交付。额外核对失效机制的迟到评审不会改变新机制的评审完成状态。
