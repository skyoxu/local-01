---
type: epic
title: "E03 设计审阅"
parent: initiative-local-01
covers: ["CAP-3","E03"]
okrs: ["OKR-1","OKR-3"]
invariants: ["INV-1","INV-5"]
sources: ["_bmad-output/initiative-local-01/initiative-local-01.md","_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md","_bmad-output/initiative-local-01/acceptance-contract.md"]
refined: true
risk: high
---

# E03 设计审阅

## Description

从同一修订提取规则并验证支柱、G1–G4。

## Outcome

创作者能通过本 Epic 对应的实际入口取得可核对的结果。

## OKRs

对应 OKR-1、OKR-3，以父级度量为准。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.

## Requirements

- **E03-REQ-01 (OKR-1) — Rules:** WHEN a GDD first forms or gameplay changes, the extractor shall produce source-linked triggers, conditions, results, and constraints.
- **E03-REQ-02 — Grouping:** WHEN rules describe one player operation, the extraction entry shall present them as one mechanism.
- **E03-REQ-03 — Unresolved input:** IF a rule detail lacks explicit source support, THEN the extraction entry shall record the unresolved detail.
- **E03-REQ-04 (OKR-3) — Targeted invalidation:** WHEN revision changes affect rule inputs, the service shall invalidate affected records and their dependents.
- **E03-REQ-05 (OKR-3) — Pillar critique:** WHEN the creator reviews pillars, the pillar entry shall cite individual issues, group coverage, and mechanism fit.
- **E03-REQ-06 — Pillar decisions:** WHEN the creator disposes of a pillar finding, the service shall retain the decision and reasoning for the draft.
- **E03-REQ-07 — Visual direction:** WHEN the creator reviews the design portfolio, the service shall show visual and interaction evidence for that revision.
- **E03-REQ-08 (OKR-1) — G1 structure:** WHEN the creator checks structure, the checker shall report required material and unresolved references with source positions.
- **E03-REQ-09 — G2 references:** WHEN the creator checks consistency, the checker shall compare scoped definitions and consuming terms against their authority.
- **E03-REQ-10 (OKR-3) — G3 behavior:** WHEN the creator checks behavior, the checker shall report matched paths, covered defaults, and demonstrated unreachable promises.
- **E03-REQ-11 — G4 calculation:** WHEN the creator checks compound values, the checker shall recompute outcomes from declared inputs and ordered calculation steps.
- **E03-REQ-12 — Applicability:** WHEN a layer does not apply, the checker shall record the reason for excluding that layer from the count.
- **E03-REQ-13 — Rule tables:** WHEN the design needs shared values, ordered branches, or compound values, the workbench shall expose the applicable DBT, RT, or LED evidence.

## Done when

- 通过[验收契约](../../acceptance-contract.md)中 E03 的实际入口和故障场景。
- 本 Epic 的要求、验证与父级能力标识可追踪。

## Boundaries

- 实施和验收限父级分配的 CAP-3。跨 Epic 人审与创作功能使用相同的项目和修订身份。

## References

- parent — [Initiative SPEC](../../initiative-local-01.md)
- architecture — [Architecture Spine](../../arch-spine-local-01/arch-spine-local-01.md)
- related — [要求与验收契约](../../acceptance-contract.md)

## Notes

- 2026-12-09 候选 Story 沿用父 PRD、验收契约及 Architecture Spine。保留草稿状态。
