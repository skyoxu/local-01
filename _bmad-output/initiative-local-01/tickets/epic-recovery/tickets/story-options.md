---
id: 1
type: story
title: "保存项目级选择"
parent: epic-recovery
covers: ["E04-REQ-01", "E04-REQ-02", "E04-REQ-03", "E04-REQ-04"]
okrs: ["OKR-1", "OKR-2"]
invariants: ["INV-1", "INV-3", "INV-4", "INV-5", "INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: ["3.3"]
refined: true
hitl: false
risk: high
---

# 保存项目级选择

## Description

保存项目级选择，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E04-REQ-01 (OKR-1) — Research state:** WHEN the creator skips research, the service shall suppress research prompts until the creator explicitly restarts research.
- **E04-REQ-02 — Narrative fit:** WHEN narrative changes a core decision, outcome, feedback, or pillar, the service shall allow one evidence-linked suggestion.
- **E04-REQ-03 — Decline state:** WHEN the creator declines narrative, the service shall suppress suggestions until the creator explicitly reopens narrative.
- **E04-REQ-04 (OKR-2) — Late suggestions:** IF a task returns after its option changed, THEN the service shall honor the project's current choice.

## Invariants & Boundaries

约束 INV-1、INV-3、INV-4、INV-5、INV-8。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

以两个项目和实际浏览器及 CLI 验证研究跳过、叙事拒绝或显式重开。复查迟到任务、纯换皮内容和历史选项。

## References

- parent — [Epic](../epic-recovery.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E04.1](../../../acceptance-contract.md)

## v8 叙事重开后的原生候选

在合成项目 Long Line Harbor，原拒绝第 1 代经正式 CLI 显式重开为第 2 代。同一 Codex 原生线程完成 11 个官方步骤，工作台发布第 1 修订的新 `narrative-design.md`。正式 Edge 可打开同一任务的当前候选及正文，CLI 核对原拒绝及原稿身份。 [实测和文件身份](../../../review-log.md#e041-重开叙事并产出新稿)
