---
id: 4
type: story
title: "独立重读历史签认交付"
parent: epic-delivery
covers: [E11-REQ-19, E11-REQ-20, E11-REQ-21, E11-REQ-22, E11-REQ-23]
okrs: [OKR-5, OKR-6]
invariants: [INV-1, INV-2, INV-8, INV-9, INV-13, INV-15, INV-17]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [3]
refined: true
hitl: true
risk: high
---

# 独立重读历史签认交付

## Description

由创作者选择真实签认的版本正式导出，在没有数据库或模型的读取端核对原件。

## Requirements

- **E11-REQ-19 — 历史导出.** WHEN the creator requests a signed version, the exporter shall package its original frozen materials and decision.
- **E11-REQ-20 — 验证错误.** IF a member digest or reference differs, THEN the reader shall identify the invalid member without external retrieval.
- **E11-REQ-21 — 拒绝替换.** IF the requested snapshot is unsigned or incomplete, THEN the service shall reject export without substituting current files.
- **E11-REQ-22 — 独立验证.** WHEN opening a package offline, the reader shall validate member identities, digests and relative references without workspace state.
- **E11-REQ-23 (OKR-5) — 历史计量.** WHEN a later draft exists, the verifier shall compare repeated historical exports against their original signed manifest.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-2 — Human confirmation、INV-8 — Idempotent writes、INV-9 — Immutable handoff、INV-13 — 单人操作、INV-15 — 显式选材、INV-17 — 手动交付。

历史兼容可用合成交付样本核对。真实出包只由创作者显式操作并单列正式证据。

## Verification

使用冻结快照、交付清单及独立读取端核对下表。人工部分须单列证据，受控样本不能代替真实操作。对应 AC-16。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E11-REQ-19 | 在已签 v3 上起草 v4，指定 v3 多次导出 | 内容、来源、规则、决定和快照身份与 v3 一致。旧版格式可读。 | 正向回读 |
| E11-REQ-20、E11-REQ-21 | 请求未签 v4 或在副本中构造缺件、错版和摘要不符 | 拒绝未签导出。读取方定位错误，不回退到最新草稿或联网补件。 | 反例与状态前后对照 |
| E11-REQ-19、E11-REQ-22 | 在独立环境读取旧格式包及已签 v3。另起 v4 后显式重导原版，比较成员、引用、摘要和签认决定。 | 原设计、实际引用的资料、机制与规则、适用证据、延期和决定齐全。相对引用可定位，清单不含凭据。无需工作台库、执行器或在线模型。 | 入口与记录对照 |
| E11-REQ-20、E11-REQ-21 | 只在隔离样本模拟缺件、错版、摘要错误、未知格式或发布未完成。另试未签 v4。 | 说明具体成员与原因。未完成不当完整包，未签无正式导出，不用新稿或在线内容替补。 | 边界结果核对 |
| E11-REQ-23 | 重导指定的已签 v3，同时准备未签 v4。 | 比较成员内容、来源与决定均对应签认的 v3。不能从新草稿补旧包，独立读者不查询工作台。 | 原签认清单和两次输出对照 |
| E11-REQ-19、E11-REQ-21 | 沿 8.1 原主会话从摘要打开已签回执，先问如何交付，再由有权者明确选择导出。 | 同一主会话解释可导出版本及入口。询问、浏览与普通继续均不出包。明确操作才导出所选快照并回显结果，全程不改材料。 | ROUTE-01 连续路径、快照 ID 和导出次数 |

Verify: 独立打开旧签认的交付包，核对内容未随新草稿改变。用受控副本核对缺件或摘要错误。

## References

- parent — [所属 Epic](../epic-delivery.md#requirements)，切片 11.4。先后顺序见[票据表](tickets.toml)与[决定](../epic-delivery.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，DEL-03 DEL-06，AC-16。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，11.4。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#delivery)。

## Notes

- Decision: 2026-12-13 规划建议高风险。历史包损坏会让接收方无法复核。额外核对移动到另一离线目录后仍能解析中文相对引用，且无原机器绝对路径依赖。
