---
title: '7.3 停止或重连后核对原操作'
type: feature
ticket: 3
created: '2026-12-13'
status: done
baseline_revision: '0004a54ed0c64ca869de3fe1ee04c67b4da14e6f'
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

**Traces:** E07-REQ-15 E07-REQ-16 E07-REQ-17 E07-REQ-18 E07-REQ-19 E07-REQ-20 INV-1 INV-3 INV-4 INV-8 INV-10 INV-12 INV-13 OKR-4 OKR-6

**Problem:** 停止与回执错序时存在误判、重复派工或取错子任务上下文的风险。

**Approach:** 复用原操作和持久任务记录，在原生边界精确关联，网页和命令行按同一事实回读。

## Boundaries & Constraints

**Always:** INV-1 项目版本隔离，INV-3 一次派工，INV-4 私有执行明细，INV-8 幂等，INV-10 主助手只委派，INV-12 恢复无调用，INV-13 单人操作。保留工作区统一登录、固定模型、7.2 原输入和游标。

**Never:** 不静默换会话、模型或执行器。不转发子会话原文、工具或私密信息。仅使用隔离样本和受控适配器，不访问实际项目、账号或外部模型。路由前置归 8.1。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E07-REQ-15 INV-3 | 停止 | 聊天、研究均在派工前 | 明确未发，显式重试沿用原操作 | 输入改变或过期则拒绝 |
| E07-REQ-16 INV-8 | 不明 | 派工后停止、断开、超时 | 仅核对原回执，若确认完成则只回读 | 禁止重发或另开 |
| E07-REQ-17 INV-1 | 迟到 | 选 V2 后 V1 成功或取消，CLI 比网页先读到完成 | 原任务 V1 记一次，V2 不变 | 过时失败、停止或旧代次不能覆盖 |
| E07-REQ-18 INV-13 | 冲突 | 项目、目录、原生会话、身份、模型或请求不符 | 具体拒绝原因 | 无派工，观察者无写入 |
| E07-REQ-19 INV-4 INV-10 | 主会话问具体事实 | 有关及无关的子成果或讨论 | 取被问及、可核实且必要的片段 | 未命中不猜测，禁止子间自动互读 |
| E07-REQ-20 OKR-4 OKR-6 INV-12 | 三种停止状态 | Edge、CLI 及任务记录 | 按原生派工边界计数并比对身份 | 拒绝、额度、提供方失败分列 |

</intent-contract>

## Code Map

