---
title: '7.1 共享工作台单人操作和只读观察'
type: feature
ticket: 1
created: '2026-12-13'
status: done
baseline_revision: '7be72083743957cd352a9feaffc0d030af3615e5'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 2
context: ["_bmad-output/initiative-local-01-workflow/DESIGN.md", "_bmad-output/initiative-local-01-workflow/EXPERIENCE.md", "_bmad-output/initiative-local-01-workflow/acceptance-contract.md", "_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md", "local01-workflow-requirements.md"]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

> 2026-12-14 · [OQ-5 决定](../../../acceptance-contract.md)适用于所有登录者。早期任务和复核记录中的独立所有者验证只反映当时版本，最新证据见[工程回读](../../../review-stories.md)。

## Intent

**Traces:** E07-REQ-01 E07-REQ-02 E07-REQ-03 E07-REQ-04 E07-REQ-05 E07-REQ-06 E07-REQ-07 E07-REQ-08 INV-1 INV-2 INV-6 INV-13 INV-14 OKR-6

**Problem:** 本机服务只识别入口，受邀端和本机可能同时改动同一工作区。

**Approach:** 工作区服务裁定操作轮次。用已核实的来源和主体区分本机与受邀端，独立检查签认资格。

## Boundaries & Constraints

**Always:** INV-1 项目版本隔离，INV-2 本人明确确认，INV-6 保留权限边界，INV-13 单人操作，INV-14 明确签认。按 AD-7 区分有效登录、轮次和所见凭据。

**Never:** 不以用户名或首登认定所有者，不接管、不改邀请或时限、不改账号模型、不代签。7.2 保存界面，7.3 核对任务回执，11.3 正向签认。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|---|
| E07-REQ-01 E07-REQ-08 OKR-6 INV-13 | 首登 | 两身份竞争 | 一人操作，越权写入零 | 不接受自报角色 |
| E07-REQ-02 INV-1 | 观察 | 切项目及主子会话 | 只读观察，可读已发内容和成果 | 无草稿、写入、接管 |
| E07-REQ-03 E07-REQ-04 | 交接 | 重启、过期和结束 | 仅原人重认证恢复，明确结束后重新登录 | 旧会话不能续写 |
| E07-REQ-05 INV-6 | 竞态 | 撤权、丢失来源或跨轮 | 先结束则不提交和派工 | 无认证拒读写 |
| E07-REQ-06 INV-2 INV-14 | 已预审 | 登录者分别核实与提交，另测无效登录 | 有效会话可签，失效则拒绝 | 同组合唯一决定，操作人不变 |
| E07-REQ-07 | 两项目 | 聊天与研究 | 复用登录，GPT‑6.2 Sol 会话独立 | 不换账户或引擎 |

</frozen-after-approval>

## Code Map

- `workbench/browser.py` BrowserSessions、`invited.py` BrowserGateway、`shared.py` DesktopGateway 负责一次性配对及逐次核验。保留隔离网关的白名单。
- `workbench/service.py` WorkspaceHandler 汇合 CLI 与浏览器。健康检查和配对不占轮次。沿用 `projects.py` 的 project_observation。
- `workbench/execution_runtime.py` 队列与实际执行异步。沿用 `opencode_research_login.py` 的工作区登录。

## Tasks & Acceptance

**Execution:**
- [x] `docs/adr/ADR-0035-local01-invited-access.md` 先更新应用权限约定。
- [x] `workbench/operation_rounds.py`、`workbench/tests/test_operation_rounds.py` 持久裁定首登与结束，验证重启、过期、并发。
- [x] `workbench/browser.py`、`workbench/invited.py`、`workbench/service.py` 绑定可信来源和轮次，保护读写、CLI 与 H1。
- [x] `workbench/execution_runtime.py`、`workbench/native_task.py`、`workbench/opencode_research.py` 重验队列、检索、before_send 和子任务登记，覆盖分支及重试。保留已派工回执。
- [x] `workbench/projects.py`、`workbench/execution_history.py`、`workbench/project_chat.py` 提供无初始化、调和、实时草稿的只读视图。
- [x] `workbench/web/workspace.js`、`workbench-ui/src/live/Studio.tsx` 展示角色、禁用原因与原人结束入口。观察端跳过登录探测、草稿、偏好、游标与待办恢复。
- [x] `workbench/tests/test_operator_access.py`、`workbench/tests/operation_edge.py` 验证矩阵、拒绝副作用与双入口。

