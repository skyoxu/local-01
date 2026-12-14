---
epic: epic-evidence
date: 2026-12-14
verdict: accepted
criteria: declared
headless: true
---

# E09 每版都有可解释的反馈复盘

## Epic summary

[E09 每版都有可解释的反馈](epic-evidence.md) 的 2 条 Story 均已构建，pending_tickets 为空。核对 tickets.py status、find、trace 和 BMAD git_evidence。11 项要求均有映射。末段截至复盘前版本。无完整会话日志，不推断过程原因。

- [9.1 保存设计稿后查看分层与机制证据](tickets/story-evidence.md) · [记录](tickets/story-evidence-plan.md) built，`a0ac8f37b2a369f1b72d5f02ab6a101532c47ddb..7dfe4398edf4f7bb8a2e68b1142d1f1bcb22edba`，18 次提交、30 条路径。
- [9.2 机制变化后阅读支柱建议](tickets/story-pillars.md) · [记录](tickets/story-pillars-plan.md) built，`7dfe4398edf4f7bb8a2e68b1142d1f1bcb22edba..140b9eb6ba328c011245d638b4ebd1f01ccc4858`，14 次提交、33 条路径。

## Findings

### 汇总与结构

E09-REQ-01 至 07 经成功保存、同事务登记、原授权、分层和机制证据进入摘要。08 至 11 由有效机制修订、支柱评审、可选决定接至交付候选。明细及 Quick 修复见两票计划。静态 AST 核对 workbench 顶层依赖 146 模块 752 边至 150 模块 791 边，均无环。函数内延迟导入增加三对双向依赖，未见重复派工实现。界面静态相对导入 32 至 35 条，无环。45 份改动源码和测试中去空白与整行注释比较，新增 5 个六行重复片段均属 Edge 测试准备或清理，无新增十行重复。

### BMAD 对抗、边界、验证缺口与 PO 核对

以下定位对应 140b9eb。合并同因问题，保留工程复验与静态推导的区别。