- workbench/execution_runs.py 的 control、dispatch_boundary 及 execution_runtime.py 的 _recover 已分未发与不明。保留代次与异步操作权重验。
- execution_results.stage、inspect、review 和 execution.py 的 transition 关注停止后落盘与完成优先。opencode_native._await_result 的 prompt_id 和 previous 只驻内存。opencode_research.select_chatgpt 需保护原模型。
- project_chat_context 的 saved_reference、_owned_workflow、_completed_context，复用已有发布核验而非固定截取开头。限制主调用上下文，不改变子任务草稿能力。
- workbench/web 下的执行停止、结果恢复与 project-chat-view.js 连接 Studio。命令行经 execution_cli.py 的 stop-task、recover-task、events 和 chat-history。沿用 tests/resume_edge.py 和 operation_edge.py 的隔离服务。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/opencode_native.py`、`workbench/opencode_research.py` 核实原模型与会话归属，保留可核查的原操作关联。拒绝冲突，兼容初始新会话。
- [x] `workbench/execution_results.py`、`workbench/execution_runs.py`、`workbench/execution_runtime.py` 精确核对已派工回执和迟到结果，避免重复或过期发布。扩展 `workbench/tests/test_execution_control.py` 等验证矩阵。
- [x] `workbench/project_chat_context.py` 限定按需查询与相关已核实结果，补 `workbench/tests/test_project_chat.py` 或独立测试。
- [x] `workbench/web/project-chat-view.js` 与执行结果控件对齐恢复入口和原任务身份，验证 `workbench/tests/execution-result-browser.test.cjs` 及迟到回执反例。
- [x] `workbench/tests/reconcile_edge.py` 和 `workbench/tests/reconcile_edge.cjs` 实测两类入口与 CLI 顺序交错。观察拒写复用 7.1 并重验变更处。

**Acceptance Criteria:**
- E07-REQ-15 INV-3: WHEN explicitly retrying a proven unsent request, the service shall dispatch the unchanged operation once.
- E07-REQ-16 INV-8: IF dispatch is uncertain, the client shall offer reconciliation without redispatch.
- E07-REQ-17 INV-1: WHEN a receipt arrives late, only the originating task and input version shall reflect its outcome.
- E07-REQ-18 INV-13: IF authority or binding differs, the service shall refuse continuation before model use.
- E07-REQ-19 INV-4 INV-10: WHEN the operator asks about a child, only verified relevant information shall enter the main context.
- E07-REQ-20 OKR-4 OKR-6 INV-12: WHEN a task stops, the verifier shall compare receipt, event cursor, task, revision, session and actual sends before and after reconciliation.

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

已验证小节 f03e67c、ca67653、8aca276、6065f78、5f0baaf、59d9076。模型与消息身份绑定，已发结果私有暂存，恢复只查原生消息，使用经核实的匹配片段，聊天和研究分别提供控制，保护终态。test_reconcile 和 test_execution_control 验证未发、未知、取消、额度和冲突，test_child_evidence 与 test_project_chat 检查引用隔离。观察者沿用 7.1 的拒绝并执行 test_operator_access。服务 75 项、网页 42 项通过。[Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-99be26993a954f12882aa8e8d78bd6e0.json) 使用合成项目及受控提供方。四组任务各发一次、发布一次，重复回读零事件。核对网页和 CLI 实际入口，不将受控模型当作真实身份联合验收。

复核 1 小节 c85461a、5481783、6caf6c5、41adbea、37a1e8a、37f4668、ae612c8 修复并覆盖七项问题。cca6c37 修正独立夹具。汇总网页测试在 20 次事件循环后未等到异步摘要，43/44。3974512 只改这组测试，等待实际请求、保留时限和原断言，连续三次 34/34。服务 81/81（cca6c37 后无服务改动）、网页 44/44，[Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-4a4945d9bc2c4356b27012445cc36b20.json) 四组实际采样替代此前按命名推断的停止前计数。

复核 2。1963d1d、c8cfd60、88d8d6a、10a3a4a、73d5aae、7e59b36、b898300、6493fc7 分别收口本轮八项。中途两项草稿选择断言失败，修正后 49 项通过。汇总 119 项服务、65 项网页通过。服务按 Verification 补 test_execution、test_session_replacement 和 test_artifact_chat_context，进程 PYTHONPATH=workbench/tests。网页另含 execution-session-replacement-browser、conversation-state、gds-research-browser。 [Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-774b5fd53bdd4ab3bd28f858eb1230b1.json) 四组实测，无真实模型请求。

复核 3。4fbf871、748aa60、fb5cb5e、fe746dc、efa29dd、9743d5e、e92800b 分别修正七项。补测 7.3-third-*.log，按复核 2 相同模块汇总 125 项服务、67 项网页通过。ChatAfter 使用真实页面保存 TXT，V1 派工后选中 V2，CLI 先核对 V1，页面保留 V2 的编号和原文摘要。 [Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-268ec9b163e945e588f49e78ad7e1ad5.json) 四组实测，无真实模型请求。

复核 4。58ce47d、0af0b4b、4fab0f8、58c32f3、94ed16e、3c8992a 分别修正六项。补测 7.3-fourth-*.log，按复核 2 模块汇总服务 132 项、网页 68 项均通过。旧聊天没有可核查摘要时保留原历史并在替代前拒绝。 [Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-32b635a289b44c16b58447c0ee0d23ad.json) 四组实测，无真实模型请求。

复核 5。4734bd0、46a274c、cfabf85、098fc82、a4cfffd、20b8e76、2a0d503、ae076dd 分别修正八项。补测 7.3-fifth-*，首两组修正后取 -final 记录。汇总含 test_session_memory、test_project_options 和 test_gds_execution 共 160 项服务、68 项网页均通过。旧命令仅在未经历写入核对的明确未发情况下兼容显式重试，--check-only 只查，--retry-unsent 明确重试。 [Edge 和 CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-2d6dec8515d64e0b9407302d1ac0a580.json) 四组实测，无真实模型请求。

## Plan Change Log

### 复核 1

只重做以下问题。KEEP 已验证分节提交的代码及保存点、原始草稿、四场景和测试断言。已提交小节不回退，逐处替换有误逻辑，每个独立小节验证后立即本地提交。沿用 Implementation Notes 中用户授权。不得签认、操作真实项目、账号和外部网络。

1. 修正首次登录和模型不可用时的死路。opencode_native/opencode_research 在确定可用前避免建立孤立原生会话，或确保新会话可识别地持久绑定，既有会话绝不重绑。研究和聊天都能明确重试原操作，网页与后端一致。
2. 真实 /api/websearch 也属派工。搜索发出后停止不得标未发或重复搜索。覆盖已有搜索阶段及正常后续模型请求，不改变搜索权限。
3. opencode_receipts 和 readback 在请求前留足私有证据，模拟未写 ACK 的断开，严格确认同一会话同一操作的唯一消息才接收，歧义或证据不足保留未知，不重发、不猜测。
4. project_chat 及 execution_runs 对重试核验原始上下文，尤其已选引用变更或失效不可丢引用继续，应在派工前明确拒绝。保持历史合法记录。
5. child_evidence 和 project_chat_context 进度或无关问题不带原始标题、无关首句或私密内容。按明确相关性取必要事实，覆盖标题即问题关键词、设计与空命中。
6. project-chat-view 同一任务预览增量不得打断确认停止与键盘焦点，更换任务或代次不能复用旧动作。
7. reconcile_edge 在停止前同步采集实际原生发送次数，不从项目名推断。复用隔离 Edge + CLI 并在流式预览更新时操作停止。补上述有针对性的测试，用受控适配器明确区分真实网页和非真实提供方。新增测试模块写入 Verification，勿更改冻结的 intent 或其他既有审核记录。

### 复核 2

KEEP 前轮原有修复、7.3 计划约束和所有分节提交，不能重置历史，不改旧草稿。修复下列具体情形，每个独立小节验证后即本地提交，不改真实服务、权限与模型，复用隔离样本。无需再分派。完善 Verification，最终报告列出日志与验证命令。

1. opencode_native._parse_messages 正常和有 ACK 回读均拒绝错误显式 parentID、多终稿、错序终态。保留已知有效原生格式与取消、限额分流。
2. 研究搜索已提交后、模型前 _messages 超时等故障必须保持可能已发的只核对路径。不许网页或 CLI 新 resume 重复搜索。保留确认已失败的正常分类，补间隙测试。
3. chat_context_changed 在确实未发时提供显式核对与原输入重试路径，恢复原件可原操作重试。无法恢复时不锁死主会话，明确取消未发或等效安全退出后可发送新消息。不得隐式丢失或改写原操作、越权或重发。
4. 替代会话首轮登录、模型未就绪、未发停止，现有 require_initial_receipt 可能拦截。核对原始替代机制和测试，不削弱首发与原身份校验。让网页可用途径与服务一致，原操作或已明确规定的原替代专用入口能继续。
5. project_chat_context 旧版长快照按旧算法与真实原件核对，再仅提供新版有效投影。包括设计引用，不能转发旧私有标题、正文，不能信任改过的快照。
6. child_evidence 避免只匹配其中泛词，例如 Tide clock 任务只有 Harbor decoration.，What is the harbor altitude? 应无证据。角色中毒状态持续多少秒？应可取对应事实，区分问任务进度。按现有边界保守处理。
7. project-chat-view 防止旧历史覆盖已确认的 turn.activity 终态或新操作，不阻止合法后续进度，不把旧状态带到其他任务。检查 skills 同步，补嵌套测试。
8. 根规则 400 行。project-chat-guide.js 和 project-chat-browser.test.cjs 超限早已存在，本轮新增部分移至可复用小文件、共用映射或夹具，保留 3974512 的异步等待修复与断言，不大改无关历史部分。

### 复核 3

KEEP 所有已验证小节、原历史草稿、七项能力边界、受控样本及已确认原规则，不回退已提交工作。仅本轮下列项，各小节完成对应测试后即本地提交。汇总 119 服务、65 网页以及最终 Edge 交上级运行，新增场景先自行单测。勿改计划，回报新增用例。优先复用控制与核对判断，不扩大恢复权限。

1. 已取消未发消息在 project_chat_context.creator_inputs 中按不可变的操作身份排除，即便后来同 task 发新消息亦然。保留可见历史，测试取消后转设计。
2. 未发任务核对出现 write_outcome_review 时允许再核对，恢复原文件后按明确未发恢复，仍有冲突不能发。取消未发入口不得放开未知、已发或替代任务。测试服务和网页。
3. 已派工且暂停诊断 executor_contract_unverified 或 opencode_native_skill_unverified 允许 _recover 和网页只查原操作，维持原技能、模型、身份、结果约束与明确拒绝。旧回执需兼容。测试。
4. prepare 已记录摘要，已知 ACK 的实际回读若原生用户正文与摘要明确矛盾，禁止发布，包括有 ACK 的直接等待与回读。验证身份不冲突，兼容确实不带正文的历史消息，不影响被证明有效的原有格式。补反例。
5. 设计主任务已委派后 design-child 在重试及实际派工前核对原始选定引用，不许失效时静默删字段派工。保持不带主会话上下文的独立工作流。覆盖原引用有效和无效。
6. child_evidence 中当标题为问题必要限定词时不能直接移除导致措辞主体错取，例如 Harbor 任务含 Harbor decoration. The altitude of the mountain is 2 km.，问 What is the harbor altitude? 应返回无匹配。保留明确以标题指代任务的既有正向样本。
7. 对 E07-REQ-17 和 20 补真实入口 V1 派工后选 V2 再收 V1 迟到回复，断言 V2 选择和正文完全保留、V1 身份与事件、调用次数，无重派。优先复用 reconcile_edge ChatAfter 的 CLI 先读，但保留四组实测和原断言，可另附独立报告。用已有可见的真实版本选择入口与合成材料，不发真实请求。

### 复核 4

KEEP 此前所有已验证提交，不回退、不重置，根规则及 Implementation Notes 同上。只修六项，各项验证后单独本地提交，保持整体实现尽量小。末轮汇总及 Edge 由上级运行，无需重复。勿改计划，报告新增用例。

1. 已有会话 GET 超时尚未 before_send，按实际未发边界处理，旧 paused/outcome_unknown/not_sent 仅在能确证未发时可按原操作核对和重试。不得放开 uncertain，保持原生 ID 和正式缺失会话判断。
2. session_replacement 按既有显式选择新版本语义，为明确选择的替代聊天操作核对并单独冻结当前授权上下文，保留原记录。原选材失效或凭据不足须在切换前拒绝。不允许旧任务绕开原摘要。不改无关 workflow。测试 revision 已更新、原始未发、替代首发、替代后重试及漂移。
3. CLI 和服务不能对已绑定会话研究登录或模型未就绪且 not_sent 的 retryable 任务以新 resume 覆盖操作。沿用网页原操作重试，保持正常新问题续答。用实际后端正反例。
4. 复用未发资格检查，所有可重试未发状态先核对原文件，明确差异时只保留核对途径，恢复后按原权限规则重试。注意 retryable 和 unavailable 到待核对后不要丢失原诊断或授予其他权限，原文件确实未创建时保持有效老数据。不得跳过原身份和模型校验。
5. child_evidence 对 Harbor 2 与 Harbor 1 等编号、字母有区分，含中文数字和英文单字符限定，保留普通停用词。加定向反例，避免过度匹配。
6. execution_history 首帧读取前对旧 unavailable/executor_connection_failed 这类会写事件的 OpenCode 记录完成必要状态核对，确保同机旧记录也正确，事件游标准确，重复读取无新增事件。保留纯观察路径不写。

### 复核 5

KEEP 所有既有分节提交和草稿、历史文件和验证断言。最后一轮集中收敛，仅下列八项，每个可独立验收小节验证并单独提交，不动计划和正式配置。最终相同模块汇总、Edge 由主会话运行。新增验证请列模块。按原有授权在本地执行。

1. 阻断核对请求重放变成重试。网页只查明确传只查意图，服务校验，核对永远不会派工。CLI 与现有明确未发重试语义兼容，尤其相同代次 write_outcome_review 清除后，重放原核对不能派工。给重复、交错与明确重试场景补断言，保留旧命令契约，记录区分方法。注意 execution_runtime、execution_runs、execution_cli、web 各入口和隔离 Edge 断言同步。
2. execution_runs.dispatch_boundary 及重试原子检查当前研究选项，初次及后续搜索和模型均核对。变动时不派发，不把已发的搜索恢复为未发。沿用既有选择代次/归属检查，不破坏独立工作流和版本隔离。
3. OpenCode 建会话前的 location/登录/模型只读 GET 超时同样能原操作重试，保留创建会话与已发不确定边界。避免误判。
4. 搜索 POST 后无法证明未发的 504 等 HTTP 故障归为未知，不可 resume 重复搜索。保留明确拒绝诊断。
5. 普通聊天显式重试，确实有 project_chat_turn 时必须有原输入证明才可重新派工，历史摘要缺失不能重建后自动沿原 ID 发送。无效旧记录安全退出，勿破坏可验证旧引用、独立 CLI 任务及已发回读。
6. project_chat_recovery.memory 中普通聊天替代上下文也仅含非子记录与明确允许的选材，复用同样过滤。补反例。
7. 只明确询问任务进度时返回 status_only，游戏状态事实如中毒状态如何解除需按证据取片段。保留旧进度测试，避免扩充大量关键词。
8. execution.py 基线已超 400，移出新增逻辑或用既有模块共用，避免增长，保留终态保护。每节通过对应验证后本地提交，完成时列出剩余风险。

## Review Triage Log

### 2026-12-13 — Review pass 1
- verdicts: 7 findings — high 5, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` 登录或模型未就绪时已经建会话却未保存，研究 retryable 无入口，聊天也可能重建。调整 opencode_native 的首次初始化和原操作重试。
  - `high` `bad_plan` collect_public_sources 的真实搜索在 before_send 之前，停止被误判未发。补搜索派工边界。
  - `high` `bad_plan` 发送后、ACK 落库前断开，opencode_readback 无 ACK 直接返回。增加可核实的发送前关联。
  - `high` `bad_plan` execution_runs 只验证正文和修订，saved_reference 漂移会被 project_chat.prompt 静默遗漏。补实际输入一致性约束。
  - `high` `bad_plan` child_evidence 清空词时选首句，_reference_context 转发输入标题。收紧主会话按需取证。
  - `medium` `bad_plan` project-chat-view 每次增量替换停止行导致确认与焦点丢失。要求同任务同代次保持控件。
  - `medium` `bad_plan` reconcile_edge.py 停止前次数由项目名推算，改为同步采集。