- [x] `workbench/instance.py`、`workbench/__main__.py`、`workbench/execution_cli.py`、`workbench/operation_access.py`、`workbench/opencode_research_login.py` 把一次 CLI 命令绑定到开头的轮次。结束后旧请求不占下一轮，观察者明确只读，原生登录探测后启动前再次检查。验证跨请求及探测中途结束，保留 CLI 和配对现有用法。
- [x] `workbench/observations.py`、`workbench-ui/src/live/Observer.tsx` 仅展示已发送 TXT 的文件名及大小，覆盖主子会话和分支。不得公开原始附件、草稿和私有路径。
- [x] `workbench/cloudflare/acceptance.js`、`workbench/invited.py` 保持原隔离路线集合和真实站权限，隔离站让第二身份能读合成样本并显示只读、禁用新建。验证旧界面可用。
- [x] `workbench/tests/test_handoff_browser.py` 分别保留未核实拒绝与受控本人下的参数拒绝，验证两者。
- [x] `workbench/tests/operation_edge.py`、`workbench/tests/operation_edge.cjs` 保留顺序样本，补双 Edge 并发登录、同轮两端各发一次合成创建请求，按实际响应及项目落库核算成功和越权写入次数。旧页交接后不可重新写入。

- [x] `workbench/projects.py`、`workbench/tests/test_operator_access.py` 让中途失权的新建操作不留下可见项目。验证已存在的空目录、旧库和同名竞争均安全，不删除用户文件或目录，不向客户端提供物理删除。保持原有项目标识、路径防护、只读及重开。
- [x] `workbench/observations.py`、`workbench/execution_history.py`、`workbench-ui/src/live/Observer.tsx` 让观察者从进度查看不挂主消息的独立 GDS 子会话，覆盖已发送讨论、回复与 TXT 回执。仅限当前可见项目，复用原投影，拒绝泄露草稿及原生数据，定向测试。
- [x] `workbench/opencode_research_login.py`、`workbench/operation_access.py` 登录探测排队获锁后以及启动原生进程前核验，结束后不再探测或返回旧身份。测试等待期间交接，不扩大锁范围或死锁。
- [x] `workbench-ui/src/live/workspace-request.js`、`workbench/web/project-chat.js` 任何旧角色页面首次遇到明确轮次失效、访问过期、认证丢失时停用工作台、停止轮询、提示重新登录。保留已有草稿。验证 401 与非认证错误区分、旧标签和当前页面不互相误伤，重建 Studio。使用隔离 Edge 复核 UI，不调用真实模型。

**Acceptance Criteria:**
- E07-REQ-01: WHEN the first authenticated participant enters a new round, the service shall reserve operation rights for that identity.
- E07-REQ-02: WHILE an observer browses, the service shall expose published progress without changing shared state.
- E07-REQ-03: WHEN the authenticated operator explicitly ends the round, the service shall open the next round for a new login.
- E07-REQ-04: IF the operator disconnects or expires, THEN the service shall preserve that reservation until explicit authenticated release.
- E07-REQ-05: IF an observer requests editing, selection, preflight or dispatch, THEN the service shall reject it.
- E07-REQ-06: IF the caller has no valid signed-in session, THEN every H1 entrance shall refuse confirmation.
- E07-REQ-07: WHEN an authorized project task starts, OpenCode shall reuse the workspace login within that task’s isolated session.
- E07-REQ-08 (OKR-6): WHEN two identities enter concurrently, the verifier shall count operators and unauthorized writes across both entrances.

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。

### 2026-12-13 实施证据

从 4e964cb 到 71de248，按顺序更新 ADR-0035、持久轮次、入口认证、派工检查、只读投影、界面、Edge、全路由反例和提交前重验。权限控制覆盖授权 CLI，失效事务回滚。105 项关联 Python 检查通过，33 项 Studio 和 17 项网页检查通过。观察启动补测 5 项含重叠用例。首次 56 项检查中项目列表误拒，修正后 37 项复查及上述 105 项通过。

