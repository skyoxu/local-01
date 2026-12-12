---
id: 2
type: story
title: "创作者签认并独立导出"
parent: epic-handoff
covers: ["E05-REQ-05", "E05-REQ-06", "E05-REQ-07", "E05-REQ-08", "E05-REQ-09", "E05-REQ-10"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-1", "INV-2", "INV-5", "INV-8", "INV-9"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [1]
refined: true
hitl: true
risk: high
---

# 创作者签认并独立导出

## Description

创作者签认并独立导出，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E05-REQ-05 (OKR-2) — Compare at confirmation:** WHEN a creator confirms, the service shall verify the submitted review identity against the current eligible portfolio in the confirmation transaction.
- **E05-REQ-06 — Reject stale review:** IF the reviewed portfolio changed, THEN the service shall show its difference and request renewed review.
- **E05-REQ-07 — Confirmation record:** WHEN H1 succeeds, the service shall record the creator, time, seen revision, and immutable snapshot reference.
- **E05-REQ-08 (OKR-1) — Stable export:** WHEN the creator exports H1, the service shall return the original design and machine-readable decision for that snapshot.
- **E05-REQ-09 (OKR-3) — Independent reader:** WHEN a recipient opens the handoff, the recipient shall identify the confirmed design and decision using delivery files alone.
- **E05-REQ-10 — Handoff diagnostics:** IF a required handoff item is missing, THEN the reader shall report the missing item.

## Invariants & Boundaries

约束 INV-1、INV-2、INV-5、INV-8、INV-9。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

开发测试复核旧修订与重复确认守卫、稳定包和独立接收方读出及缺失诊断。真实 H1 由创作者在所见组合上决定，Local 02 自行承担 ADR 与 H2。

## References

- parent — [Epic](../epic-handoff.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E05.2](../../../acceptance-contract.md)

## v8 历史导出独立性

`a1d51f3` 允许当前草稿审阅失败时用已选项目和历史确认 ID 下载，仍核对工作区、项目、确认 ID、ZIP 结构和 SHA-256。7 项浏览器导出、13 项网页签认守卫和 5 项 Windows 导出回归通过。较早的实际 Edge 下载验证合成 v3 可在 v4 草稿时与 CLI 同字节。此次审阅失败分支已有浏览器脚本验证，既有历史夹具的工作区占用使该分支的实际 Edge 补验未运行。正式 H1 和真实材料首次导出由创作者完成。 [集中证据与边界](../../../review-log.md#v8-收口复核)
