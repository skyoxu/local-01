---
id: 2
type: story
title: "定向访谈可暂停恢复"
parent: epic-recovery
covers: ["E04-REQ-05", "E04-REQ-06", "E04-REQ-07", "E04-REQ-08", "E04-REQ-09"]
okrs: ["OKR-3"]
invariants: ["INV-1", "INV-3", "INV-4", "INV-5", "INV-8"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [1]
refined: true
hitl: false
risk: high
---

# 定向访谈可暂停恢复

## Description

定向访谈可暂停恢复，使创作者通过本地工作台核对相应设计状态或交付依据。

## Requirements

- **E04-REQ-05 — Interview scope:** WHEN the creator starts focused questioning, the service shall limit the interview to selected A2Z or SPINE topics.
- **E04-REQ-06 (OKR-3) — Interview cap:** WHILE an interview is active, the service shall limit it to three rounds of zero to six questions each.
- **E04-REQ-07 — Interview continuity:** WHEN the creator resumes an interview, the service shall recover current round, remaining allowance, and answered questions.
- **E04-REQ-08 — Relevant questions:** WHEN the interview proposes a question, the service shall cite the decision, source, relevance, and suggested answer.
- **E04-REQ-09 — Interview deduplication:** IF the related source and decision remain unchanged, THEN the service shall retain answered questions without asking them again.

## Invariants & Boundaries

约束 INV-1、INV-3、INV-4、INV-5、INV-8。每个可独立验证的小节通过对应核对后单独本地提交。

## Verification

实测开关默认关闭、三轮各 0 至 6、单次最多 18、继续第 2 轮 4/6，不重复已答，跨多个访谈允许项目累计超过 100。

## References

- parent — [Epic](../epic-recovery.md)
- architecture — [Architecture Spine](../../../arch-spine-local-01/arch-spine-local-01.md)
- verification — [验收契约 E04.2](../../../acceptance-contract.md)

## v8 原会话未派工重试

`bc1af83` 让网页采用服务核对的重试资格和所见代次。1 项浏览器脚本和 36 项 Windows 访谈回归通过。正式启动器配对后的实际 Edge 对原任务重试一次，同一测试会话从第 0 代到第 1 代，第一轮由 0 问到 2 问，适配器使用受控回包。真实模型提问的证据单列。 [集中证据与边界](../../../review-log.md#v8-收口复核)

## Windows 整机重启补验

产品基线 `9d31e69` 在 chatgptPC 实际重启。正式 CLI 重开同一工作区及项目，保留草稿 v4、已跳过的研究和第 2 轮四条答案。对已确认未派发的原任务执行一次 `recover-dispatch`，原任务与操作身份相同，代次从 0 到 1，新增问题恰好两条，既有十条答案均未改变。执行器与输入为合成样本。实际浏览器及 H1 跨重启组合验收单列。 [恢复结果](../../../../../logs/local01/verification/v8-machine-reboot-9d31e69-fixture/after-reboot.json)
