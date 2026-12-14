---
id: 2
type: story
title: "重新打开时回到同一个问题"
parent: epic-continuity
covers: [E07-REQ-09, E07-REQ-10, E07-REQ-11, E07-REQ-12, E07-REQ-13, E07-REQ-14]
okrs: [OKR-4]
invariants: [INV-1, INV-3, INV-8, INV-11, INV-12, INV-13]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1, '6.1']
refined: true
hitl: false
risk: high
---

# 重新打开时回到同一个问题

## Description

保存待答步骤和独立界面状态。在研究、普通会话和项目间往返后继续原步骤。

## Requirements

- **E07-REQ-09 — 独立状态.** WHEN an operator changes views, the service shall preserve the active skill and panel selection per project and main conversation.
- **E07-REQ-10 — 恢复草稿.** WHEN a composer reopens, the workbench shall restore its text and references independently of panel visibility.
- **E07-REQ-11 — 恢复实例.** WHEN reconnecting after restart, the workbench shall display the recorded checkpoint without new dispatch.
- **E07-REQ-12 — 显式关闭.** WHEN the operator explicitly closes a skill, the workbench shall remember that choice independently of draft text.
- **E07-REQ-13 — 失效.** IF an original session is unavailable, THEN the workbench shall identify it as unavailable before offering a replacement.
- **E07-REQ-14 (OKR-4) — 恢复计量.** WHEN recovery ends, the verifier shall compare checkpoint identity and model request counts against the prior session.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-8 — Idempotent writes、INV-11 — 版本归属、INV-12 — 恢复无副作用、INV-13 — 单人操作。

用已有固定输入和隔离工作区实际服务重启验证，分别记录刷新、重开与服务重启。无需重启正式环境。

## Verification

使用Edge 重开与服务检查点核对下表。对应 AC-04、AC-08。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-09、E07-REQ-10、E07-REQ-11 | 一个空草稿，一个带引用草稿，切换后刷新并重新连接 | 分别恢复激活态、标签、问题、草稿及来源。主动关闭优先，新增调用为零。 | 正向回读 |
| E07-REQ-13 | 原生会话不可读或来源已失效 | 说明缺口并保留可恢复内容。替代会话须明示且不自动派工。 | 反例与状态前后对照 |
| E07-REQ-09、E07-REQ-10、E07-REQ-12 | 两个项目同名主会话，各有未完成实例。分别留空正文与带正文、引用的主子草稿。关闭 Skill，再依次切项目、刷新、关闭重开、服务重连。 | 按项目和会话恢复路由讨论态、关闭偏好、右栏和标签。正文、引用、原生会话、问题、已答内容与固定输入各归其位。相同 Skill 再次选择时可区分多个实例。 | 入口与记录对照 |
| E07-REQ-13 | 其他标签已更新选择，旧页面试图写回。另测已失效输入。 | 不覆盖新选择。保留能恢复的内容，说明缺失及重选方式。对照任务、事件和调用，恢复新增消息、派工、Hook 及模型请求均为零。 | 边界结果核对 |
| E07-REQ-11、E07-REQ-14 | 从待答状态依次切项目、刷新、重开及重启隔离服务后重新连接。 | 问题、已答内容、输入版本和原生标识分别相同。新增发送、派工、Hook 与模型调用各为零。 | 逐次比较游标与计数 |
| E07-REQ-09、E07-REQ-10、E07-REQ-12、E07-REQ-14 | 同项目两条主会话分别留不同待答问题、引用和草稿，选择不同标签并在其中一条关闭 Skill。切回、刷新再重开。 | 两条会话各自恢复原问题、引用、草稿、标签及关闭选择。恢复不产生发送、派工、Hook 或模型请求。 | 核对项目与主会话成对标识、前后计数 |
| E07-REQ-09、E07-REQ-10、E07-REQ-12 | 两标签持有相同状态修订，新标签关闭 Skill，旧标签带未发正文按旧修订保存。 | 服务拒绝旧修订，旧页保留本地未发内容并明确提示刷新。不覆盖关闭状态，区别于输入来源失效。 | 对照服务快照和旧页编辑框 |

Verify: 在隔离环境重启服务，再重开含待答和草稿的会话。切换项目，比较原问题、关闭选择与新增调用数。

## References

- parent — [所属 Epic](../epic-continuity.md#requirements)，切片 7.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-continuity.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，STATE-01 STATE-02 STATE-03，AC-04 AC-08。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，7.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#resume)。

## Notes

- Decision: 2026-12-13 规划建议高风险。草稿串写会破坏待答进度。额外核对两个标签相反顺序保存、关闭与恢复时，旧标签不能复活已关闭的 Skill。
