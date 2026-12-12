---
type: epic
title: "E04 可选创作与恢复"
parent: initiative-local-01
covers: ["CAP-4","E04"]
okrs: ["OKR-1","OKR-2","OKR-3"]
invariants: ["INV-1","INV-3","INV-4","INV-5","INV-8"]
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md","_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
refined: true
risk: high
---

# E04 可选创作与恢复

## Description

保留项目选项、访谈及写入和会话恢复。

## Outcome

创作者能通过本 Epic 对应的实际入口取得可核对的结果。

## OKRs

对应 OKR-1、OKR-2、OKR-3，以父级度量为准。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.

## Requirements

- **E04-REQ-01 (OKR-1) — Research state:** WHEN the creator skips research, the service shall suppress research prompts until the creator explicitly restarts research.
- **E04-REQ-02 — Narrative fit:** WHEN narrative changes a core decision, outcome, feedback, or pillar, the service shall allow one evidence-linked suggestion.
- **E04-REQ-03 — Decline state:** WHEN the creator declines narrative, the service shall suppress suggestions until the creator explicitly reopens narrative.
- **E04-REQ-04 (OKR-2) — Late suggestions:** IF a task returns after its option changed, THEN the service shall honor the project's current choice.
- **E04-REQ-05 — Interview scope:** WHEN the creator starts focused questioning, the service shall limit the interview to selected A2Z or SPINE topics.
- **E04-REQ-06 (OKR-3) — Interview cap:** WHILE an interview is active, the service shall limit it to three rounds of zero to six questions each.
- **E04-REQ-07 — Interview continuity:** WHEN the creator resumes an interview, the service shall recover current round, remaining allowance, and answered questions.
- **E04-REQ-08 — Relevant questions:** WHEN the interview proposes a question, the service shall cite the decision, source, relevance, and suggested answer.
- **E04-REQ-09 — Interview deduplication:** IF the related source and decision remain unchanged, THEN the service shall retain answered questions without asking them again.
- **E04-REQ-10 (OKR-1) — Reconnect:** WHEN a client reconnects, the service shall replay durable events from its last observed cursor.
- **E04-REQ-11 (OKR-2) — Stable operation:** WHEN an operation is resubmitted with identical input, the service shall return its existing result or state.
- **E04-REQ-12 — Known write:** IF a committed write lacks a receipt, THEN the service shall recover its receipt from verified operation ownership.
- **E04-REQ-13 — Unknown write:** IF the service cannot determine write ownership, THEN the service shall pause that step with a visible outcome-review state.
- **E04-REQ-14 — Missing history:** IF the original execution session cannot be read, THEN the service shall start a replacement using stored project memory.
- **E04-REQ-15 (OKR-3) — Late candidates:** IF a task's original revision is superseded, THEN the service shall keep its output as a candidate in its original project.
- **E04-REQ-16 — Stop request:** WHEN the creator stops a running task, the service shall retain its last durable checkpoint.

## Done when

- 通过[验收契约](../../acceptance-contract.md)中 E04 的实际入口和故障场景。
- 本 Epic 的要求、验证与父级能力标识可追踪。

## Boundaries

- 实施和验收限父级分配的 CAP-4。跨 Epic 人审与创作功能使用相同的项目和修订身份。

## References

- parent — [Initiative SPEC](../../initiative-local-01.md)
- architecture — [Architecture Spine](../../arch-spine-local-01/arch-spine-local-01.md)
- related — [要求与验收契约](../../acceptance-contract.md)

## Notes

- 2026-12-09 候选 Story 沿用父 PRD、验收契约及 Architecture Spine。保留草稿状态。

## v8 实施收口

[E04.2](tickets/story-interview.md) 与 [E04.3](tickets/story-task-recovery.md) 的已确认未派工网页入口均已验证并本地提交。C2 回执恢复与暂停差异的实际 Edge 证据已绑定交付代码。当前 Epic 保留整机重启及真实原生结果的验收边界。 [回读结论](../../review-log.md#v8-收口复核)
