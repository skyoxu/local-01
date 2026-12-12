---
id: 3
type: story
title: "运行并展开 G1 至 G4 核验"
parent: epic-design-review
covers: ["E03-REQ-08", "E03-REQ-09", "E03-REQ-10", "E03-REQ-11", "E03-REQ-12", "E03-REQ-13"]
okrs: ["OKR-1", "OKR-3"]
invariants: ["INV-1", "INV-5"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [2]
refined: true
hitl: false
risk: high
---

# 运行并展开 G1 至 G4 核验

## Description

运行并展开 G1 至 G4 核验，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E03-REQ-08 (OKR-1) — G1 structure:** WHEN the creator checks structure, the checker shall report required material and unresolved references with source positions.
- **E03-REQ-09 — G2 references:** WHEN the creator checks consistency, the checker shall compare scoped definitions and consuming terms against their authority.
- **E03-REQ-10 (OKR-3) — G3 behavior:** WHEN the creator checks behavior, the checker shall report matched paths, covered defaults, and demonstrated unreachable promises.
- **E03-REQ-11 — G4 calculation:** WHEN the creator checks compound values, the checker shall recompute outcomes from declared inputs and ordered calculation steps.
- **E03-REQ-12 — Applicability:** WHEN a layer does not apply, the checker shall record the reason for excluding that layer from the count.
- **E03-REQ-13 — Rule tables:** WHEN the design needs shared values, ordered branches, or compound values, the workbench shall expose the applicable DBT, RT, or LED evidence.

## Invariants & Boundaries

约束 INV-1、INV-5。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

核对 G1 断链、G2 共享值冲突、G3 满包兜底遮挡、G4 上限 10 已有 9 奖励 3 后实际到账 1。同步核对适用性及过期证据不进入通过数。

## References

- parent — [Epic](../epic-design-review.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E03.3](../../../acceptance-contract.md)
