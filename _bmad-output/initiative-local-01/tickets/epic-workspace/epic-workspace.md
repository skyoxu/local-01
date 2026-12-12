---
type: epic
title: "E01 本地工作区"
parent: initiative-local-01
covers: ["CAP-1","E01"]
okrs: ["OKR-1","OKR-2"]
invariants: ["INV-1","INV-6","INV-8"]
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md","_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
refined: true
risk: medium
---

# E01 本地工作区

## Description

打开本地工作台并操作项目、导入原文。

## Outcome

创作者能通过本 Epic 对应的实际入口取得可核对的结果。

## OKRs

对应 OKR-1、OKR-2，以父级度量为准。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.

## Requirements

- **E01-REQ-01 — Project scan:** WHEN the creator opens or rescans the workspace, the service shall list its direct project directories without writing project data.
- **E01-REQ-02 — Project creation:** WHEN the creator submits a valid name, the service shall create or initialize the matching project directory.
- **E01-REQ-03 — Existing directories:** WHEN the creator selects an existing directory, the service shall offer initialization or recover its saved design.
- **E01-REQ-04 — Name rejection:** IF the project name escapes the root or names an invalid directory, THEN the service shall reject the request.
- **E01-REQ-05 — Shared selection:** WHEN the creator selects a project, the client shall load its own revision, options, messages, and available actions.
- **E01-REQ-06 (OKR-1) — Windowless launch:** WHEN the creator double-clicks the launcher, the launcher shall open the browser at the verified loopback address without a console window.
- **E01-REQ-07 — Service reuse:** WHEN the same workspace service is healthy, the launcher shall reuse its verified instance.
- **E01-REQ-08 — Startup feedback:** IF the service cannot start, THEN the launcher shall show the cause and a retry action.
- **E01-REQ-09 — Shared CLI:** WHEN the creator starts the CLI from another directory, the CLI shall use its configured workspace.
- **E01-REQ-10 — Chat source:** WHEN the creator submits chat text, the service shall save the original input as a project source.
- **E01-REQ-11 — Text source:** WHEN the creator imports readable TXT, the service shall preserve the original input and its source positions.
- **E01-REQ-12 — Invalid import:** IF the selected input is unreadable text or lacks a TXT extension, THEN the service shall preserve existing sources and revision.
- **E01-REQ-13 (OKR-2) — Revision collision:** IF clients save from the same superseded base, THEN the service shall retain the competing results and show their difference.

## Story Coverage Matrix

| Story | Slice | Requirements | Invariants | OKRs |
| --- | --- | --- | --- | --- |
| S1 | 建立和扫描项目 | E01-REQ-01, E01-REQ-02, E01-REQ-03, E01-REQ-04, E01-REQ-05 | INV-1, INV-6, INV-8 | OKR-1, OKR-2 |
| S2 | 从 Windows 双击打开工作台 | E01-REQ-06, E01-REQ-07, E01-REQ-08, E01-REQ-09 | INV-1, INV-6, INV-8 | OKR-1, OKR-2 |
| S3 | 提交聊天或导入中文文本 | E01-REQ-10, E01-REQ-11, E01-REQ-12, E01-REQ-13 | INV-1, INV-6, INV-8 | OKR-1, OKR-2 |

## Done when

- 通过[验收契约](../../acceptance-contract.md)中 E01 的实际入口和故障场景。
- 本 Epic 的要求、验证与父级能力标识可追踪。

## Boundaries

- 实施和验收限父级分配的 CAP-1。跨 Epic 人审与创作功能使用相同的项目和修订身份。

## References

- parent — [Initiative SPEC](../../initiative-local-01.md)
- architecture — [Architecture Spine](../../arch-spine-local-01/arch-spine-local-01.md)
- related — [要求与验收契约](../../acceptance-contract.md)
