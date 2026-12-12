---
id: 1
type: story
title: "建立和扫描项目"
parent: epic-workspace
covers: ["E01-REQ-01","E01-REQ-02","E01-REQ-03","E01-REQ-04","E01-REQ-05"]
okrs: ["OKR-1","OKR-2"]
invariants: ["INV-1","INV-6","INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
after: []
refined: true
hitl: false
risk: medium
---

# 建立和扫描项目

## Description

建立和扫描项目并从对应使用入口核对实际项目与响应。

## Requirements

- **E01-REQ-01 — Project scan:** WHEN the creator opens or rescans the workspace, the service shall list its direct project directories without writing project data.
- **E01-REQ-02 — Project creation:** WHEN the creator submits a valid name, the service shall create or initialize the matching project directory.
- **E01-REQ-03 — Existing directories:** WHEN the creator selects an existing directory, the service shall offer initialization or recover its saved design.
- **E01-REQ-04 — Name rejection:** IF the project name escapes the root or names an invalid directory, THEN the service shall reject the request.
- **E01-REQ-05 — Shared selection:** WHEN the creator selects a project, the client shall load its own revision, options, messages, and available actions.

## Invariants & Boundaries

仅操作当前工作区的项目。保留 INV-1、INV-6、INV-8。

## Verification

§1、§4 导入与切换。空根只读；雾港和钟楼独立；已有 GDD 可恢复；空目录先显式初始化；同名提示。验证 Windows 路径、重解析点、只读错误和重新扫描。

## References

- parent — [Epic 本地工作区](../epic-workspace.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [要求与验收契约](../../../acceptance-contract.md)
