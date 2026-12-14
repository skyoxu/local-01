---
id: 1
type: story
title: "在共享工作台区分操作和观察"
parent: epic-continuity
covers: [E07-REQ-01, E07-REQ-02, E07-REQ-03, E07-REQ-04, E07-REQ-05, E07-REQ-06, E07-REQ-07, E07-REQ-08]
okrs: [OKR-6]
invariants: [INV-1, INV-2, INV-6, INV-13, INV-14]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: ['6.2']
refined: true
hitl: true
risk: high
---

# 在共享工作台区分操作和观察

## Description

由本人准备两个已授权身份，核对同一工作区的轮次、观察限制与登录复用。

## Requirements

- **E07-REQ-01 — 单一轮次.** WHEN the first authenticated participant enters a new round, the service shall reserve operation rights for that identity.
- **E07-REQ-02 — 只读浏览.** WHILE an observer browses, the service shall expose published progress without changing shared state.
- **E07-REQ-03 — 轮次交接.** WHEN the authenticated operator explicitly ends the round, the service shall open the next round for a new login.
- **E07-REQ-04 — 拒绝转权.** IF the operator disconnects or expires, THEN the service shall preserve that reservation until explicit authenticated release.
- **E07-REQ-05 — 写入检查.** IF an observer requests editing, selection, preflight or dispatch, THEN the service shall reject it.
- **E07-REQ-06 — 拒绝代签.** IF the caller has no valid signed-in session, THEN every H1 entrance shall refuse confirmation.
- **E07-REQ-07 — 登录复用.** WHEN an authorized project task starts, OpenCode shall reuse the workspace login within that task’s isolated session.
- **E07-REQ-08 (OKR-6) — 身份计量.** WHEN two identities enter concurrently, the verifier shall count operators and unauthorized writes across both entrances.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-2 — Human confirmation、INV-6 — Bounded permissions、INV-13 — 单人操作、INV-14 — 本人签认。

先按 ADR-0035 的原限制核对受邀测试条件，补记本轮权限决定。核对两项目 OpenCode 聊天和研究复用一次登录，GPT‑6.2 Sol 会话互异，无新增登录提示。凭据不入证据，受邀端仍不能管理邀请。工作台使用各入口的有效登录，保留签认会话与所见版本的绑定。

## Verification

使用本机 Edge、受邀 Edge 与服务回执核对下表。人工部分须单列证据，受控样本不能代替真实操作。对应 AC-11、AC-19、AC-21。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E07-REQ-02、E07-REQ-05 | 切换到观察端，刷新、跨项目和主子会话浏览 | 明示“只读观察”，无接管入口。编辑控件禁用并说明原因。草稿不串项目，不对观察端公开。 | 双端界面和存储核对 |
| E07-REQ-06 | 预审已通过。受邀者和观察者分别核实所见版本 | 登录有效即可明确确认。记录实际签认登录标识，同组合至多一个决定。 | 入口与回执反查 |
| E07-REQ-01、E07-REQ-04、E07-REQ-08 | 两身份先后或同时登录，原操作人离线后返回 | 只有一个编辑身份。观察者可签认和导出，不能接管，重连后原人恢复。邀请管理仅本机可用。 | 正向回读 |
| E07-REQ-05、E07-REQ-06 | 观察者改选或预审、登录过期、尝试借用另一会话的确认 | 服务拒绝，不调用模型，不新增 H1。 | 反例与状态前后对照 |
| E07-REQ-01、E07-REQ-03、E07-REQ-04、E07-REQ-08 | 在已授权隔离环境交换两个身份的登录顺序，比较同时登录、原人掉线、过期和显式结束。 | 同一时刻仅一名操作人。掉线、刷新或过期后观察者仍不可接管。仅有效原身份可恢复或明确结束。新一轮重新登录后再裁定。 | 入口与记录对照 |
| E07-REQ-02、E07-REQ-05、E07-REQ-06 | 使用观察身份查看已发送主子消息、进度和成果，再逐项请求发送、停止、重试、上传、编辑、移除、设置、预审、确认与导出。 | 允许浏览，不提供私密草稿，不写界面偏好。仅签认和导出允许在满足条件时独立提交。其余写入拒绝，无新增任务或模型请求。 | 边界结果核对 |
| E07-REQ-07 | 复用一次已登录的 OpenCode，分别在两个项目建立新聊天和研究。 | 均不重复显示登录按钮。实际模型为 GPT‑6.2 Sol。原生会话、任务目录和结果分开，原生登录状态只读核对。 | 实际入口和会话归属 |
| E07-REQ-01、E07-REQ-03、E07-REQ-05 | 在受控环境将同一轮已受理的普通写入和待派工任务停在提交前，让操作人明确结束，再开启新轮。 | 结束先完成时，原请求既不能越轮写入也不能新派工。若写入先提交则只保留该次结果。原任务回执不可变成新轮决定。 | 并发顺序与操作记录 |
| E07-REQ-01、E07-REQ-02、E07-REQ-05 | 在受控网关样本中移除可信的受邀身份传递，分别读取项目和提交普通写请求。 | 两者均拒绝，不能回落到本机身份。无项目数据、额外授权、写入或派工。真实本机配对仍可独立工作。 | AD-7 双入口对照 |

Verify: 两个已授权身份进入同一工作区，确认仅一人操作，掉线不转权，无资格确认被拒且无新增签认。

## References

- parent — [所属 Epic](../epic-continuity.md#requirements)，切片 7.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-continuity.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，ACCESS-01 ACCESS-02 ACCESS-03，AC-11 AC-19 AC-21。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，7.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#workspace)。

## Notes

- Decision: 2026-12-13 OQ-5 按既定隔离范围启动。使用经本机配对或授权 CLI 认证的本机工作区操作身份，受邀操作身份由网关核实并独立保留。两类入口不凭同名、首登或宿主账号合并，不由入口推断所有者。仅原操作人明确结束才重新裁定。
- 2026-12-14 OQ-5 已由用户决定。按[验收合同](../../../acceptance-contract.md)使用所有有效登录，不另登记所有者。受控身份不能证明真实公网联调。
- Decision: 2026-12-13 规划建议高风险。角色误认会让观察者改动整个工作区。额外核对已撤销资格的受邀测试会话即使持有旧视图，也不能重新取得读写权。使用受控身份样本，不改真实名单。
