---
type: epic
title: "E05 人审与交付"
parent: initiative-local-01
covers: ["CAP-5","E05"]
okrs: ["OKR-1","OKR-2","OKR-3"]
invariants: ["INV-1","INV-2","INV-5","INV-8","INV-9"]
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md","_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
refined: true
risk: high
---

# E05 人审与交付

## Description

交付所见版本签认和独立读取的快照。

## Outcome

创作者能通过本 Epic 对应的实际入口取得可核对的结果。

## OKRs

对应 OKR-1、OKR-2、OKR-3，以父级度量为准。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-2 — Human confirmation.** The service shall require explicit creator confirmation of the current eligible reviewed revision for H1.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-9 — Immutable handoff.** The service shall export the original contents and decision for the requested confirmed snapshot.

## Requirements

- **E05-REQ-01 (OKR-1) — Review materials:** WHEN the creator opens a review, the service shall display the complete current portfolio and its difference from the last confirmation.
- **E05-REQ-02 (OKR-3) — Eligibility:** IF required material, current passing evidence, or pillar disposition is missing, THEN the service shall withhold H1 eligibility.
- **E05-REQ-03 — Return item:** WHEN the creator returns an item, the service shall record the item, reason, person, and reviewed revision.
- **E05-REQ-04 — Deferred observation:** WHEN a permissible detail is deferred, the service shall record its owner and next verification action.
- **E05-REQ-05 (OKR-2) — Compare at confirmation:** WHEN a creator confirms, the service shall verify the submitted review identity against the current eligible portfolio in the confirmation transaction.
- **E05-REQ-06 — Reject stale review:** IF the reviewed portfolio changed, THEN the service shall show its difference and request renewed review.
- **E05-REQ-07 — Confirmation record:** WHEN H1 succeeds, the service shall record the creator, time, seen revision, and immutable snapshot reference.
- **E05-REQ-08 (OKR-1) — Stable export:** WHEN the creator exports H1, the service shall return the original design and machine-readable decision for that snapshot.
- **E05-REQ-09 (OKR-3) — Independent reader:** WHEN a recipient opens the handoff, the recipient shall identify the confirmed design and decision using delivery files alone.
- **E05-REQ-10 — Handoff diagnostics:** IF a required handoff item is missing, THEN the reader shall report the missing item.

## Done when

- 通过[验收契约](../../acceptance-contract.md)中 E05 的实际入口和故障场景。
- 本 Epic 的要求、验证与父级能力标识可追踪。

## Boundaries

- 实施和验收限父级分配的 CAP-5。跨 Epic 人审与创作功能使用相同的项目和修订身份。

## References

- parent — [Initiative SPEC](../../initiative-local-01.md)
- architecture — [Architecture Spine](../../arch-spine-local-01/arch-spine-local-01.md)
- related — [要求与验收契约](../../acceptance-contract.md)

## Notes

- 2026-12-09 候选 Story 沿用父 PRD、验收契约及 Architecture Spine。保留草稿状态。

## v8 实施收口

[E05.2](tickets/story-confirm-export.md) 的历史快照下载已与当前草稿审阅解耦。固定确认、原包读取和历史 ZIP 已验证，正式 H1 与真实材料首次导出由创作者完成。 [回读结论](../../review-log.md#v8-收口复核)
