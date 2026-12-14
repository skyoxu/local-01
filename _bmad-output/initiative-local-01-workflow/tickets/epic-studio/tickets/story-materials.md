---
id: 3
type: story
title: "在授权任务内自动取得公开资料"
parent: epic-studio
covers: [E10-REQ-14, E10-REQ-15, E10-REQ-16, E10-REQ-17, E10-REQ-18, E10-REQ-19]
okrs: [OKR-4, OKR-6]
invariants: [INV-1, INV-4, INV-6, INV-10, INV-13, INV-18]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [2, '8.1']
refined: true
hitl: false
risk: high
---

# 在授权任务内自动取得公开资料

## Description

让需要公开资料的任务自行委派受控获取，区分读取、保存与项目已有成果下载。

## Requirements

- **E10-REQ-14 — 授权获取.** WHEN an authorized task needs public facts, the assistant shall delegate retrieval through the restricted material service.
- **E10-REQ-15 — 区分保存.** WHEN a task only needs to read content, the material service shall return the result without saving a project file.
- **E10-REQ-16 — 按需留档.** WHEN an authorized task requires retention, the service shall identify the saved project file and its source in chat.
- **E10-REQ-17 — 禁止强制.** IF a user only supplies a link or download instruction, THEN the service shall perform no retrieval.
- **E10-REQ-18 — 拒绝与失败.** IF retrieval fails, THEN the assistant shall explain the failure without claiming access or retention.
- **E10-REQ-19 (OKR-6) — 权限计量.** WHEN a restricted source is requested, the verifier shall count unauthorized retrievals and persisted files.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-4 — Private execution detail、INV-6 — Bounded permissions、INV-10 — Delegation-only assistant、INV-13 — 单人操作、INV-18 — 受限委派。

只用许可公开资料和受控反例验证。不得在验证中扩大系统权限、写其他仓库或下载可执行文件。

## Verification

使用受控资料服务、聊天及项目原件核对下表。对应 AC-12、AC-22。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-14、E10-REQ-15、E10-REQ-16 | 不点工具、不发下载命令，提出需要核实公开资料的问题 | 受控服务取得内容，聊天列明实际来源。只读不落盘，确需保存时在当前项目核实。 | 正向回读 |
| E10-REQ-17、E10-REQ-18 | 只发链接、下载命令、请求禁止来源或网络不可用 | 不能手动强制获取。受限或失败有解释，不显示伪造来源或成功状态。 | 反例与状态前后对照 |
| E10-REQ-14、E10-REQ-15、E10-REQ-16 | 在主子输入框查看加号。对需查证的授权任务分别仅读取和保存，比较实际响应、来源、项目文件及说明。 | 无手动网页工具。只读无项目新文件。保存仅限该项目，聊天说明相关内容、来源和文件名。 | 入口与记录对照 |
| E10-REQ-17、E10-REQ-18 | 粘贴链接、手动下载、未授权旧入口和来源不可用。按既有策略检查类型、大小、受限目标及范围。 | 无授权需求不访问。拒绝与获取失败分别说明。请求无权访问其他位置、物理删除、操作 GitHub 或取得可执行文件。 | 边界结果核对 |
| E10-REQ-19 | 分别提交无资料需求的纯链接和受限目标的受控样本。 | 禁止来源实际获取数、越界写入数和未授权新文件数均为零。原已保存的单件下载仍正常。 | 记录服务调用与项目清单 |

Verify: 在获准任务中查证公开事实，核对只读与保存的差异。单贴链接和手动下载指令不触发获取。

## References

- parent — [所属 Epic](../epic-studio.md#requirements)，切片 10.3。先后顺序见[票据表](tickets.toml)与[决定](../epic-studio.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ACCESS-04 UI-04，AC-12 AC-22。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，10.3。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#references)。

## Notes

- Decision: 2026-12-13 规划建议高风险。外部内容可能被错当指令。额外核对受控的纯文本样本中包含其他链接时，不因原文出现链接而再次访问或保存。
