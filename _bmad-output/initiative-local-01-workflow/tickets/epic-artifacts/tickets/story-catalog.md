---
id: 1
type: story
title: "从任一会话找回同名成果"
parent: epic-artifacts
covers: [E06-REQ-01, E06-REQ-02, E06-REQ-03, E06-REQ-04, E06-REQ-05, E06-REQ-06]
okrs: [OKR-4, OKR-5]
invariants: [INV-1, INV-8, INV-11]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: []
refined: false
hitl: false
risk: high
---

# 从任一会话找回同名成果

## Description

跨会话生成两份同名简报。用文件名和版本选择其一修订，保留两个原件。

## Requirements

- **E06-REQ-01 — 项目目录.** WHEN a user opens any project conversation, the summary shall list every saved project artifact with its status and origin.
- **E06-REQ-02 — 并发命名.** WHEN two saves share a timestamp, the catalog shall retain both versions under distinct identities.
- **E06-REQ-03 — 原件保留.** WHEN the operator selects a named revision for editing, the service shall append a successor preserving every previous version.
- **E06-REQ-04 — 目标消歧.** IF the target name is missing or ambiguous, THEN the editor shall request a specific file and version before updating.
- **E06-REQ-05 (OKR-4) — 回读计量.** WHEN a conversation reopens, the verifier shall compare visible version identities against the project catalog.
- **E06-REQ-06 — 默认命名.** WHEN an unnamed artifact is saved, the service shall distinguish it by timestamp while preserving prescribed native filenames.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-8 — Idempotent writes、INV-11 — 版本归属。

读取其他项目或未落库内容不能获得本项目版本。保留所有原件。

## Verification

使用正式摘要和版本目录核对下表。对应 AC-06。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E06-REQ-01、E06-REQ-03 | 两次同名生成再更新其中一份 | 三份版本均可回读，另一会话看到相同目录。更新指向选中的旧版。 | 正向回读 |
| E06-REQ-04 | 只说“更新简报”或同名未消歧 | 不写文件，保留输入，提示先选文件名和版本。 | 反例与状态前后对照 |
| E06-REQ-02、E06-REQ-06 | 并发创建未命名简报和固定名成果，再指定一个已存在的名字。 | 默认名含时间戳，同刻重复也有两版。固定名保留并区分版本。重名先提示。草稿、候选、采用、待复查、签认可辨，日志不会混入。 | 入口与记录对照 |
| E06-REQ-03 | 保存时在公布前中断，使用同一操作回读。 | 未登记原件不出现在目录中。恢复后同一操作只发布一次，原件摘要不变。 | 边界结果核对 |
| E06-REQ-05 | 从另一主会话和分支重开目录，同时对照另一项目。 | 同项目的三条记录逐一匹配版本和状态，另一项目无这些记录。摘要包含所有已保存技能成果。 | 目录与版本逐项比对 |

Verify: 从另一个会话打开成果目录。指定同名文件和版本后修订，确认两个原件都可读。

## References

- parent — [所属 Epic](../epic-artifacts.md#requirements)，切片 6.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-artifacts.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ART-01 ART-02，AC-06。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，6.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#references)。

## Notes

- Decision: 2026-12-13 规划建议高风险。同名误覆盖会丢失原件。额外核对两次并发保存的回执逆序到达后，关闭并重开仍能逐一按版本回读。
