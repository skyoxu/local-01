---
title: '7.2 重新打开时回到同一个问题'
type: feature
ticket: 2
created: '2026-12-13'
status: done
baseline_revision: '55908556caa8a5e272570fc4c430944e0a8aeb85'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 5
followup_review_recommended: true
context: ["_bmad-output/initiative-local-01-workflow/DESIGN.md", "_bmad-output/initiative-local-01-workflow/EXPERIENCE.md", "_bmad-output/initiative-local-01-workflow/acceptance-contract.md", "_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md", "local01-workflow-requirements.md"]
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E07-REQ-09 E07-REQ-10 E07-REQ-11 E07-REQ-12 E07-REQ-13 E07-REQ-14 INV-1 INV-3 INV-8 INV-11 INV-12 INV-13 OKR-4

**Problem:** 页内草稿无法独立恢复空输入时的选择和原问题。

**Approach:** 按 AD-8 用服务记录恢复各会话视图、主子草稿与实例检查点，仅重连原任务。

## Boundaries & Constraints

**Always:** INV-1 项目和主会话隔离，INV-3 单次派工，INV-8 幂等，INV-11 固定版本，INV-12 恢复零调用，INV-13 仅操作人。保留已有流程和未发输入。

**Never:** 不取代原生身份，不重发、不从子会话回灌。停止回执归 7.3，总路由归 8.1，@ 选择器归 10.2。仅隔离样本，不接正式服务或真实模型。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E07-REQ-09 INV-1 | 切换 | 同项目两会话、跨项目同名会话 | 各自的 Skill、讨论态、摘要、侧栏和标签 | 拒绝错属和分支继承子状态 |
| E07-REQ-10 INV-11 | 草稿 | 空、仅版本引用、正文带引用 | 按主子输入框及实例步骤回读 | 失效说明并保留可恢复内容 |
| E07-REQ-11 INV-3 | 讨论、研究及普通聊天后返回 | 多个未完实例 | 能辨别并回到原问题、已答和固定输入 | 讨论不计入答案 |
| E07-REQ-12 INV-8 | 关闭后旧页反序保存 | 相同修订 | 记住明确退出、隐藏标签、收栏各自选择 | 拒写旧修订，保留本地未发内容提示刷新 |
| E07-REQ-13 INV-13 | 不可读 | 原会话失效或观察者 | 区分失效与冲突 | 不自动替代，观察端不得取写草稿 |
| E07-REQ-14 INV-12 OKR-4 | 刷新、重开、服务重启再连 | 记录前后检查点与游标 | 发送、派工、Hook 和模型请求增量各零 | 任何新增均失败 |

</intent-contract>

## Code Map

