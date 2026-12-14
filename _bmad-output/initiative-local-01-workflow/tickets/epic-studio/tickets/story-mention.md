---
id: 2
type: story
title: "引用和下载指定产物版本"
parent: epic-studio
covers: [E10-REQ-10, E10-REQ-11, E10-REQ-12, E10-REQ-13]
okrs: [OKR-4, OKR-5]
invariants: [INV-1, INV-4, INV-6, INV-11, INV-13, INV-15]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1, '6.2']
refined: true
hitl: false
risk: high
---

# 引用和下载指定产物版本

## Description

从项目摘要下载指定版本，在主子输入框用 @ 与当前 Skill 共同选材。

## Requirements

- **E10-REQ-10 — 引用.** WHEN typing @ in either composer, the workbench shall offer searchable versions permitted for the current stage.
- **E10-REQ-11 — 发送前校验.** IF a reference fails scope or content validation, THEN the service shall reject submission while preserving the draft.
- **E10-REQ-12 — 单件.** WHEN an operator requests a published artifact, the service shall return that exact version independently of H1.
- **E10-REQ-13 (OKR-5) — 下载计量.** WHEN a single download completes, the verifier shall compare its digest with the selected version.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-4 — Private execution detail、INV-6 — Bounded permissions、INV-11 — 版本归属、INV-13 — 单人操作、INV-15 — 显式选材。

观察者按 OQ-6 暂只预览。聊天引用是独立上下文，交付选树在 11.1 写入。先用只读样本，交付实接在 11.1、11.3 回验。

## Verification

使用摘要单件下载和主子输入框核对下表。对应 AC-02、AC-06、AC-07、AC-12。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-10、E10-REQ-12 | 主子会话分别选同名不同版本并下载研究与简报 | 可键盘选择，下载内容与所选版本一致。研究引用可读，单件无须 H1。 | 正向回读 |
| E10-REQ-11 | 发送前引用失效、越项目或不合当前阶段 | 拒绝提交并保留草稿。引用不改变交付选择，未生成不提供空下载。 | 反例与状态前后对照 |
| E10-REQ-10、E10-REQ-11 | 按交互合同逐行检查七种用途的 @ 列表。键盘选择、取消、移除，关闭再回读。测试公开研究和错误阶段。 | 只给许可候选。显示类型、文件名、版本和来源。研究不外传私有内容。发送前复核版本及摘要，引用不授权改稿也不改变交付成员。 | 入口与记录对照 |
| E10-REQ-11、E10-REQ-12 | 分别取得研究引用、简报、GDD 与配套、叙事和 UX 单件，再选未生成版本、改动原件或换项目。 | 授权操作人下载内容与所选版本一致。未签原件不显示签认标识。未生成有解释。错版、损坏及跨项目均拒绝且无空文件。 | 边界结果核对 |
| E10-REQ-13 | 下载同名的两版研究和简报，比较下载字节与各自目录记录。 | 每次下载摘要等于选中版本。文件名相同也不混版，单件下载不产生 H1 或正式包。 | 逐件计算摘要 |
| E10-REQ-10、E10-REQ-11 | 在主、子输入框分别激活允许的 Skill 并发送各自选中的不同版本，再让其中一个引用失效后换选。 | 任务只使用该输入框所选版本的实质正文。失效拒绝且可换选，观察者仅预览。 | 实际受控请求内容和页面草稿 |

Verify: 在主子输入框同时激活 Skill 和 @，用固定树与快照样本核对候选范围。下载指定版本，换项目后错误引用保留草稿且不发送。

## References

- parent — [所属 Epic](../epic-studio.md#requirements)，切片 10.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-studio.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ART-05 ART-06 UI-02 ART-04，AC-02 AC-06 AC-07 AC-12。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，10.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#references)。

## Notes

- Decision: 2026-12-13 规划建议高风险。错版下载会把错误材料带出项目。额外核对同一标签的旧下载选择在换项目后不能解析成新项目的同名文件。