[受控 Edge](../../../../../logs/local01/workflow-build/checks/7.1-edge-e80bcf0516eb433b9c8b6dc47a41d43f.json) 双向首登，主操作人均为一人，旧会话 401，越权写、额外派工、实际模型调用和新签认均零。双项目库前后相同。[回归](../../../../../logs/local01/workflow-build/checks/7.1-guard.log) 与 [历史复用](../../../../../logs/local01/workflow-build/checks/7.1-login-prior-evidence-fd2c30a.json) 分开。未做正式双身份人工验证、实际启动器、真实 H1 或公网切换。

复核修订 1。隔离 CLI 重现跨轮改写和观察者 service_io 后，命令和浏览器启动的登录子进程绑定原轮次，原生探测返回后再核验。跨轮请求拒绝且下一轮无人占用。含 Windows CLI 与配对的 [63 项通过](../../../../../logs/local01/workflow-build/checks/7.1-revision-cli.log)。登录探测与启动为受控替身，未触及实际账户。

复核修订 2。主会话、子会话和分支以已发送消息关联 TXT 名称和字节数，排除原件、任务路径和操作标识。[20 项 Python](../../../../../logs/local01/workflow-build/checks/7.1-revision-observer.log) 和 [33 项 Studio 与构建](../../../../../logs/local01/workflow-build/checks/7.1-revision-observer-ui.log) 通过。

复核修订 3。隔离站沿用四条应用路由，在既有身份响应中提供角色，仅为隔离观察者返回核实的合成样本文字。[22 项网关检查](../../../../../logs/local01/workflow-build/checks/7.1-revision-acceptance.log) 通过。修正测试转发器未定义请求头后，[隔离 Edge](../../../../../logs/local01/workflow-build/checks/7.1-revision-acceptance-edge-pass.log) 用 workbench.tests.acceptance_edge 验证第一人新建、第二人只读切换样本和禁用创建。无正式网关变更。

复核修订 4。配对但未核实本人时返回 403 owner_unverified，受控身份下复用相同错误请求返回 400 invalid_request，数据库不变。[26 项通过](../../../../../logs/local01/workflow-build/checks/7.1-revision-handoff.log)，涵盖隔离 H1 合同、浏览器和派工控制。签认样本只在临时测试库内，未对实际项目签认。

复核修订 5。[三轮 Edge 与 SQLite](../../../../../logs/local01/workflow-build/checks/7.1-edge-c8ebedf1bb8946099b14829b934217ac.json) 保留本机先登和受邀先登，新增并发首登。三轮各一位操作人，均可回读主子会话 TXT 回执。并发轮受邀端 200 创建并落库，本机观察端 403 未落库。交接后原操作页及观察页写入均 401，两份原库摘要不变。成功写入 1，越权写入、额外派工和新 H1 均 0。使用独立 Edge 上下文和受控受邀身份，未测试正式身份或真实登录、模型与签认。

第二轮修订一。隔离样本重现失权留下可见目录。新增项目和既有目录均先在固定路径下暂存，发布前重验，只清理本次暂存文件，同名竞争按获胜目录和库重读。旧库保留原事务和身份。[39 项通过](../../../../../logs/local01/workflow-build/checks/7.1-review2-projects-pass.log)，含暂存后撤权、空目录、旧稿、同名、链接防护和服务重开。

第二轮修订二。无主消息的 GDS 任务在项目进度展示已发送的讨论、回复和 TXT 名称与大小。已关联任务仍走原会话，跨项目与已移除项目被拒。[4 项 Python、33 项 Studio 和构建](../../../../../logs/local01/workflow-build/checks/7.1-review2-standalone-pass.log) 通过。[隔离 Edge 三轮](../../../../../logs/local01/workflow-build/checks/7.1-edge-789846cabeeb4c83872cc52f96795cb3.json) 均在第二个项目核对独立子会话。无额外派工、模型调用、越权写入和新增 H1。