### 2026-12-13 — Review pass 2
- verdicts: 8 findings — high 4, medium 3, low 1, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` _parse_messages 已知 ACK 不检查显式父消息、终稿数与顺序，可能发布另一消息。与 Pending 统一严格性。
  - `high` `bad_plan` 搜索成功后 _messages 异常被归 executor_connection_failed，execution.py 只拦 paused 而非该 unavailable。调整搜索后不明状态与续答约束。
  - `high` `bad_plan` chat_context_changed 导致 _resume_task 拒绝且 control 无恢复入口。补原操作显式重试和已确认未发冲突的退出途径。
  - `high` `bad_plan` 替代任务未发时 require_initial_receipt 没有首发记录导致登录重试失败。按现有替代规则处理首发。
  - `medium` `bad_plan` 旧版长快照未变仍与新版单句不匹配。增加验证旧款原件后的最小投影。
  - `medium` `bad_plan` 只中 harbor 即选装饰句，含状态的事实查询被误拦。调整 child_evidence 的相关性和进度判定。
  - `medium` `bad_plan` project-chat-view 未考虑 turn.activity 的旧响应，子任务状态可能倒退。保护嵌套回执。
  - `low` `bad_plan` guide 原 401 行和测试原 1089 行，本轮又增加 5 行和 9 行。将本轮新增逻辑放进小文件或复用，避免扩大既有超限。

### 2026-12-13 — Review pass 3
- verdicts: 7 findings — high 4, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` creator_inputs 只排除带引用的聊天，取消未发的纯文本会进入设计委派。按原操作排除。
  - `medium` `bad_plan` inspect 发现输入文件不符后进入 write_outcome_review，not_sent 无法再核对。恢复原件后需可核对、按未发规则恢复。
  - `high` `bad_plan` executor_contract_unverified 和 opencode_native_skill_unverified 的暂停未纳入已发只核对。补服务和网页。
  - `high` `bad_plan` 已有 ACK 时 lookup 跳过 intent，用户消息明确正文矛盾也能发布。核对已存在的证据。
  - `high` `bad_plan` design-child 未走 require，read 在引用失效时会删字段。以原委派为准拒绝输入漂移。
  - `medium` `bad_plan` 标题 Harbor 与问题主体相同被消掉，只检索 altitude 会返回山的海拔。保留限定主体。
  - `medium` `bad_plan` Edge 停止场景没有 V1 派工后选 V2，单元只增修订。增加实际选择、正文、原回执比对。

