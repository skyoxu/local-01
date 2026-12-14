---
id: 3
type: story
title: "登录者亲签所见版本"
parent: epic-delivery
covers: [E11-REQ-14, E11-REQ-15, E11-REQ-16, E11-REQ-17, E11-REQ-18]
okrs: [OKR-5, OKR-6]
invariants: [INV-1, INV-2, INV-5, INV-8, INV-9, INV-13, INV-14, INV-15, INV-17]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [2, '7.1']
refined: true
hitl: true
risk: high
---

# 登录者亲签所见版本

## Description

登录者在自己的会话中核对预审及实际组合并亲签。自动化只核对守卫和合成样本。

## Requirements

- **E11-REQ-14 — 亲签.** WHEN any signed-in participant explicitly confirms the eligible combination viewed in that session, the service shall freeze that exact combination.
- **E11-REQ-15 — 身份.** IF the session or its binding to the reviewed combination is invalid, THEN the service shall reject confirmation without recording H1.
- **E11-REQ-16 — 失效.** IF eligibility or selected evidence changes, THEN the service shall require a new review before confirmation.
- **E11-REQ-17 — 幂等.** WHEN an authorized confirmation repeats, the service shall return the existing receipt for that decision.
- **E11-REQ-18 (OKR-6) — 签认计量.** WHEN confirming through each entrance, the verifier shall compare signer, member digests and decision counts.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-2 — Human confirmation、INV-5 — Current evidence、INV-8 — Idempotent writes、INV-9 — Immutable handoff、INV-13 — 单人操作、INV-14 — 本人签认、INV-15 — 显式选材、INV-17 — 手动交付。

先用受控样本检查退回、延期、复审和拒绝。真实签认须由已登录的用户在实际材料上明确确认，不能由代理执行。按 ART-05、AC-07 回验快照引用仅见原成员，不能以聊天改变清单。自动验证使用受控冻结样本。

## Verification

使用本机、受邀及 CLI 的同一确认规则核对下表。人工部分须单列证据，受控样本不能代替真实操作。对应 AC-11、AC-16、AC-21。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E11-REQ-14、E11-REQ-17 | 任一登录者明确确认本会话所见组合，重复提交 | 仅一条真实回执，身份、成员摘要、决定和时间可核对。本机与受邀端及 CLI 执行同一条件。 | 正向回读 |
| E11-REQ-15、E11-REQ-16 | 登录失效、跨会话提交、旧页面或换选后确认 | 服务拒绝，无新增签认。不得以 Windows 用户名替代本人，材料变动显示差异并要求复审。 | 反例与状态前后对照 |
| E11-REQ-16 | 用受控样本依次换来源、决定、证据或 UX 组后从旧页面确认。另测无关草稿、切回旧组合和普通继续。 | 影响资格的变动显示差异并要求显式复审。切回可复用有效核对，不复用旧凭据。未选草稿不改变所见。普通继续无签认能力。 | 入口与记录对照 |
| E11-REQ-15、E11-REQ-17 | 受邀者先登、观察者确认，另测受邀证明丢失、过期轮次和双提交。 | 任一不合格请求无新增 H1。通过者绑定登录标识、时间、所见修订、成员和摘要、依据、决定及快照 ID。重复只回原回执，核心阻断不能延期。 | 边界结果核对 |
| E11-REQ-18 | 用同一受控组合对照本机、受邀和 CLI 的提交结果，再打开只读快照并输入 @。 | 合格请求指向同一签认身份与成员摘要。重复提交只有一条决定，不合格者新增零条。快照外引用被拒，成员保持不变。 | 各入口受控回执和冻结清单 |
| E11-REQ-14、E11-REQ-16、E11-REQ-18 | 在已登录且材料齐全的受控样本中，分别保持从未预审、预审中、预审失败和预审结果不明确。逐一从服务入口直接提交确认。 | 每种情形均按预审未通过拒绝，说明对应原因，H1、冻结快照和导出记录新增均为零。只校验按钮灰度不算通过。 | AC-14 服务资格与记录前后比对 |
| E11-REQ-14、E11-REQ-15、E11-REQ-18 | 同一组合仅剩未采纳的支柱建议。主操作人通过预审。有效登录的观察者查看并手动签认，主操作人再查看。 | 建议本身不阻断签认。只登记一份有效决定，不转移操作权。主操作人可导出同一快照，保留原签认标识。 | AC-14、AC-21、ROUTE-01 受控验证。真实确认须由登录者手动执行 |

Verify: 先核验身份、过期拒绝与交付 @。登录者在真实材料上亲签，核对唯一回执及冻结快照只读引用不变。

## References

- parent — [所属 Epic](../epic-delivery.md#requirements)，切片 11.3。先后顺序见[票据表](tickets.toml)与[决定](../epic-delivery.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，DEL-03 DEL-05 ACCESS-01 ACCESS-02，AC-11 AC-16 AC-21。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，11.3。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#delivery)。

## Notes

- Decision: 2026-12-13 规划建议高风险。越权确认会使交付依据失真。额外核对确认事务完成后回执返回中断，受控重连只取原决定，不能生成第二个快照。
