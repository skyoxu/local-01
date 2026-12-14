---
epic: epic-continuity
date: 2026-12-13
verdict: accepted-with-open-items
criteria: declared
headless: true
---

# E07 共享工作台可安全续作复盘

## Epic summary

[共享工作台](epic-continuity.md) 三条均已构建，pending_tickets 为空。tickets.py status、find、trace 和 BMAD git_evidence 已核实。20 项要求、上位约束、OKR-4 和 OKR-6 的贡献均有映射，无缺失计划。三段均在本地分支且无合并，末段推定至本次复盘前的版本。没有单独运行子目录及完整会话日志，不推断过程原因。

- [7.1 在共享工作台区分操作和观察](tickets/story-operator.md) · [记录](tickets/story-operator-plan.md) built，`7be72083743957cd352a9feaffc0d030af3615e5..55908556caa8a5e272570fc4c430944e0a8aeb85`，28 次提交、63 条路径。
- [7.2 重新打开时回到同一个问题](tickets/story-resume.md) · [记录](tickets/story-resume-plan.md) built，`55908556caa8a5e272570fc4c430944e0a8aeb85..0004a54ed0c64ca869de3fe1ee04c67b4da14e6f`，40 次提交、49 条路径。
- [7.3 停止或重连后核对原操作](tickets/story-reconcile.md) · [记录](tickets/story-reconcile-plan.md) built，`0004a54ed0c64ca869de3fe1ee04c67b4da14e6f..30a16332658026077270b137bcd6b3edfd991879`，55 次提交、49 条路径。

## Findings

### 结构与跨票核对