### 2026-12-13 — Review pass 4
- verdicts: 6 findings — high 3, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` 已有会话 GET 网络故障仍为 outcome_unknown/not_sent，control 和网页不能重试。按真实未发边界恢复。
  - `high` `bad_plan` 另开替代会话时使用新 revision，chat_inputs 仍检查旧摘要导致已切换后必停。单独绑定已明确授权的替代输入。
  - `high` `bad_plan` 已有 session 的研究认证失败后 execution.py 允许新 CLI resume，覆盖未发操作。统一重试入口。
  - `medium` `bad_plan` 未发认证失败、引用冲突、scope 失败跳过 inspect。所有可重试的未发卡片均须核对文件冲突。
  - `medium` `bad_plan` 标识 1、2 被丢弃，可能混淆编号对象。保留编号和区分字母。
  - `medium` `bad_plan` 旧连接失败记录在 _snapshot 读完游标后才调 reconcile，首帧事件与游标不一致。将该状态迁移放在取游标前。

### 2026-12-13 — Review pass 5
- verdicts: 8 findings — high 5, medium 2, low 1, false 0, maybe-false 0
- findings:
  - `high` `bad_plan` 写入冲突核对和重试同为 recover，重复核对可导致重派。分离只查与重试意图。
  - `high` `bad_plan` 派工窗口没有复查研究选择代次，选项更新不变修订号。补搜索与模型派工复查。
  - `medium` `bad_plan` 登录前 GET /api/location 等超时为 unavailable，无原生会话导致首聊无重试。明确预检未发。
  - `high` `bad_plan` 搜索 POST 后网关 504 被归 retryable，resume 可新发。明确未知走只查。
  - `high` `bad_plan` 缺 chat 摘要时 require 默认重建，不能证明输入不变。重试须有证明。
  - `high` `bad_plan` 替代 memory 使用未过滤 main_records，会带入子任务。与普通聊天共用过滤。
  - `medium` `bad_plan` “中毒状态如何解除”被 _STATE 判作进度。只把明确任务状态问句按进度处理。
  - `low` `bad_plan` execution.py 旧 433 行新增 2 行，复用终态判断避免扩长。

### 2026-12-13 — Review pass 6
- verdicts: 9 findings — high 4, medium 5, low 0, false 0, maybe-false 0
- findings:
  - `high` `patch` 0004a54 的搜索意图可能早于派工标记。4114794 识别旧标记，保留核对不重发。
  - `medium` `patch` 已就绪但历史 GET 超时没有恢复入口。c3dc18b 仅在尚未派工时按未发处理。
  - `high` `patch` 恢复时重算替代记忆导致 V1 被 V2 拒绝。725e7e1 只在实际派工前加载，V1 迟到回执只读。
  - `medium` `patch` 访谈来源不在筛选后集合时 next 失败。7be5dd6 缺项跳过且不转发。
  - `high` `patch` 登录未就绪时版本改变，无安全退出。fa87245 沿用上下文冲突，拒绝重试并可明确取消。
  - `medium` `patch` 替代首轮之后的未发操作仍没有取消。ba7964f 仅排除首轮。
  - `high` `patch` 单字中文主体丢失，狼的速度误取熊的速度。9dc3573 保留单字。
  - `medium` `patch` URL 仅比前缀多带无关引用。a3c2d8a 复用 Markdown 完整链接提取。
  - `medium` `patch` 403 与 429 和无效结果写入同一原因。02c65b7 用现有检查点 blocker_message 区分，验证 SQLite，保留重试协议。

## Design Notes

沿用 AD-8 的操作指纹与已有回执，同一原生消息、结果和输入都要可溯源。不将 uncertain 标记当次数。复用现有适配器和发布逻辑。

## Verification

- `logs/local01/remote/venv/Scripts/python.exe -B -X utf8 -m unittest workbench.tests.test_execution_control workbench.tests.test_execution_result_recovery workbench.tests.test_opencode_research workbench.tests.test_project_chat workbench.tests.test_operator_access workbench.tests.test_child_evidence workbench.tests.test_reconcile workbench.tests.test_auth_recovery workbench.tests.test_search_boundary workbench.tests.test_chat_inputs`。
- `node --test --test-concurrency=1 workbench/tests/execution-result-browser.test.cjs workbench/tests/project-chat-browser.test.cjs workbench/tests/chat-stop-preview.test.cjs`。
- `logs/local01/remote/venv/Scripts/python.exe -B -X utf8 -m workbench.tests.reconcile_edge`。复核 1 的[隔离实测](../../../../../logs/local01/workflow-build/checks/7.3-edge-a8af1e72bb0b47cd856e63139fdcc60a.json)使用 Windows、Edge、Studio 与 CLI。四组停止时的发送次数均由受控适配器实测，真实模型调用为零。聊天流式预览更新期间核对确认焦点并按 Enter 停止。

## Auto Run Result

Status: built

停止、核对、重试按项目、任务、代次、输入、模型与原生回执绑定。原始工程基线 0004a54，最终代码 02c65b71e652b70980d0745b2ee15fd326aae4fe。改动文件分组如下。

- workbench/execution*.py、gds_execution_state.py 区分只查、重试、取消、迟到回执和事件游标，CLI 与服务使用同一控制。
- opencode_native.py、opencode_readback.py、opencode_receipts.py、opencode_research.py 分离搜索与模型派工，核对原会话和消息证据。
- chat_inputs.py、child_evidence.py、project_chat*.py、session_memory.py、session_replacement.py 约束原材料、替代和主会话按需取证。
- workbench/web 中 conversation、execution、gds、project-chat 系列保留文案与焦点，拒绝旧回执覆盖。workbench/tests 的对应服务和浏览器测试、reconcile_edge 两个入口验证上表。
- 末轮小修 9 项（high 4、medium 5），无延期或驳回。建议 Epic 复核旧版无搜索凭证的保守核对、先后登录失败与跨版本替代在真实提供方上的行为。旧版缺证明时不重发，明确拒绝和配额证据独立记录。
- 服务 165、网页 68 项通过，含追加模块。执行命令、SHA256、退出码和日志在 logs/local01/workflow-build/checks/7.3-verify-{service,web,edge}-02c65b7.json 与同名 .log。补丁各节 7.3-fix-1.log 至 7.3-fix-9.log。各轮测试不累加。
- [最终 Edge + CLI](../../../../../logs/local01/workflow-build/checks/7.3-edge-8ed896021f5d48648a28d93bdd8f99fd.json) 聊天和研究各两组，停止前 0 或 1 次，恢复后均 1 次发送、1 次发布，事件重放无新增。V1 的游标 4 → 6 → 7，先用 CLI 完成，Edge 核对选定 V2 的版号和正文未改变。真实 Windows、Edge、启动票据、Studio、服务与 SQLite，合成材料，受控登录和原生提供方。没有真实模型请求、正式签认或发布。
