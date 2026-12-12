---
id: 3
type: story
title: "恢复后台任务与写入结果"
parent: epic-recovery
covers: ["E04-REQ-10", "E04-REQ-11", "E04-REQ-12", "E04-REQ-13", "E04-REQ-14", "E04-REQ-15", "E04-REQ-16"]
okrs: ["OKR-1", "OKR-2", "OKR-3"]
invariants: ["INV-1", "INV-3", "INV-4", "INV-5", "INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [2]
refined: true
hitl: false
risk: high
---

# 恢复后台任务与写入结果

## Description

恢复后台任务与写入结果，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E04-REQ-10 (OKR-1) — Reconnect:** WHEN a client reconnects, the service shall replay durable events from its last observed cursor.
- **E04-REQ-11 (OKR-2) — Stable operation:** WHEN an operation is resubmitted with identical input, the service shall return its existing result or state.
- **E04-REQ-12 — Known write:** IF a committed write lacks a receipt, THEN the service shall recover its receipt from verified operation ownership.
- **E04-REQ-13 — Unknown write:** IF the service cannot determine write ownership, THEN the service shall pause that step with a visible outcome-review state.
- **E04-REQ-14 — Missing history:** IF the original execution session cannot be read, THEN the service shall start a replacement using stored project memory.
- **E04-REQ-15 (OKR-3) — Late candidates:** IF a task's original revision is superseded, THEN the service shall keep its output as a candidate in its original project.
- **E04-REQ-16 — Stop request:** WHEN the creator stops a running task, the service shall retain its last durable checkpoint.

## Invariants & Boundaries

约束 INV-1、INV-3、INV-4、INV-5、INV-8。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

实测关页与重启、游标回放、停与恢复、同操作重试、写回执丢失与归属未知、缺会话历史及旧修订迟到候选。

## References

- parent — [Epic](../epic-recovery.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E04.3](../../../acceptance-contract.md)

## v8 收口记录

- C2 已纳入 `6f4eb3d`。该提交的五个产品文件与原真实 Edge 核对时一致。确证落盘的原回执找回一次，原文件 130 字节与摘要保持一致。变更目标保留 53 字节原件和两份摘要，仍暂停待核对。4 项浏览器脚本和 17 项 Windows 定向测试通过。
- E2 的已确认未派工替代任务重开已纳入 `51e5d19`。4 项浏览器脚本和 10 项服务定向测试通过。正式启动器配对后的实际 Edge 中，旧替代任务留在原历史，新替代任务按第 0 代原关联单独登记并完成，替代返回使用受控回包。D2 原有迟到候选实测仍适用。
- C2 原配对阻塞已经清除，实施完成并进入验收复核。整机重启和真实原生替代终态按验收契约保留证据范围。 [集中证据与边界](../../../review-log.md#v8-收口复核)