- workbench/projects.py 的 ProjectIndex.project_transaction 与 project_observation，复用 navigation.py 的根与项目绑定、operation_access.py 写保护。service.py 仅余少量行，分离处理器。勿开放到 observations.ROUTES。
- project_chat_branch.allowed、project_chat.history、project_chat_activity.receipt、gds_execution_state.read/public 与 session_replacement.public 提供可信归属和进度。区分未建会话与默认主会话。
- workbench/web/workspace.js 的 selectProject 和 studioNavigation，project-chat.js 的 applyHistory、readChild 与 execution-cursors.js 的历史游标。project-chat-composer.js 的 hasDraft 不得清掉独立偏好。project-chat-children.js 以实例加步骤定位。Studio.hideRight 仅为视图。
- workbench/tests/operation_edge.py、operation_edge.cjs 和 artifact_catalog_edge.py 可复用项目、额外标签、受控分支和快照夹具。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/conversation_state.py`、`workbench/service.py`、`workbench/tests/test_conversation_state.py` 实现有条件写、幂等回读及矩阵边界。验证项目、版本、主会话、任务归属与观察权限。
- [x] `workbench/web/project-chat.js`、`workbench/web/project-chat-composer.js`、`workbench/web/workspace.js` 接入按会话保存与加载，保护迟到响应和旧页输入。
- [x] `workbench/web/project-chat-children.js`、`workbench-ui/src/live/Studio.tsx` 恢复独立偏好、原检查点、可辨实例与失效提示，构建同步正式静态资源。
- [x] `workbench/tests/resume_edge.py`、`workbench/tests/resume_edge.cjs` 验证矩阵，重启同一隔离工作区服务，分次证明无副作用。

**Acceptance Criteria:**
- E07-REQ-09 INV-1: WHEN the operator returns, the workbench shall display the saved view of that main conversation.
- E07-REQ-10 INV-11: WHEN a composer opens, it shall show its saved text and pinned references independently of panel visibility.
- E07-REQ-11 INV-3: WHEN reconnecting, the workbench shall resume the original question from the saved task checkpoint.
- E07-REQ-12 INV-8: WHEN the user closes a Skill, that choice shall survive even with an empty draft.
- E07-REQ-13 INV-13: IF a session is missing, the operator shall see an explicit explanation before choosing a replacement.
- E07-REQ-14 OKR-4 INV-12: WHEN each recovery finishes, the verifier shall compare task, native binding, checkpoint, cursor and request counts with the original.

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 用户明确确认持续完成各 Epic 与 Story，不再逐项询问。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

服务端 7928915 保存视图及按输入框和步骤隔离的草稿，观察者不能读写。网页 c9d18fe、58b60bd 恢复原问题和选择，0b6f8cf 修复完成态引用草稿。4aa5c2b 新增隔离 Edge 恢复验收。

矩阵核对。test_operator_only_revision_and_empty_exit 和 test_exact_versions_child_and_fork 覆盖会话及版本归属、观察者与冲突。conversation-state.test.cjs 覆盖空输入、早晚回执、讨论、切换步骤及冲突。resume_edge 覆盖同名跨项目、同项目会话、分支隔离、显式关闭、无效会话、重开与重启。26 项服务、46 项 Node、33 项 Studio 与构建通过。[分次 Edge 回读](../../../../../logs/local01/workflow-build/checks/7.2-edge-4b6530795a8c409c92aab89e68486ad0.json) 是真实浏览器、配对、服务、数据库。项目、引用、模型适配器、原生会话及登录状态受控。发布回调与适配器计数均无新增。未测外部 Hook 或真实额度。

复核一修订已按小节完成。79f1f46 合并正在编辑的输入并规范化比较，791dc58 将发送与所见槽及修订绑定，9519ed3 取回独立已答与旧标签，3f2e414 保留失效子会话的只读草稿，329401d 从浏览器和实际请求核对重启。服务 30 项，网页 48 加 5 项，Studio 33 项和构建通过。[Edge 回读](../../../../../logs/local01/workflow-build/checks/7.2-edge-8f68ef8366554470a104babe7894b228.json) 涵盖恢复非首项目和首个游标。日志有关闭连接的 10053 写响应异常，浏览器无错误，原始日志保留。

复核实施 23792f5。 26e8a74、9c22b93、ed308c9、8fad40d 修复待核对、子派工与缓存隔离。0f09ed6 跨源恢复，3520447 早期输入，4f3b8ce 事务外重验，23792f5 等待 Studio 装载。服务 33、网页 59、Studio 33 和构建通过。6.2 及 7.1 受影响的 Edge 均通过。 [Edge 五段恢复证据](../../../../../logs/local01/workflow-build/checks/7.2-edge-8b5801f453fe4579973ec2a49be4ac5e.json)。服务原始输出保留连接中止诊断，浏览器未报告错误。

复核实施 1101cd1。 76d9333 至 1101cd1 按顺序修正快速切换、加载输入、子发送登记、完成态双草稿、存游标失败及回执丢失后二次重开。服务与网页、Studio 和构建通过。 [Edge 五段恢复证据](../../../../../logs/local01/workflow-build/checks/7.2-edge-972aadb84a814434a4949d897be0d4ff.json)。服务原始输出保留连接中止诊断，浏览器未报告错误。

复核实施 f873e05。 bc39a21 至 f873e05 按序修正 TXT 归属、等待回执、首次迁移和更早回答分页。前四段逐次核对了 13 条回答。 [Edge 五段恢复证据](../../../../../logs/local01/workflow-build/checks/7.2-edge-d55c5dc7f14244b79665ef1245b1b31a.json)。服务原始输出保留连接中止诊断，浏览器未报告错误。

复核实施 595060c。 c72c407 统一首次入口并保护当前选择，e41a85b 保留有据的上步输入，595060c 按稳定任务身份检查轮询。前四段各恢复了 13 条历史回答。第五段重配后自动恢复非默认会话，按旧游标读下一事件。早期两份失败用例的独立日志因命名冲突未保留，绿色结果另有复核。 [Edge 五段恢复证据](../../../../../logs/local01/workflow-build/checks/7.2-edge-6c9a60d9bc35468aa8da9d98ab7ad888.json)。服务原始输出保留连接中止诊断，浏览器未报告错误。

## Plan Change Log

### 复核一

保留已逐小节验收并提交的代码与保存点，按原授权直接修正错误部分，不重置工作区。保持原有 26、46、33 项检查、旧界面入口、双项目、观察限制、明确关闭、分支、冲突提示，以及重启前后的零调用证据。旧行为只在以下部分重新实现，逐小节验证提交并反馈进度。

- `workbench/web/conversation-state.js`、`project-chat.js` 先合并服务视图，再仅覆盖加载期间正在编辑的槽和明确选择，包括未核对请求、直接开研究、原任务选择。规范化对象比较，保留数组顺序。补丢回执、反序字段及其他输入不丢测试。
- `workbench/project_chat.py`、`conversation_state.py` 与网页发送链路，首次迁移须绑定所见槽与修订，旧页冲突或保存已失败不能派工或迁走其他页输入。照顾 CLI 和旧请求，重复已提交操作优先回读。已有会话刷新按已确认发送的同一输入清理，不能复活或误清较新草稿。测试两标签交错和提交回执丢失。
- `workbench/execution_history.py`、`project_chat_activity.py`、`web/project-chat-composer.js` 复用有归属的已答读取，独立 GDS 重开能看见已答。另在 `web/project-chat.js` 选中项位于历史页之外且先回摘要时仍恢复原标签。
- `workbench/conversation_state.py` 和 `web/project-chat-resume.js` 等，失效子会话仍能查看保留的文本和版本，其他正常输入可继续保存。只允许原属已存且不可篡改的残留内容，不接受新建虚假或跨会话引用。补反例。
- `workbench/tests/resume_edge.py`、`resume_edge.cjs` 加强同一工作区重启，延续原浏览器状态并验证非默认项目或会话选择，重配后无需重选。直接读目标任务与第一个续接请求的旧游标，区分初次快照，不能从样本常量填答案。保留原分次比较。

### 复核 2

只重做本轮下列缺口，保持上一轮已提交的全部修正和真实证据，不重置工作区。每小节补反例、验证通过立即单独本地提交。仅目标工作区，保留未跟踪旧计划。

- `workbench/web/conversation-state.js`、`project-chat-resume.js` 在等待讨论回执时重开，保留同任务不同检查点的原答案与固定引用。按输入槽保护。主会话切模式若有版本引用，不得只搬正文。保留原有无引用搬动体验。
- `workbench/web/project-chat.js`、`conversation-state.js` 首次发送或待核对期间的用户新增编辑、关闭和模式选择在回执与重载后仍在。受冲突保护，不静默覆盖其他页保存，输入始终可编辑。
- `workbench/web/project-chat-children.js` 子讨论、步骤续答在发送之前等保存成功，冲突中止并提示。保留原未确认操作。 `project-chat.js` 的 focusActivity 识别选中项在历史页之外和属于其他会话的任务，避免以独立任务写错归属，含 detachedTurn。
- `workbench/operation_access.py`、`workbench/web/workspace.js`、`conversation-state.js`、`project-chat.js` 让同一操作身份可恢复且后续另一身份不能载入原人的本地私有草稿、冲突副本和待核对操作。沿用同项目共享公开内容和原权限。仅使用无身份明文、无令牌且限定工作区的稳定非授权标识，旧未绑定草稿不销毁、不跨身份载入。保留 7.1 旧页关闭和重试证据。
- `workbench/conversation_state.py`、`workbench/web/workspace.js`、`execution-cursors.js` 不只依赖浏览器同源缓存，用服务持久记录在端口变化后重配恢复操作人上次的项目、会话与原游标。避免轮询改写或观察者读取。 `workbench/tests/resume_edge.py` 与 `resume_edge.cjs` 保持原四种真实验证，再覆盖换端口的非首项目和非默认会话、旧游标与当前快照不同。证明首个续接来自旧游标且不派工。

### 复核 3

在已验证且已提交的 23792f5 上增量纠正以下六项，原记录和之前的复核结论不回退。按每个独立验收部分测试通过后本地单独提交。重点防止快速切换和派工导致用户工作丢失，保留所有用户入口及身份边界。

- `workbench/web/conversation-state.js`、`project-chat.js` 处理快速 A→B→A，B 选择在途时最后一次 A 仍需有序落库。加载期间用户输入后立即离开也能在返回时恢复，按身份、项目、会话、模式保护，不能覆盖其他页已有修订。补确定性延迟测试。
- `workbench/conversation_state.py`、`workbench/project_chat.py`、`workbench/web/project-chat-children.js` 及现有 execution/resume 登记事务。子讨论和步骤回复都要核对观察到的视图修订，即使旧页没有新编辑。按草稿槽、任务、步骤和正文匹配，在同一事务精确消费已登记的子草稿，保留新输入、其他步骤与原操作回读。已确认操作复用优先，兼容原命令行。补旧页无修改点击、已发送后收据前关闭重开的测试。
- `workbench/web/conversation-state.js`、`project-chat-resume.js` 完成态同一实例同时有讨论和旧答案时，讨论含固定引用要恢复，旧答案需可查。保留原未完成态与待回执保护。
- `workbench/web/execution-cursors.js` 首次存游标失败不可跳过快照，保留重试能力。补临时失败再恢复且后续无新事件的用例。新测试注册并记录真实文件名与结果。保留既有五段 Edge。

### 复核 4

仅修复以下本轮边界，不回退前三轮任何已验收修正。之前提交与用户草稿保留。以每项独立验证后即提交为准。用户最新明确确认「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。沿用审批与身份限制。

- `workbench/web/project-chat-resume.js`、`project-chat-children.js` 暂时讨论中的 TXT 只属于讨论，返回原问题时不会把原答案变成讨论，也不能丢附件。补读文件中切换及回切，不允误投。原有仅 TXT 讨论能力保留。
- `workbench/web/conversation-state.js`、`project-chat.js` 复用在途视图保存/合并逻辑，子消息或续答待回执时编辑其他主子输入、关闭 Skill 后刷新，引入的本地更改与已登记操作分开核对，防止旧视图覆盖、重复派工和误清草稿。保护服务新修订。体量大的文件适当拆分。
- `workbench/web/project-chat-view.js` 和 `project-chat.js` 浏览器新提交先取得保存成功的绑定再记录可重试操作；在等待保存期间刷新不允许以无 guard 的身份重试。核对原回执优先，未派工的文字保留，不用新修订承接旧身份。保留确有授权的旧 CLI 兼容。
- `workbench/conversation_state.py` 同事务处理首次发送时选择记录的迁移。只迁移属于该操作人且仍指向相同临时会话的选择，不抢走另一页已切换的新项目或会话。覆盖空视图、附件、丢回执、重开和重复操作。
- `workbench/project_chat_activity.py`、`execution_history.py`、`web/project-chat-composer.js` 工作流重开后能够读到 12 条以前的已答内容，复用有界历史回读，校验任务和项目，不把启动或讨论混为答案，不给模型附加历史。补 13 条及以上场景。所有新测试记录命令，保留原五段隔离 Edge。

### 复核 5

保留所有已确认代码和测试，立足 f873e05 做下述最后一轮针对性修订。担当独立验收的每节通过即本地提交。之前四轮全部已执行且已提交，不重做。用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。保留原计划由协调人维护。

- `workbench/web/project-chat.js`、`conversation-state.js`、`project-chat-resume.js` 及服务端 `workbench/conversation_state.py`。空项目默认草稿后再按“新聊天”不能永久失去草稿，核对 Studio 使用 null。未建主会话可共用可回读入口或保存可回到的独立草稿，已有真实主会话后的“新聊天”仍独立。兼容旧数据，不覆盖另一页。首发时把 loadingKey 及时定位到正式会话，直到重载完成也能按归属保存编辑。确认首发后读回时本地选择缓存随迁移，不能发多余 remember 覆盖其他页更新。补新聊天、首发后快速编辑刷新和晚到首发与另一页选择对照。
- `workbench/web/project-chat-children.js`、`project-chat-resume.js` 子回复登记时研究或叙事会推进真实检查点，此时刚编辑的文本必须能随原步骤恢复，可查看且不会误发给下一步。服务端仅认可可信旧检查点或以可靠的私有暂存提供明确恢复入口。主输入、关闭与其他正常保存不被拖住。验证实际推进前后、再次重开、换问题与修订冲突。
- `workbench/web/project-chat-resume.js` childDraftReady 用工作区、项目、会话、任务、步骤、选择和输入版本判断。相同历史轮询替换对象仍允许正确提交一次，真正改动则阻止并有可理解提示，不派错。
- 保持测试和分层实现，避免不同临时键再次覆盖，脚本体量参考 AGENTS。复核修订相关的正常发送、迟到回执与五段 Edge，不对外操作。

## Review Triage Log

### 2026-12-13 — Review pass
- verdicts: 8 findings — high 4, medium 4, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` 加载期编辑覆盖其他草稿。load 取新修订却跳过 apply，focusResearch 可在 open 结束前编辑。改为选择性合并。
  - `medium` `bad_plan` _json 排序后与前端字段顺序不同，回执丢失时误报新冲突。改为规范化比较。
  - `high` `bad_plan` promote 读取当前槽而未校验来源修订。提交等待的保存失败已被 catch 吸收。阻止持有过期状态的页面迁走新草稿。
  - `high` `bad_plan` 已有会话刷新时先 accept 清空再 load 恢复，服务仅新建会话时处理草稿。按精确发送回执清理，保留后续输入。
  - `medium` `bad_plan` 独立工作流任务读 execution_history 仅带讨论，refreshProjectExternalCheckpoint 沿用空 replies。补可信已答投影。
  - `medium` `bad_plan` 收起时历史外选中项未 readChild，重开走 first。补按原选择回读。
  - `high` `bad_plan` missing_child 保留不可见草稿和无效键，_inspect 下一次写入整份拒绝。改为允许保留旧缺失资料，隔离拒绝新跨属绑定。
  - `medium` `bad_plan` 重启用新浏览器重新选默认会话，最后一次项目轮询与输入 task 无法证明原游标重连。补保留浏览器状态的重启证据。

