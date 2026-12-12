---
id: 3
type: story
title: "提交聊天或导入中文文本"
parent: epic-workspace
covers: ["E01-REQ-10","E01-REQ-11","E01-REQ-12","E01-REQ-13"]
okrs: ["OKR-1","OKR-2"]
invariants: ["INV-1","INV-6","INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [2]
refined: true
hitl: false
risk: medium
---

# 提交聊天或导入中文文本

## Description

提交聊天或导入中文文本并从对应使用入口核对实际项目与响应。

## Requirements

- **E01-REQ-10 — Chat source:** WHEN the creator submits chat text, the service shall save the original input as a project source.
- **E01-REQ-11 — Text source:** WHEN the creator imports readable TXT, the service shall preserve the original input and its source positions.
- **E01-REQ-12 — Invalid import:** IF the selected input is unreadable text or lacks a TXT extension, THEN the service shall preserve existing sources and revision.
- **E01-REQ-13 (OKR-2) — Revision collision:** IF clients save from the same superseded base, THEN the service shall retain the competing results and show their difference.

## Invariants & Boundaries

仅操作当前工作区的项目。保留 INV-1、INV-6、INV-8。

## Verification

§1、§4 导入。扩展名不区分大小写；无效样本 .md、图像和改名后二进制；已有完整 GDD 可进入校验；保存冲突不覆盖。

## References

- parent — [Epic 本地工作区](../epic-workspace.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [要求与验收契约](../../../acceptance-contract.md)