第二轮修订三。登录探测在排队获锁、原生启动前和结果返回时重验。等待登录锁期间不持轮次锁，任务回读和窗口启动各自受保护。CLI 在探测启动前及登录完成后再次核实原轮次。[51 项通过](../../../../../logs/local01/workflow-build/checks/7.1-review2-login.log)，含排队期间交接、原生启动前和返回前结束。进程与账户状态为替身，无真实登录。

第二轮修订四。首次明确认证失效或空 401 时关闭当前工作台、卸载 Studio、停止各轮询，保留草稿与其他配对。403 业务拒绝不退出。修正历史 TXT 用例对旧全局控制器的依赖，保留原断言。[构建、33 项 Studio 和 62 项网页](../../../../../logs/local01/workflow-build/checks/7.1-review2-retire-verified.log) 通过。隔离邀请页通过，双入口测试调整为显式多标签上下文后，[最终 Edge 三轮](../../../../../logs/local01/workflow-build/checks/7.1-edge-d9b2aeb69cda476daa2f2d54fee07cc3.json) 均验证旧页 401 后关闭。并发轮旧操作页和观察页均拒写，保留草稿，旧页重新聚焦 3.6 秒新增请求 0，同一受邀浏览器上下文重新登录可读。两份原库摘要不变，授权新建 1、越权写入 0。无额外派工、真实模型调用、真实登录或 H1。

### 第三轮复核与交接验证

- 第三轮四项补丁按顺序落在 47bfa68、c4ce5c0、8be3ad1 和 462b535。定向结果见同目录 7.1-review3-*.log。人工身份联合验证继续单列。
- [联合检查](../../../../../logs/local01/workflow-build/checks/7.1-release-guard-462b535.log) 原 143 项中 142 项通过。一例旧 CLI 轮次回执在 Windows 延迟发正文时复现连接中止。759b5e5 在认证后拒绝路由时有界丢弃小请求正文。复现对照 7.1-command-split-462b535.log 与 7.1-command-split-repaired-462b535.log，修复后 3 次均通过。[受影响的 41 项](../../../../../logs/local01/workflow-build/checks/7.1-command-repair-462b535.log) 均通过，包含失败用例和新增反例，与联合检查有重叠。
- 提交 759b5e560063582f19095c8a02bf4e1e3e944745 的网页 68 项、Studio 33 项、类型与构建通过。详见同目录 7.1-release-*-759b5e5.log。[受控 Edge](../../../../../logs/local01/workflow-build/checks/7.1-edge-99f61c7d58d54b8cb160a3ddec4c3215.json) 本机先入、邀请先入和同时进入，各一个操作人。竞争写入一次成功，一次拒绝。旧页 401，不再轮询，保留未发送草稿，可重新登录。越权写、额外派工、模型请求与新增 H1 均为零。未使用真实邀请身份或修改正式服务。AC-19 真实双身份与登录复用联合路径仍需另验。

## Plan Change Log

### 第一次复核修订

问题在于把单个 HTTP 请求当成整条 CLI 操作、只验证主站的纯文字浏览和先后登录。保持已通过的持久轮次、签名来源、旧网关拒绝、派工和 SQLite 检查、只读投影、既有拒绝断言及合成身份边界。按本地分项提交规则在原保存点修正相应段落。不要回退已验证的其他小节。

### 第二次复核修订

扩展失权检查至新建目录首次可见、登录探测获锁和旧标签收到拒绝。补足无主消息的 GDS 子会话。保留此前通过的各小节和各自提交，按原范围逐一修正后局部复验。只做本轮四项未勾选修订。涉及真实身份、模型的证据由协调方另行核对。

## Review Triage Log

第三轮 Quick。high 2，medium 3，low 0，false 0，maybe-false 0。前两轮有证据的原条件继续保留，以下在已有入口上定向修正。

