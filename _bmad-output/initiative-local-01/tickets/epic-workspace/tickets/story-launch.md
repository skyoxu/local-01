---
id: 2
type: story
title: "从 Windows 双击打开工作台"
parent: epic-workspace
covers: ["E01-REQ-06","E01-REQ-07","E01-REQ-08","E01-REQ-09"]
okrs: ["OKR-1","OKR-2"]
invariants: ["INV-1","INV-6","INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [1]
refined: true
hitl: false
risk: medium
---

# 从 Windows 双击打开工作台

## Description

从 Windows 双击打开工作台并从对应使用入口核对实际项目与响应。

## Requirements

- **E01-REQ-06 (OKR-1) — Windowless launch:** WHEN the creator double-clicks the launcher, the launcher shall open the browser at the verified loopback address without a console window.
- **E01-REQ-07 — Service reuse:** WHEN the same workspace service is healthy, the launcher shall reuse its verified instance.
- **E01-REQ-08 — Startup feedback:** IF the service cannot start, THEN the launcher shall show the cause and a retry action.
- **E01-REQ-09 — Shared CLI:** WHEN the creator starts the CLI from another directory, the CLI shall use its configured workspace.

## Invariants & Boundaries

仅操作当前工作区的项目。保留 INV-1、INV-6、INV-8。

## Verification

§1、§4 启动。首端口被占有时打开实际端口；两次双击同一实例；CLI 从仓库外仍找到指定项目。浏览器显示左栏、对话、正文与差异、公共表单，并复用 OpenBot MIT 交互元素。

## References

- parent — [Epic 本地工作区](../epic-workspace.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [要求与验收契约](../../../acceptance-contract.md)
