---
id: 1
type: story
title: "呈现可签认的实际组合"
parent: epic-handoff
covers: ["E05-REQ-01", "E05-REQ-02", "E05-REQ-03", "E05-REQ-04"]
okrs: ["OKR-1", "OKR-3"]
invariants: ["INV-1", "INV-2", "INV-5", "INV-8", "INV-9"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: ["3.3", "4.3"]
refined: true
hitl: false
risk: high
---

# 呈现可签认的实际组合

## Description

呈现可签认的实际组合，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E05-REQ-01 (OKR-1) — Review materials:** WHEN the creator opens a review, the service shall display the complete current portfolio and its difference from the last confirmation.
- **E05-REQ-02 (OKR-3) — Eligibility:** IF required material, current passing evidence, or pillar disposition is missing, THEN the service shall withhold H1 eligibility.
- **E05-REQ-03 — Return item:** WHEN the creator returns an item, the service shall record the item, reason, person, and reviewed revision.
- **E05-REQ-04 — Deferred observation:** WHEN a permissible detail is deferred, the service shall record its owner and next verification action.

## Invariants & Boundaries

约束 INV-1、INV-2、INV-5、INV-8、INV-9。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

浏览器或 CLI 重开时保持待审差异；核对完整组合、当前证据、异常阻断、退回理由及可延期事项。

## References

- parent — [Epic](../epic-handoff.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E05.1](../../../acceptance-contract.md)
