---
id: 1
type: story
title: "在三栏工作台找到并继续流程"
parent: epic-studio
covers: [E10-REQ-01, E10-REQ-02, E10-REQ-03, E10-REQ-04, E10-REQ-05, E10-REQ-06, E10-REQ-07, E10-REQ-08, E10-REQ-09]
okrs: [OKR-4, OKR-6]
invariants: [INV-1, INV-3, INV-4, INV-12, INV-13]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: ['7.3', '8.3', '9.2']
refined: true
hitl: false
risk: medium
---

# 在三栏工作台找到并继续流程

## Description

保留主会话并操作右侧摘要和子标签，在左侧看到对应设计版本的进度。

## Requirements

- **E10-REQ-01 — 会话入口.** WHEN starting chat without a project, the workbench shall offer visible projects or creation when none exist.
- **E10-REQ-02 — 进度.** WHEN the active GDD changes, the navigation panel shall display the ordered stages and completion states for that version.
- **E10-REQ-03 — 布局.** WHEN the operator opens a conversation for the first time, Studio shall show the summary beside navigation and main chat.
- **E10-REQ-04 — 分支.** WHEN the operator forks a reply, the service shall copy only main conversation context through that reply.
- **E10-REQ-05 — 流式答复.** WHEN a child response begins, Studio shall stream it into the originating conversation.
- **E10-REQ-06 — 可操作.** WHILE a task is pending, Studio shall keep each operator composer editable.
- **E10-REQ-07 — 关闭.** WHEN the operator closes a child view, Studio shall return to the summary without cancelling that task.
- **E10-REQ-08 — 上传.** IF a selected attachment is not TXT, THEN the workbench shall reject it in either composer.
- **E10-REQ-09 (OKR-4) — 视图计量.** WHEN a child task stops, the verifier shall compare task states across both panels.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-4 — Private execution detail、INV-12 — 恢复无副作用、INV-13 — 单人操作。

受限时仍可编辑并说明原因，主会话普通聊天无标签，退出 Skill 与关闭视图不同。分支不复制后续消息、子任务或激活状态。交付控制由 E11 接通。

## Verification

使用正式 Edge 的三栏和两类聊天框核对下表。对应 AC-08、AC-09、AC-18。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E10-REQ-01、E10-REQ-02、E10-REQ-03、E10-REQ-04 | 无可见项目和已有项目分别点新聊天，切换标签并从历史回复分支 | 弹窗正确，七项或八项流程状态对齐。分支仅继承选中回复及以前主对话。 | 正向回读 |
| E10-REQ-06、E10-REQ-07、E10-REQ-08 | 生成中收起面板、切标签、停止子任务或上传非 TXT | 可继续输入，不丢草稿，不误停主任务。拒绝错误附件，状态在原会话反馈。 | 反例与状态前后对照 |
| E10-REQ-01、E10-REQ-03、E10-REQ-04 | 无项目、仅有已移除项目和有项目分别点新聊天。核对 12px、折叠调宽、搜索范围、文件夹、置顶、重命名、移除确认和最近回复顺序。 | 无可见项目才进入创建，研究单选对齐。刷新重扫。分支前置图标，初名为“分支-原会话名”。正文时间、复制、分支提示齐全。无额外摘要会话。 | 入口与记录对照 |
| E10-REQ-02、E10-REQ-06、E10-REQ-07 | 从正在运行的子标签切回摘要，再关整栏。首次核验完成时分别测试空闲、输入中和已关闭。 | 首次默认摘要。仅空闲且未关闭时定位结果。星号、等宽图标位、活动绿色旋转、完成灰色删除线正确，七或八步重新编号。两侧 TXT 上传、发送和停止各自独立。 | 边界结果核对 |
| E10-REQ-05、E10-REQ-09 | 主任务和子任务并行。观察子会话流式正文，停止该任务再回读两侧。 | 首段和后续正文逐步出现在原会话。停止目标为指定子任务，主任务未被停止。隐藏再重开保留文字与状态，反馈与下一步留在原会话。 | 实际 Edge 与两份任务回执 |
| E10-REQ-03、E10-REQ-05、E10-REQ-06、E10-REQ-07 | 在主会话和子会话各发一条能分段返回的受控消息。首次核验分别在面板空闲、输入中、关闭后完成。 | 主子正文都在最终完成前逐段出现，非仅状态提示。空闲时首次定位摘要，正在输入或明确关闭时只提醒，保留焦点、光标、文字和关闭状态。 | 两个流的首段和最终内容、焦点与面板状态 |
| E10-REQ-03、E10-REQ-07、E10-REQ-09 | 在三栏主动关闭右栏，保留空草稿，切项目或重连服务后回到原会话。 | 恢复原视图、标签与空草稿，不抢开。恢复前后新增模型调用为零。 | Edge 视图与两侧调用数对照 |

Verify: 无项目和有项目时打开新聊天，检查流程、上传、停止与分支。收起再重开子面板，原输入和原任务仍在。

## References

- parent — [所属 Epic](../epic-studio.md#requirements)，切片 10.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-studio.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，UI-01 UI-02 UI-03 UI-04 FLOW-01 STATE-03，AC-08 AC-09 AC-18。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，10.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#workspace)。

## Notes

- Decision: 2026-12-13 规划建议中风险。面板抢焦点会打断输入。另用键盘检查关闭和恢复时焦点与输入框归属。