### 2026-12-13 — Review pass 2
- verdicts: 7 findings — high 4, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` conversation-state.apply 对 pending/request 跳过该子会话所有步骤，暂存缺 earlierDrafts。仅保护待核对的那个槽。
  - `high` `bad_plan` pending 时只限同模式编辑，view_guard 阻止保存，accept 却清空 record 重载。保留合法并发编辑和明确关闭。
  - `high` `bad_plan` 子讨论、续答从 submit 之外直接发出，没有等待视图保存及处理 halted。统一派工前检查。
  - `medium` `bad_plan` focusActivity 忽略 detachedTurn。已关联任务若以独立任务登记会被 _child 拒绝。仅用已证实归属。
  - `medium` `bad_plan` switchMode 从普通聊天搬动正文，遗落固定引用。带引用时原槽整组保留。
  - `medium` `bad_plan` 端口变化使本地存储不可达，服务有动态端口选择。原先样本新旧游标一致，补不同游标与换端口恢复。
  - `high` `bad_plan` 客户端冲突、草稿与操作缓存未按服务主体区分。api.close 只清令牌，下一位操作人可从同标签读入旧草稿。隔开私有暂存。

### 2026-12-13 — Review pass 3
- verdicts: 6 findings — high 3, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `medium` `bad_plan` remember 返回后才更新当前选择，B 请求未结束切回 A 不登记。序列化保存并复验最终选择。
  - `high` `bad_plan` 未加载时 save 直接返回。open 丢掉旧对象，期间的 earlyInput 无法恢复。保留身份隔离的加载期输入。
  - `high` `bad_plan` 子对话与续答在没有本地变化时不写入视图，也没带修订，另一页已保存仍可提交。需事务内核对。
  - `high` `bad_plan` 子讨论已登记到网页收到回执之间关闭，服务端仍留同一已发草稿。将精确消费与收据绑定。
  - `medium` `bad_plan` 已完成步骤保留旧答案与讨论两份时，apply 同时归入 earlierDrafts 且空检查点不可见。匹配完成态讨论。
  - `medium` `bad_plan` loadExecutionSnapshot 设置 workspaceId 后先等待保存游标，失败使下次轮询跳过快照。先保证快照可用并允许重试。

### 2026-12-13 — Review pass 4
- verdicts: 5 findings — high 3, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` resumeDraft 用展开复制附件，返回原问题按钮可用，sendReply 因附件转讨论。按槽留置附件。
  - `high` `bad_plan` record.dispatch 直接阻止整页暂存，apply 清空其他未发送输入。保护在途子消息以外的视图编辑。
  - `high` `bad_plan` 主消息暂存早于保存收据，刷新后无 freshRequest 走无修订路径。明确区分待保存和已绑定请求。
  - `medium` `bad_plan` acknowledge 迁移新聊天视图但没有同时迁移还指向临时槽的选择记录。按条件迁移。
  - `medium` `bad_plan` 现有 answers 限最近 12 条，独立任务复用后没有读取先前答复的方法。补受控回读。

