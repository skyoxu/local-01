---
id: 2
type: story
title: "核对 SPINE 支柱与视觉"
parent: epic-design-review
covers: ["E03-REQ-05", "E03-REQ-06", "E03-REQ-07"]
okrs: ["OKR-3"]
invariants: ["INV-1", "INV-5"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [1]
refined: true
hitl: false
risk: high
---

# 核对 SPINE 支柱与视觉

## Description

核对 SPINE 支柱与视觉，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E03-REQ-05 (OKR-3) — Pillar critique:** WHEN the creator reviews pillars, the pillar entry shall cite individual issues, group coverage, and mechanism fit.
- **E03-REQ-06 — Pillar decisions:** WHEN the creator disposes of a pillar finding, the service shall retain the decision and reasoning for the draft.
- **E03-REQ-07 — Visual direction:** WHEN the creator reviews the design portfolio, the service shall show visual and interaction evidence for that revision.

## Invariants & Boundaries

约束 INV-1、INV-5。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

验证 SPINE 六个审查方向、预知代价与翻牌后揭示的有意张力、人工处置历史以及同修订的 GDD 或 UX 视觉证据。

## References

- parent — [Epic](../epic-design-review.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E03.2](../../../acceptance-contract.md)