1. P1 实测。[交付回执](../../../../workbench/tests/test_handoff_actions.py#L271) 并行稿只改 TXT 标题后，G2 退回决定消失。视觉延期和退回仍在。
2. P1 PO。[手改元数据](../../../../workbench/artifact_revisions.py#L60) 继承祖先修订号。导入更新 TXT 后再修订旧生成稿，可能被 [TXT 边界](../../../../workbench/gds_sources.py#L240) 直接排除。先用服务确认。
3. P1 边界。[派工判定](../../../../workbench/evidence_runtime.py#L82) 在登记缺失时只对支柱保留自动标志，机制任务可能误走手动入口。
4. P1 对抗、边界。[叙事推荐](../../../../workbench/narrative_options.py#L258) 可将绑定旧机制的迟到支柱结果按旧回执取用。需要核实当前机制和叙事资格。
5. P1 对抗、边界。[机制适配](../../../../workbench/pillars.py#L271) 仅在弃用时查重叠，整句其他字命中无法证明设计测试实际观察词。需核实有效事实及其范围。
6. P1 对抗。[未派工恢复](../../../../workbench/execution_runs.py#L317) 被无关项目修订锁住，即使输入指纹未变。只允许确认未派工且仍有原授权的精确任务重试。
7. P2 对抗。[评审输入](../../../../workbench/pillars.py#L173) 逐事实重复整行，可能超出 128 KiB。固定快照，减少重复正文。
8. P2 边界。[决定表单](../../../../workbench/web/pillar-results.js#L235) 整列重建，风险为未提交的另一条意见丢失。
9. P2 边界。[数值核实](../../../../workbench/mechanics.py#L253) 单个中文数字字形可能误伤普通词。
10. P2 验证缺口。[恢复发布](../../../../workbench/execution_runtime.py#L197) 缺机制回执恢复后不自动派支柱的专项断言。
11. P2 验证缺口。[评审确认](../../../../workbench/pillar_feedback.py#L119) 缺支柱自身发布代次与内容损坏的负例。

## Behavior verification

七阶段外审第六阶段复查保存、派工与下游消费者，第七阶段核验真实记录与失败状态。分支 local-01，初审仅本复盘草稿及保留的历史草稿在提交外。按执行记录判断，不推断先红后绿历史。

[服务 176 项](../../../../logs/local01/workflow-build/checks/E09-retro-service-140b9eb.log) 175 通过，1 失败。[定向复现](../../../../logs/local01/workflow-build/checks/E09-retro-isolate-140b9eb.log) 同样缺 return-accepted-rule。网页 34 通过，三个真实隔离 Edge 流程通过。8.2 派工 33 次，9.1 先前 7 次另加 5 次支柱，9.2 处理意见新增派工与强制阻断均为零。登录和模型响应受控，无正式账号操作。

[web](../../../../logs/local01/workflow-build/checks/E09-retro-web-140b9eb.json)、[guided_design](../../../../logs/local01/workflow-build/checks/8.2-edge-70af4f34c13a4ef7b6149bd070c0d07e.json) 含退出或回读时的 10053 日志、[save_evidence](../../../../logs/local01/workflow-build/checks/9.1-edge-3a1ffb6bfe8943768ab5424fc42232dc.json) 含退出或回读时的 10053 日志、[pillar_feedback](../../../../logs/local01/workflow-build/checks/9.2-edge-87dcd86b149e4f06af46ba9ca1144e57.json) 含退出或回读时的 10053 日志

## Previous-retro follow-through

[E08 五项](../epic-guidance/epic-guidance-retrospective.md#action-items) 已修复，复用同简报多稿场景。新增的 TXT 更新交错另查。E07 的真实双身份仍须外部证据。

## Action items

由工作台维护者按 1–11 核查并分项修复，先复现实测与高影响边界，再补反例。收尾核对同一版服务、网页及实际入口。

## Decision records

沿用 AD-6 至 AD-11，未新增 ADR。

## Acceptance verdict

rejected。初审 140b9eb 实测 G2 回执回归，跨票反例尚待处理，暂不关闭。

### 8640fa3 工程复验

accepted。保留初审失败的回执与定位。对照修复提交逐项核对。

1. b28b7ba 按实际规则内容识别 G2 退回，改标题保留，改依据解除。未授予通过资格。
2. d56cc11 [复现](../../../../logs/local01/workflow-build/checks/E09-retro-2-before.log)后按新稿保存时修订号登记，保留父稿和重放身份。
3. 61b69a6、adb3e62 独立固定自动任务，缺登记拒发，负例明确等待故障注入。
4. 2f2c6d3 先固化叙事资格再计算摘要。回读检查当前机制和发布凭据。
5. 1a93d45 适配和观察词均核实有效引用区间，允许有理由的证据不足。
6. edd5c53 同一未派工评审的授权、输入、执行器和代次仍一致时可继续。其他任务原守卫不变。
7. 77b1ccc 只发送一份正文和必要定位，保留完整快照。124 条事实共享长行的样本落入 128 KiB 内。
8. d340b65 局部更新处置，另一条未提交内容与焦点保持，跨事件不沿用。
9. cca9146 中文数词按量词与上下文识别，不把参与和陆地误作数值。规则覆盖样本，不保证任意中文语义。
10. 6e90b8c 重复核对机制暂存结果不派评审，明确重试一次才派。
11. 8640fa3 评审自身的发布、代次、正文分别损坏均不可处置。保留完好机制。

复核同一提交命令、退出码、日志散列与实测记录。隔离 Windows Edge 158、HTTP、SQLite，适配器和登录受控。209 项服务与 34 项网页通过。三条入口分别核实 8.2 原 31 次加 2 次支柱、9.1 原 7 次加 5 次支柱、9.2 六类展示和三种决定。恢复或重放没有新增调用，处理建议未改原稿，未采纳意见的强制阻断为零。10053 在关闭或重载时出现，浏览器与存储断言通过。

[service](../../../../logs/local01/workflow-build/checks/E09-final-service-8640fa3.json)、[web](../../../../logs/local01/workflow-build/checks/E09-final-web-8640fa3.json)、[guided_design](../../../../logs/local01/workflow-build/checks/8.2-edge-e05f0bb466694bc49d31be70ccfed77a.json) 含退出或回读时的 10053 日志、[save_evidence](../../../../logs/local01/workflow-build/checks/9.1-edge-ba0c272f1f864ac89403051767365cba.json)、[pillar_feedback](../../../../logs/local01/workflow-build/checks/9.2-edge-4a6b1835d48e4e8ba241c7167f6961ba.json) 含退出或回读时的 10053 日志

OKR-4、5 核对原任务恢复与同稿多版归属，OKR-6 在此仅验证建议本身零阻断。交付资格、身份及出包在 E11 继续。工程票据无本组待修项。

## Open questions

OKR-6 正式本人全链路仍属 E11 与创作者验证。

## Assumptions

按持续授权对已构建的两票复盘。限定工程验收，无真实 H1 或部署。
