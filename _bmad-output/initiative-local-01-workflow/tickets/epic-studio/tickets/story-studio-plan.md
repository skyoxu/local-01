---
title: '在三栏工作台找到并继续流程'
type: feature
ticket: '1'
created: '2026-12-14'
status: done
baseline_revision: '5dffd38d155fc643b939537695cbb3545f065956'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E10-REQ-01, E10-REQ-02, E10-REQ-03, E10-REQ-04, E10-REQ-05, E10-REQ-06, E10-REQ-07, E10-REQ-08, E10-REQ-09, INV-1, INV-3, INV-4, INV-12, INV-13, OKR-4, OKR-6

**Problem:** 旧工作台进度仍按十四步判断，讨论子任务缺独立停止，部分阶段会锁输入或影响草稿。

**Approach:** 保留现有 Studio 组件和受限服务。按所选稿投影七项或八项，用原生任务与操作代次同步主子两栏的正文、反馈、停止及恢复。

## Boundaries & Constraints

**Always:** INV-1, INV-3, INV-4, INV-12, INV-13。遵守[上层边界](../epic-studio.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不把关闭当取消，不猜测派工结果，不使旧版本进度生效。观察者不修改，受限时操作人仍能编辑。引用与自动取材留给 10.2、10.3，交付操作留 E11。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E10-REQ-01、E10-REQ-03、INV-13、OKR-6 | 入口 | 无项目、仅移除、有可见项目 | 正确弹窗、三栏默认摘要与完整导航 | 观察只读，移除不删文件 |
| E10-REQ-02、INV-1 | 流程 | 切稿、同修订不同版本、启用或拒绝叙事 | 默认七步，启用后八步重新编号，行为和进度按选稿 | 缺证据不标完成，未运行不假装进行 |
| E10-REQ-04、INV-4 | 分支 | 选历史主回复 | 只到该回复，图标与初名准确 | 不复制子会话、后文、激活和未决任务 |
| E10-REQ-05、E10-REQ-06、E10-REQ-08 | 主子编辑 | 并发分段、追问、发送期间输入及 TXT | 各自正文和反馈先于完成，输入保留，独立发送 | 非 TXT 两侧拒绝，受限说明原因 |
| E10-REQ-07、E10-REQ-09、INV-3、OKR-4 | 停止 | 关子面板、重开、中途停止 | 只停选中任务，主任务继续，原处可见状态和下一步 | 未发送与可能已发区分，迟到不串 |
| E10-REQ-03、E10-REQ-07、INV-12 | 恢复 | 切项目、空草稿、刷新与重连 | 恢复原状态，首次核验空闲时定位 | 输入、主动关闭时保留焦点、选区和关闭，无新调用 |

</frozen-after-approval>

## Code Map

- workbench/web/project-list.js projectSteps/projectProgress/bindProjectProgress 和 project-chat-guide.js designSource 需与 E08、9.1 一致。workbench-ui/src/live/Studio.tsx、Navigation.tsx、Evidence.tsx 已有导航、摘要和首次提醒。核对原生 DOM 与生成入口。
- workbench/web/project-chat-children.js 讨论循环、project-chat-grill.js 收件、project-chat-view.js closeChildren、execution-controls.js appendChatAttempt。核对 project_chat.py、execution_history.py、project_child_chat.py 的分段到原会话和停止回执。
- workbench/tests/workspace-project-selection.test.cjs 有旧十四步断言。复用 resume_edge、reconcile_edge、save_evidence_edge、guide_edge 的隔离配对路径。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/web/project-list.js` 和 `workbench-ui/src/live/Studio.tsx` 以选定 GDD 和已确认状态展示七/八步、进度、缺口及下一步。去除重复信息。只在明确启用后插入叙事。测试项目、稿件、同修订和交付未就绪。
- [x] `workbench/web/project-chat-children.js` 及服务回执接好主子并发正文、独立停止与反馈。目标和代次精确，停止不丢草稿或误让主会话重发。
- [x] `workbench/web/project-chat-grill.js` 和 `project-chat-view.js` 等保持输入与焦点，处理关闭层级、TXT 校验和恢复。核对导航、分支、菜单及三栏，保留已有正确行为并补缺。主加号只列三项。
- [x] `workbench/tests/test_studio_workflow.py`、受影响网页测试与 `workbench/tests/studio_workflow_edge.py` 覆盖矩阵和原票所有可见项，真实配对 Edge 识别分段正文、两侧任务、关闭和重连增量。

**Acceptance Criteria:**

- **E10-REQ-01 — 会话入口.** WHEN starting chat without a project, the workbench shall offer visible projects or creation when none exist.
- **E10-REQ-02 — 进度.** WHEN the active GDD changes, the navigation panel shall display the ordered stages and completion states for that version.
- **E10-REQ-03 — 布局.** WHEN the operator opens a conversation for the first time, Studio shall show the summary beside navigation and main chat.
- **E10-REQ-04 — 分支.** WHEN the operator forks a reply, the service shall copy only main conversation context through that reply.
- **E10-REQ-05 — 流式答复.** WHEN a child response begins, Studio shall stream it into the originating conversation.
- **E10-REQ-06 — 可操作.** WHILE a task is pending, Studio shall keep each operator composer editable.
- **E10-REQ-07 — 关闭.** WHEN the operator closes a child view, Studio shall return to the summary without cancelling that task.
- **E10-REQ-08 — 上传.** IF a selected attachment is not TXT, THEN the workbench shall reject it in either composer.
- **E10-REQ-09 (OKR-4) — 视图计量.** WHEN a child task stops, the verifier shall compare task states across both panels.

另逐行核查[原票反例与计量](story-studio.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- ab54036 进度与导航，5918a30 预览和停止，1e0984d 编辑和附件，47338e3 配对 Edge。独立复验通过 23 项服务、85 项网页及三组配对 Edge。逐项核对默认、无可见项目、分支、首核验焦点和选区、并发分段及停止、重放与重连。使用受控原生执行与分支和隔离材料，真实 Windows Edge、配对、HTTP、SQLite。[service](../../../../../logs/local01/workflow-build/checks/10.1-accept-service-47338e3.json)、[web](../../../../../logs/local01/workflow-build/checks/10.1-accept-web-47338e3.json)。[10.1-navigation-ef18212d32544010a5d8c81634796fdd.json](../../../../../logs/local01/workflow-build/checks/10.1-navigation-ef18212d32544010a5d8c81634796fdd.json)、[10.1-evidence-740514f06bd04514a3fb4ac55c65a52a.json](../../../../../logs/local01/workflow-build/checks/10.1-evidence-740514f06bd04514a3fb4ac55c65a52a.json)、[10.1-streams-ef8f9ba49e3f40c9bd27f95a16947c1f.json](../../../../../logs/local01/workflow-build/checks/10.1-streams-ef8f9ba49e3f40c9bd27f95a16947c1f.json)

复核 391e97b。492e86c 保留委派身份与并行独立性，8623a09 延迟访谈答复跨刷新保留新输入，9ace5c9 访谈不再被临时讨论暂停锁住，e7f2dbc 区分浏览稿与生成稿，391e97b 读取真实同版交付回执。交付操作仍交 E11。

同版通过 24 项服务检查、121 项网页检查及三组隔离配对 Edge。服务重启后五项增量为零。登录、模型和原生分支受控，无真实签认。[10.1-reviewed-service-391e97b.json](../../../../../logs/local01/workflow-build/checks/10.1-reviewed-service-391e97b.json)、[10.1-reviewed-web-391e97b.json](../../../../../logs/local01/workflow-build/checks/10.1-reviewed-web-391e97b.json)、[10.1-navigation-b44d1e524bb441a5923ec8fd5b2b0345.json](../../../../../logs/local01/workflow-build/checks/10.1-navigation-b44d1e524bb441a5923ec8fd5b2b0345.json)、[10.1-evidence-2fdbddc570254f31a1d4d3d5661cbb45.json](../../../../../logs/local01/workflow-build/checks/10.1-evidence-2fdbddc570254f31a1d4d3d5661cbb45.json)、[10.1-streams-2bf9256e83454eebaa1e91b9af54a417.json](../../../../../logs/local01/workflow-build/checks/10.1-streams-2bf9256e83454eebaa1e91b9af54a417.json)

## Plan Change Log

## Review Triage Log

47338e3，Quick 5 项，3 高、2 中。回读相邻控制器与服务后均按原合同补防护。

1. high / patch。delegated_brief 比较含实时进度的整份 draft，会让同稿并行体验设计在叙事完成后误报变更。仍须验证完整身份。
2. high / patch。grill 发送中继续输入缺少可恢复操作关联，恢复时易被按已消费草稿清除。
3. medium / patch。阶段访谈回答应独立判断可发性，不应受暂停的临时讨论所限。
4. high / patch。缓存 flowSource 与手动切换或新稿的实际核验源可分离，必须避免把两稿并置为当前。
5. medium / patch。保留已有同版回执的只读状态，操作仍交 E11。旧签认可见不代表获得新签资格。

## Design Notes

最新闭合 E07 至 E09 复用范围以实际回执为准。旧证据不重复跑无影响部分。使用实际 Studio 生成入口和隔离项目，明确受控适配器。不动正式账户、项目或服务。代码与测试遵循根规则。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_studio_workflow workbench.tests.test_project_chat_branch workbench.tests.test_conversation_state` 入口与隔离。
- `node --test --test-concurrency=1 workbench/tests/workspace-project-selection.test.cjs workbench/tests/project-chat-browser.test.cjs workbench/tests/conversation-state.test.cjs` 进度与聊天。
- `python -m workbench.tests.studio_workflow_edge` 真实双栏操作、停止、恢复、导航和分支。
