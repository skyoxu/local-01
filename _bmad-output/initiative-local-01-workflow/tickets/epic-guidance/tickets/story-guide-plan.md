---
title: '从讨论和研究走到可用简报'
type: feature
ticket: '1'
created: '2026-12-13'
status: done
baseline_revision: '95ef959f29b14450e64fb3ca30a04e8bb158fcd1'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E08-REQ-01, E08-REQ-02, E08-REQ-03, E08-REQ-04, E08-REQ-05, E08-REQ-06, E08-REQ-07, E08-REQ-08, INV-1, INV-4, INV-7, INV-10, INV-11, INV-12, INV-18, OKR-4, OKR-5

**Problem:** 路由强制选派，简报缺少问答及采纳，引用报告可能不在成稿来源内。

**Approach:** 沿用主会话与 GDS 子任务，在总入口澄清、建议研究、追问和归档。

## Boundaries & Constraints

**Always:** INV-1, INV-4, INV-7, INV-10, INV-11, INV-12, INV-18。遵守[上层边界](../epic-guidance.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 不改七项原生技能，不把讨论当采纳，不泄露项目文本给公开检索。选简报生成 GDD 归 8.2，访谈归 8.3。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E08-REQ-01、E08-REQ-07、INV-7、INV-10 | 路由 | 关键词或歧义 | 显式激活才显示输入与举例 | 不自动派工 |
| E08-REQ-02、E08-REQ-03、E08-REQ-08、OKR-4、INV-12 | 续答 | 讨论或换线程 | 原问题与答案相同 | 非待答不推进 |
| E08-REQ-04、E08-REQ-05、INV-4、INV-18 | 研究 | 启用与跳过 | 缺报告只建议一次，原线程展示引用 | 不夹带私有材料 |
| E08-REQ-06、INV-1、INV-11、OKR-5 | 简报 | 玩家、循环、范围、支柱 | 采纳后按版本回读简报和引用 | 错源拒绝 |

</frozen-after-approval>

## Code Map

- workbench/web/project-chat-guide.js 与 project-chat-view.js 控制建议和发送，复用子会话暂时讨论。
- workbench/design_flow.py 与 gds_workflow.py 校验主派工和子检查点，chat_inputs.py 已冻结输入。
- workbench/gds_publications.py 核验成组来源，复用 E06 清单。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/web/project-chat-guide.js` 与 `workbench/conversation_state.py` 贯通入口提示、澄清、研究隔离、路由留存及关闭。
- [x] `workbench/design_flow.py` 与 `workbench/gds_workflow.py` 支持按需问答、修改及明确采纳，保留旧任务读取。
- [x] `workbench/gds_publications.py` 校验显式报告来源，完整回读。
- [x] `workbench/tests/guide_edge.py` 与相邻服务及浏览器测试核对矩阵、跨项目私文及原问题。

**Acceptance Criteria:**

- **E08-REQ-01 — 入口.** WHEN the operator activates design guidance, the router shall present its proposed inputs and next step.
- **E08-REQ-02 — 讨论.** WHILE the operator explores ideas, the router shall preserve the unanswered workflow question.
- **E08-REQ-03 — 继续.** WHEN the operator types continue during an unanswered step, the router shall resume only that step.
- **E08-REQ-04 — 研究提示.** WHEN the project requests research without an existing report, the router shall suggest research before briefing.
- **E08-REQ-05 — 研究续接.** WHEN research finishes, the original child conversation shall display the complete report with citations.
- **E08-REQ-06 — 简报.** WHEN the operator accepts the guided brief, the service shall save a project brief with its sources.
- **E08-REQ-07 — 派工边界.** IF ordinary chat contains a workflow keyword, THEN the assistant shall await activation before dispatching that workflow.
- **E08-REQ-08 (OKR-4) — 续答计量.** WHEN discussion ends, the verifier shall compare the active question and recorded answers with the interrupted checkpoint.

另逐行核查[原票反例与计量](story-guide.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- [x] 入口 1aceba7 和快速重开修正 23f9c88，设计与研究分开，讨论使用原聊天通道。
- [x] 77db56e 简报四项与原文采纳。直接运行保留旧模式。fa959df 只展示本代问题预览。
- [x] 17c5a23 核对明确选择的报告、来源清单以及采纳预览的原文。
- [x] 8329959 双项目 Edge，2b30276 同步旧目录的两次显式采纳。复核入口及讨论 38 项、任务和引用 30 项。双项目检查点与已答相同，恢复派工为零，首答预览两次。[Edge](../../../../../logs/local01/workflow-build/checks/8.1-edge-18f19bfc20b2496d8d957597220017e0.json) 使用真实 Edge、服务、SQLite，受控登录、搜索与模型。正式身份不在本次验证内。

复核 #1–5 对应 08d9e88、9a78693、fc26288、565018c，#6–8 对应 7d5a49e、20b09cd、f5ff527，#9–10 对应 1b80c95。十项已修，未延期。[服务 35 项](../../../../../logs/local01/workflow-build/checks/8.1-reviewed-service-1b80c95.log)、[网页 41 项](../../../../../logs/local01/workflow-build/checks/8.1-reviewed-web-1b80c95.log)、[双项目 Edge](../../../../../logs/local01/workflow-build/checks/8.1-edge-ffc236b9892341059f0fa448c34f9745.json)通过。已核对答案全文与四项决定，恢复派工零。五次真实查询构造送至受控传输，均未夹带私文。无真实外网检索、模型请求或身份联调。

## Plan Change Log

## Review Triage Log

2b30276，Quick 共十项。高 4、中 6、低 0、否定 0、未证实 0。按原入口、既有检查点与版本索引作定向修正，无新增公开接口。

1. medium / patch。conversation_state.acknowledge 在首次定位时覆写草稿槽，按线程位置过滤会保留已发内容。分开两种标识。
2. medium / patch。guideIntent 对 TXT 和“创建”放行，routes 对比较疑问优先匹配发散。模糊选择保留文字，先澄清。
3. high / patch。brief_progress.parse 只拒绝已答变空，允许单条继续指令改写其他决定。限制返回字段与步骤。
4. medium / patch。firstOffer 覆盖已完成简报后的 compose。已保存时优先建议选源。
5. medium / patch。非主线程能收到研究建议，但发送和记录都要求主线程。仅在可用入口显示。
6. high / patch。brief_sources.verify 查当前子任务，而 chat_inputs._delegation 沿替代链取原始任务。统一核对最初来源。
7. high / patch。_copy_checkpoint 改写 ID 后 _approval 无法查到旧预览。在已证实的替代链核对原事件与预览。
8. high / patch。明确选过的简报片段进入设计输入，原记录仅保存研究。核对已选简报成员，不能证明的输入拒绝。
9. medium / patch。guide_edge 仅比较答案操作标识，补核原文及四项决定。
10. medium / patch。既有合成适配器未进入实际搜索构造处，补受控传输捕获。真实账号跨项目联调按 7.1 另记。

## Design Notes

复用已有会话、原生回答和版本索引，避免为每个阶段另设路由。

## Verification

**Commands:**
- `node --test workbench/tests/project-chat-browser.test.cjs` 核查入口。
- `python -m unittest workbench.tests.test_project_chat workbench.tests.test_gds_execution` 核查任务与回执。
- `python -m workbench.tests.guide_edge` 用隔离 Edge 和受控原生答复核对完整路径。