| 结论 | 处置 | 核对依据 |
| --- | --- | --- |
| medium | patch | worker.mjs 的拒绝带 invitation_required，invited.py 也会返回空 403。现有页面关闭条件只处理 401 和三种明确码，补入邀请失效，保留普通业务拒绝。 |
| medium | patch | externalActivity 在主消息翻页后用 child_task_id 记录讨论，observations 只按主任务查询，progress 排除已关联任务。原主消息仅合并其已核实子任务的已发内容。 |
| high | patch | projects 在标记前、materials 在选名和摘要后未重验，read 返回慢请求结果前也未复核。补用现有权限检查，保护首个不可分割的文件动作。 |
| high | patch | 其他请求关闭页面后，已发请求的迟到响应被当成 401。execution、workspace、project-chat-children 会在 4xx 清除原操作，须按结果不明保留核对身份。 |
| medium | carried，人工证据 | AC-19。计划和实际 Edge 记录明确替换了原生执行器。现有版本登录复用与双身份真实联合路径仍待实证。未把历史 19bcc59 证据或受控账号当作本提交实测。 |


第二轮 Quick。high 1，medium 4，low 0，false 0，maybe-false 0。

| 结论 | 处置 | 核对依据 |
| --- | --- | --- |
| high | bad_plan | projects._project 先建目录，_load_or_initialize 先建空库，事务回滚后 _summary 仍判为 recoverable，权限失效可能造成可见变更。 |
| medium | bad_plan | project_child_chat.thread_for 允许无主会话的已有 GDS 任务，观察者原本只有从主消息查看讨论的入口。 |
| medium | bad_plan | LoginWindow.status 获锁后未重新核对权限，会在旧轮次结束后探测登录。 |
| medium | bad_plan | 其他标签收到 round_ended、access_expired 或 not_authenticated 后仍显示原身份并轮询，原用例仅验证服务端拒绝。 |
| medium | 人工证据 | 旧版双项目和模型证据真实，本轮登录和执行器受控。最新提交的实际身份与真实模型联合路径仍缺直接证据，不以自动测试补签。 |


首轮 Quick。high 2，medium 5，low 0，false 0，maybe-false 0。

| 结论 | 处置 | 核对依据 |
| --- | --- | --- |
| high | bad_plan | operation_access.operation 仅以服务当前轮次受理 bearer，instance 请求未跨调用绑定。打开项目和写入间结束会自动取得下轮。 |
| high | bad_plan | execution_cli 检查到 open_workspace_login 的原生状态探测之间未保留轮次，启动前也未复核。 |
| medium | bad_plan | observations 精简项目不提供 options、sources、option_state、design_inputs。__main__ 及 execution_cli 直接索引触发 service_io。 |
| medium | bad_plan | project_chat 允许仅 TXT，observations 的消息未取附件回执，Observer 的主子消息呈空白。 |
| medium | bad_plan | 隔离 acceptance.js 读取 sources.map，观察打开无 sources，原路由也无身份标记。 |
| medium | patch | test_handoff_browser 的格式反例在新身份检查处提前拒绝，定向复现 4 项中 1 项失败。保留身份拒绝并单独测试原参数约束。 |
| medium | bad_plan | operation_edge 真实浏览器按先后启动，越权写入计数为常量。并发验证尚缺同一轮合法与非法提交对照。 |


## Design Notes

共用服务侧权限判断，避免分散在按钮。旧网关不得借本机配对降级。客户端仅做提示。受控样本和正式身份分开报告。

## Verification

- 复核增量使用 `python -B -X utf8 -m unittest workbench.tests.test_handoff_browser workbench.tests.test_operator_access workbench.invited_tests` 和实际新增用例。带网关的测试使用 `logs/local01/remote/venv/Scripts/python.exe`。复用审阅前已通过且不受影响的记录。
- `python -B -X utf8 -m unittest workbench.tests.test_operation_rounds workbench.tests.test_operator_access workbench.shared_tests workbench.invited_tests workbench.tests.test_service workbench.tests.test_opencode_research workbench.tests.test_execution_control workbench.tests.test_project_chat_branch workbench.tests.test_handoff_confirm`，按小节分组运行。
- `npm --prefix workbench-ui test` 和 `npm --prefix workbench-ui run build`。
- `python -B -X utf8 -m workbench.tests.operation_edge` 隔离 Edge，记录写入与派工计数。正式身份需本人核实，单列双项目原生会话证据。
