---
id: 2
type: story
title: "使用七项 GDS 设计工作流"
parent: epic-execution
covers: ["E02-REQ-06", "E02-REQ-07", "E02-REQ-08", "E02-REQ-09", "E02-REQ-10", "E02-REQ-11"]
okrs: ["OKR-1", "OKR-2"]
invariants: ["INV-1", "INV-3", "INV-4", "INV-6", "INV-7", "INV-10"]
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
after: [1]
refined: true
hitl: false
risk: high
---

# 使用七项 GDS 设计工作流

## Description

创作者可从一句创意开始，也可打开完整 GDD 复核，并取得与选定任务及修订对应的材料。

## Requirements

- **E02-REQ-06 — GDS discovery:** The service shall limit installed and discoverable GDS workflows to the seven entries in the design registry.
- **E02-REQ-07 — GDS invocation:** IF a direct or nested request names an excluded GDS workflow, THEN the service shall deny that dispatch.
- **E02-REQ-08 (OKR-1) — Design routing:** WHEN the creator requests design work, the service shall route the intent to the applicable allowed GDS workflow.
- **E02-REQ-09 — GDD modes:** WHEN a creator submits a complete GDD, the service shall offer validation without rewriting that source.
- **E02-REQ-10 (OKR-2) — Candidate binding:** WHEN a GDS task completes, the service shall register candidate artifacts with their original task and revision.
- **E02-REQ-11 — Optional PRD:** WHEN the creator requests an external PRD, the service shall generate it from the selected GDD revision.

## Invariants & Boundaries

- 约束 INV-1、INV-3、INV-4、INV-6、INV-7、INV-10。
- 每个可独立验证的小节通过对应核对后做一次单独本地提交，再开始下一小节。

## Verification

- E02-REQ-06。核对干净宿主和完整 GDS 宿主均只向工作台报告七项允许能力。
- E02-REQ-07。浏览器、CLI 和嵌套调用对范围外入口统一拒绝。
- E02-REQ-08。实跑三个直调和四个适配入口，检查 UX 两份输出、研究断网重试及原生步骤。
- E02-REQ-09。完整原文逐字节保留；分步问答从原生当前步骤续接；草稿按候选范围处理。
- E02-REQ-10。改稿或切换项目后补回旧任务，核对候选保留原项目、原任务与原修订。
- E02-REQ-11。选择指定 GDD 修订生成对外 PRD，核对材料绑定和历史结果。

## References

- parent — [E02 创作执行](../epic-execution.md)
- architecture — [Architecture Spine AD-3 与 AD-4](../../../arch-spine-local-01/arch-spine-local-01.md#ad-3-resume-and-write-identity)
- verification — [验收契约](../../../acceptance-contract.md)
- design — [创作者旅程与界面约束](../../../prd-local-01/prd-local-01.md)

## Notes

- E02.1 复核交接。local01-design-flow 接入真实主助手回合，输入和历史只消费已校验的项目修订结构，主助手只产出待服务核准的派工，覆盖 E02-REQ-05、INV-4、INV-10。保留工作台父级接口已有的验证。
