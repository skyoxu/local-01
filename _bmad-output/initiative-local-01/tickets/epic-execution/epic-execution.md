---
type: epic
title: "E02 创作执行"
parent: initiative-local-01
covers: ["CAP-2","E02"]
okrs: ["OKR-1","OKR-2"]
invariants: ["INV-1","INV-3","INV-4","INV-6","INV-7","INV-10"]
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md","_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
refined: true
risk: high
---

# E02 创作执行

## Description

使用两种真实执行器及七项 GDS 整理项目草稿。

## Outcome

创作者能通过本 Epic 对应的实际入口取得可核对的结果。

## OKRs

对应 OKR-1、OKR-2，以父级度量为准。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-7 — GDS capability boundary.** The service shall limit installation, discovery and direct or indirect invocation to the seven GDS workflows in appendix A.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.

## Requirements

- **E02-REQ-01 — Executor selection:** WHEN the creator starts work, the service shall use OpenCode unless the project selects Codex.
- **E02-REQ-02 (OKR-1) — Execution events:** WHILE a task runs, the service shall report execution events only for the project bound at dispatch.
- **E02-REQ-03 (OKR-2) — Session ownership:** WHEN an executor returns a session identifier, the service shall bind it to workspace, project, role, task, executor, and working directory.
- **E02-REQ-04 — Separate contexts:** WHEN a parent delegates, the service shall create independent execution context containing only the task inputs.
- **E02-REQ-05 — Parent projection:** WHEN a child reports results, the service shall construct the parent payload from verified structured design records.
- **E02-REQ-06 — GDS discovery:** The service shall limit installed and discoverable GDS workflows to the seven entries in the design registry.
- **E02-REQ-07 — GDS invocation:** IF a direct or nested request names an excluded GDS workflow, THEN the service shall deny that dispatch.
- **E02-REQ-08 (OKR-1) — Design routing:** WHEN the creator requests design work, the service shall route the intent to the applicable allowed GDS workflow.
- **E02-REQ-09 — GDD modes:** WHEN a creator submits a complete GDD, the service shall offer validation without rewriting that source.
- **E02-REQ-10 (OKR-2) — Candidate binding:** WHEN a GDS task completes, the service shall register candidate artifacts with their original task and revision.
- **E02-REQ-11 — Optional PRD:** WHEN the creator requests an external PRD, the service shall generate it from the selected GDD revision.

## Done when

- 通过[验收契约](../../acceptance-contract.md)中 E02 的实际入口和故障场景。
- 本 Epic 的要求、验证与父级能力标识可追踪。

## Boundaries

- 实施和验收限父级分配的 CAP-2。跨 Epic 人审与创作功能使用相同的项目和修订身份。

## References

- parent — [Initiative SPEC](../../initiative-local-01.md)
- architecture — [Architecture Spine](../../arch-spine-local-01/arch-spine-local-01.md)
- related — [要求与验收契约](../../acceptance-contract.md)

## Notes

- 2026-12-09 草稿依据。父 PRD 与验收契约已确定两条创作路径、权限、原生调用和失败行为，Architecture Spine 的 AD-2 至 AD-4 定义共享边界。
- 2026-12-09 候选顺序。先接通真实执行器及会话，再沿同一派工边界接入七项 GDS。
- 实测限制。隔离的 OpenCode v2.5.0 当前无可用模型。HTTP 鉴权和会话读写已验证，真实模型与浏览器派工须单独验收。