- 7be7208 至 30a1633，非测试服务模块 121 → 132、顶层导入 618 → 688，两端均无环。含延迟导入后最大互达组 62 → 78，见 [operation_access](../../../../workbench/operation_access.py#L104) 与 materials。Studio 本地静态边 28 → 30，无环，[Studio](../../../../workbench-ui/src/live/Studio.tsx) 分开挂载观察者。静态结果不代表动态依赖或性能问题，接受现有结构。
- 主聊天从 686 行拆为 400 行入口、381 行恢复和 386 行视图。[会话状态](../../../../workbench/conversation_state.py) 398 行，按读取、校验和确认分工。排除测试和生成包后，跨文件连续 8 行以上且至少 120 字符的精确重复窗口两端均为 1 处，即 codex_native:274 与 opencode_native:162 的进程清理。未评估语义近似重复，不为数量调整。
- [7.1](tickets/story-operator.md) 01–08 对应 operation_rounds、operation_access、observations、Observer 和 handoff_confirm。7.2 的 09–14 对应 conversation_state、conversation-state.js、project-chat-resume、execution_history。7.3 的 15–20 对应 execution_runs、execution_results、opencode_receipts、chat_inputs、child_evidence 与 execution-controls。均有实际消费者。工程覆盖不代替人工联合验证。

### BMAD review 与七阶段外审

以下为 30a1633 的三项审阅，共 9 个观察，按同一原因合并为六项。位置指该版本。均为立即修复，行动项对应编号。未以绿色摘要替代负向检查。

1. 对抗、边界和验证缺口共同发现 [execution_runs](../../../../workbench/execution_runs.py#L162)、[execution](../../../../workbench/execution.py#L269) 和 chat_inputs 的过期修订在排队后拒发，却可能无法退出。已有通用测试仅检查停发。普通聊天应能取消未发消息并留在原会话。
2. 边界和验证缺口共同发现 [session_replacement](../../../../workbench/session_replacement.py#L153) 首次替代因认证暂停，后续修订变化致重试拒绝，诊断未变，既无首发回执也不能重新打开。保留旧任务，要求明确重开。
3. 边界发现同文件 record_gap 仅看前一条事件。取消未发后下一条消息丢失会话，无法取出上一次确实完成的同会话证据。只能略过有未发及取消证明的操作。
4. 边界发现 [observations](../../../../workbench/observations.py#L118) 和 [navigation](../../../../workbench/navigation.py#L12) 没有按操作过滤取消记录。已取消消息的正文、附件或首条标题会进入观察页。ACCESS-02 限定已发送消息。
5. 对抗发现 [opencode_research](../../../../workbench/opencode_research.py#L55) 首轮只读探测收到 500、502 或 503，无原生会话也无恢复入口。仅限确认无副作用阶段修正。
6. 对抗发现 [conversation-state.js](../../../../workbench/web/conversation-state.js#L282) 自动保存命中 [请求限制](../../../../workbench/request_policy.py#L68) 后进入永久暂停。修正文案后仍无法保存其他草稿。需要保留限制，区分明确拒绝与结果未知。

七阶段第六阶段的交叉检查确认 1、2、3、5 涉及恢复，第 4 项影响观察范围，第 6 项影响保存。第七阶段的原先样本未覆盖这六个组合，不据此宣告验收。

## Behavior verification

实际执行 Windows Edge、配对服务和 SQLite，临时工作区与受控身份和提供方。以下日志及其命令记录核对散列、退出码及断言。

- [轮次](../../../../logs/local01/workflow-build/checks/7.1-edge-e313339ad5d949c09f940769e2f899dd.json) 本机先登、受邀先登、同时登录，单一操作人。并发写入 1 次授权成功，越权、额外派工、签认均零。
- [视图](../../../../logs/local01/workflow-build/checks/7.2-edge-090b4bf5bb794d1fbc326f3a25c8a940.json) 切换、刷新、重开和重启各取回 13 条答案，第五段换端口恢复非默认线程。新增发送、派工、回调及结果写入均零。服务日志含 WinError 10053，浏览器各阶段错误列表为空，结束码 0。
- [停止](../../../../logs/local01/workflow-build/checks/7.3-edge-8ed896021f5d48648a28d93bdd8f99fd.json) 02c65b7 到复盘前只变实施记录。聊天和研究各两组，未发显式重试 0 → 1，已发只查 1 → 1，均发布一次。CLI 先见 V1，网页 V2 正文与选择保持。服务 165、网页 68 项通过。
- [历史登录](../../../../logs/local01/workflow-build/checks/7.1-login-prior-evidence-fd2c30a.json) 仅证明 19bcc59 真实两项目三会话和七次研究操作复用一次登录。不能替代当前实际双身份验证、真实签认或整体验收。

## Previous-retro follow-through

1. 工作台维护者在长项目历史出现可复现性能问题或新增高频读者前，按 [单任务回读](../../../../workbench/execution_history.py#L115) 的调用链量测发布组查询成本。保留完整性检查。本项延期，没有因静态调用次数推断实际卡顿或增加门槛。
2. 8.2 实施者按原范围补齐“先指定同一简报、正式生成两份设计、只修订其中一份”的连贯场景。6.2 的显式后补关联只证明已保存版本的独立性。[8.2 设计文件选择](../epic-guidance/tickets/story-design.md) 已承担该项，不重复拆票。

[上轮来源](../epic-artifacts/epic-artifacts-retrospective.md#action-items)。性能问题尚无新实测依据，保留延期。第二项仍属 8.2，票据尚未启动。

## Action items

工作台实施者按上面 1 至 6 顺序分节修复并分别保留反例。分别检查修订与取消、显式替代、连续操作、观察者、预检、草稿恢复。跨票复核使用原入口并保留原始失败。第 7 项由所有者按 7.1 决定另行核实实际双身份及授权登录，不改变正式配置。

## Decision records

AD-7、AD-8 和已有 [ADR-0035](../../../../docs/adr/ADR-0035-local01-invited-access.md) 已记录边界。本轮按已有决定实施，不新增决策记录。

## Acceptance verdict

rejected。初审 30a1633 存在上述待修工程问题。OKR-4 有实际行为记录，OKR-6 仅含受控身份和既有签认拒绝，既未确认正式双身份，也未对用户项目签认。

### e474567 工程复验

accepted-with-open-items。沿用上述初审，按原编号核查六处修正及对应反例。修订变化仍可取消未发消息，替代认证中断后可明确重开，取消记录既不掩盖上次有效回执也不进入观察视图。只读探测失败和发送结果未知分开。修改被拒的草稿可再次保存，保存前不能发送。

1. a8c389d · [E07-1-after-147041a.log](../../../../logs/local01/workflow-build/checks/E07-1-after-147041a.log)
2. a725b7e · [E07-2-after-a8c389d.log](../../../../logs/local01/workflow-build/checks/E07-2-after-a8c389d.log)
3. 00c28cd · [E07-3-after-a725b7e.log](../../../../logs/local01/workflow-build/checks/E07-3-after-a725b7e.log)
4. bc5e42d · [E07-4-after-00c28cd.log](../../../../logs/local01/workflow-build/checks/E07-4-after-00c28cd.log)
5. 88a4f3d · [E07-5-after-bc5e42d.log](../../../../logs/local01/workflow-build/checks/E07-5-after-bc5e42d.log)
6. e474567 · [E07-6-after-88a4f3d.log](../../../../logs/local01/workflow-build/checks/E07-6-after-88a4f3d.log)
- [E07-final-service-e474567.log](../../../../logs/local01/workflow-build/checks/E07-final-service-e474567.log)
- [E07-final-web-e474567.log](../../../../logs/local01/workflow-build/checks/E07-final-web-e474567.log)
- [7.1-edge-b20b1a204bc14ade8cfbff38c75bc221.json](../../../../logs/local01/workflow-build/checks/7.1-edge-b20b1a204bc14ade8cfbff38c75bc221.json) 单一操作人，成功写入一次，越权、额外派工与签认均零。
- [7.2-edge-d16c3f4d2c1e476fb54e45200b445e4f.json](../../../../logs/local01/workflow-build/checks/7.2-edge-d16c3f4d2c1e476fb54e45200b445e4f.json) 五次恢复无副作用。服务记录 10053 连接中断，浏览器错误为空，全部断言完成。
- [7.3-edge-c89484a3438f4241bf05dc1a219a8999.json](../../../../logs/local01/workflow-build/checks/7.3-edge-c89484a3438f4241bf05dc1a219a8999.json) Edge 和 CLI 同步四组聊天与研究。确认未发 0 → 1，可能已发 1 → 1，均发布一次，无事件重放，V1 回执未改 V2 选择。

服务 161 项、网页 66 项通过。三份报告使用隔离工作区、受控身份和模型。第 1 至 6 项工程问题关闭。第 7 项正式身份联调仍待所有者核实，本次工程决定不代表该项通过。

## Open questions

实际授权身份和所有者绑定仍须本人核实，见 [7.1 的人工验收](tickets/story-operator.md)。全流程签认和交付归 E11。

## Assumptions

按用户持续实施授权选择 epic-continuity 文件夹，无未构建票据。六项修正提议按已批范围实施，第七项人工联调保留。无新增决策。未推送、合并或发布。
