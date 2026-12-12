---
id: 1
type: story
title: "从中文 GDD 提取有出处的规则"
parent: epic-design-review
covers: ["E03-REQ-01", "E03-REQ-02", "E03-REQ-03", "E03-REQ-04"]
okrs: ["OKR-1", "OKR-3"]
invariants: ["INV-1", "INV-5"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: ["2.2"]
refined: true
hitl: false
risk: high
---

# 从中文 GDD 提取有出处的规则

## Description

从中文 GDD 提取有出处的规则，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E03-REQ-01 (OKR-1) — Rules:** WHEN a GDD first forms or gameplay changes, the extractor shall produce source-linked triggers, conditions, results, and constraints.
- **E03-REQ-02 — Grouping:** WHEN rules describe one player operation, the extraction entry shall present them as one mechanism.
- **E03-REQ-03 — Unresolved input:** IF a rule detail lacks explicit source support, THEN the extraction entry shall record the unresolved detail.
- **E03-REQ-04 (OKR-3) — Targeted invalidation:** WHEN revision changes affect rule inputs, the service shall invalidate affected records and their dependents.

## Invariants & Boundaries

约束 INV-1、INV-5。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

用 A2Z safe_dial M1 和中文跨段规则在实际入口提取，核对段落、偏移、短引文和同机制归组。只改标题保留有效记录，改上限只使关联证据待复查。

## References

- parent — [Epic](../epic-design-review.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E03.1](../../../acceptance-contract.md)