### 2026-12-13 — Review pass 5
- verdicts: 5 findings — high 3, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` Navigation.open(null) 与默认未创建入口取不同槽，new 首次发送后原空串槽被 _validate_thread 拒绝，恢复入口丢失。统一未建主会话的实际入口并保留独立资料。
  - `high` `bad_plan` accept 在改 threadId 后未改 loadingKey。绑定正式会话再接受新编辑。
  - `medium` `bad_plan` acknowledge 迁移不改选择顺序但 load 内 changed 会再次 remember。首发回读仅同步缓存，不以响应作为新选择。
  - `high` `bad_plan` approved_transition 推进步骤，登记已移除旧草稿，新输入仍带旧检查点，被 _inspect 拒绝。保留为可核对的原步骤草稿，其他正常输入可继续保存。
  - `medium` `bad_plan` 轮询替换同一历史对象，childDraftReady 比较对象恒等，导致未变化也无提示中止。使用稳定身份核验。

### 2026-12-13 — Review pass 6
- verdicts: 4 findings — high 2, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `high` `patch` 再次刷新误以新修订存冲突副本。38c35b0 沿用暂停标记，复验两次重开与新输入。
  - `medium` `patch` 纯 TXT 首发空视图修订不一致。8fa36fb 空视图使用一致的初始登记修订。
  - `high` `patch` 同问题由运行转待答时讨论文字可能成为正式答复。ca95023 沿用可答条件，78afd96 保留运行中收起的讨论，确认另行提交的新答案。初次合并验证 78 项有 1 项失败，原断言保留，补明确切回步骤与载荷断言，修复后 78 项通过。
  - `medium` `patch` 点击整栏按钮撤销标签隐藏。abea64b 改为优先可见标签，从原入口显式恢复。Edge 覆盖。

## Design Notes

共用一处视图控制，区分用户选择和回读事件，避免两套恢复逻辑。检查点复用任务库。先读后订阅，失效时保留内容。

## Verification

- `logs/local01/remote/venv/Scripts/python.exe -B -X utf8 -m unittest workbench.tests.test_conversation_answers workbench.tests.test_conversation_state workbench.tests.test_operator_access`
- `node --test workbench/tests/project-chat-browser.test.cjs workbench/tests/workspace-project-selection.test.cjs` 和 `node --test workbench/tests/conversation-progress.test.cjs workbench/tests/conversation-state.test.cjs workbench/tests/conversation-history.test.cjs workbench/tests/conversation-send.test.cjs`。
- `npm --prefix workbench-ui test` 和 `npm --prefix workbench-ui run build`
- `logs/local01/remote/venv/Scripts/python.exe -B -X utf8 -m workbench.tests.resume_edge`

## Auto Run Result

Status: built

主操作人的视图、草稿、固定引用与问题按项目、主会话和步骤恢复。服务保存选择与已核验游标，返回已有任务时不派工。工程提交 78afd96ca5437f8f1c19210af39dea7dc04acbba。

- workbench/conversation_state.py、navigation.py、operation_access.py、service.py、browser.py 负责主体、读取、登记、修订及静态模块。
- workbench/execution.py、execution_intent.py、execution_history.py、gds_execution_state.py、project_chat.py、project_chat_activity.py 负责登记时核对和已答历史。
- workbench/web 的 conversation、project-chat、workspace、execution、project-options 系列及 index.html 负责切换、恢复、发送、冲突和身份隔离。workbench-ui/src/live 的目录、Studio 和导航同步选择并构建资源。
- workbench/tests 的会话、项目选择与权限测试核对矩阵。resume_edge、operation_edge、artifact_lineage_edge 核对正式页面和隔离服务。
- 前五轮各修订及证据见上。末轮 4 处小修，high 2、medium 2，未延期或驳回。建议在 Epic 复核一次丢失回执、连续刷新和真实调用交错时的输入保护。无需重跑无关回归。
- 服务 42、网页 78、Studio 33 项和构建通过。日志为 7.2-verify-service-abea64b、7.2-closed-discussion-abea64b、7.2-verify-studio-*-78afd96、7.2-verify-edge-78afd96，扩展名 .log。前两组在相应小节提交前后已核实内容。[Edge 证据](../../../../../logs/local01/workflow-build/checks/7.2-edge-a25805c5fbb74b30928a9e1ea79677c7.json) 前四段各查到 13 条回答，换端口自动回到非默认会话，旧游标 105，更新至 106。各段均无新发送、派工、适配器调用、发布回调及结果写入。
- 实际 Edge、服务重启、配对与数据库。合成资料与受控适配器。未检验正式登录或外部 Hook，服务日志的连接中断诊断与缺失的两份早期失败日志如上。未操作正式工作区或签认。
