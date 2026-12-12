# Local 01 要求与验收契约

原稿 Library 版本 8，625 行。验收表源为 §4 及 §6.1–6.3.1。所有场景在真实入口记录命令、执行器版本、初始项目与修订、原生结果、退出状态及实际读取者。

## 原稿验收对账

| 原稿 §4 场景 | 运行责任 |
| --- | --- |
| 第一次启动与再次启动、导入与切换 | E01.1–E01.3 |
| 网页接通、两个执行器、七项 GDS 与已有完整安装 | E02.1–E02.2 |
| 用 A2Z 提取、支柱体验、四层适用性与规则表 | E03.1–E03.3 |
| 两个可选入口、三轮与长期约束、同机访谈恢复 | E04.1–E04.2 |
| 主子隔离、异步执行、关页、并发、写入核对、会话缺失 | E02.1、E04.3、E01.3 |
| 人审退回、旧版迟到、独立交付、新意见与下游 ADR | E05.1–E05.2。Local 02 的 ADR 与 H2 由接收方验证 |

首个完整 TXT 用共享上限冲突让 G2 阻断，修订并复查，再由人在实际浏览器/CLI 走 H1。随后走一句创意和可选开关路径。自动化可核对守卫和合成交付格式，真实 H1 的依据仍由创作者提供。

## §6.3.1 论文与许可

| 入口 | 需保留的复用 | 验收依据 |
| --- | --- | --- |
| 提取机制 | LangExtract 示例驱动结构化抽取和原文对齐。使用一个已选执行器生成候选，本地核对修订、段落、偏移、短引文。归组于工作台服务 | 官方 A2Z `safe_dial` 的 M1 原文，以及中文 TXT 的跨段同机制和同参数。改变上限后只失效受影响的出处与引用 |
| SPINE 支柱 | SPINE 单条校验、改写、整组覆盖、冲突、补充、机制适配。用 Donchitos 的支柱模板及压力测试让结论落到实际设计取舍 | “预知代价/翻牌后揭示”的两处原文、有意张力和人工采纳/改写/拒绝历史 |
| G1 | 复用适用的 `check_docs.py` 文档与断链检查，适配本项目 GDD 和附件 | 缺附件和断链定位到原段；文档绿灯只代表结构检查 |
| G2 | 借用 Donchitos 常量登记与跨 GDD 一致性规则，比对 DBT 权威取值、作用域与单位 | 相同成本两处不一致时列出定义及两个位置 |
| G3 | 用跨系统场景推演，检查前提、动作、按序首条匹配和兜底 | 满包时 RT 中 `容量 ≥ 0` 遮挡 `容量 = 0`，输出实际匹配和遮挡分支 |
| G4 | 参考 A2Z `siege_deck_2d/MOD-06` 跨系统叠加及公式兼容检查。按 DBT、LED 的替换、加成、倍率、舍入、上下限复算 | 上限 10、已有 9、奖励 3 时预期到账 1，记录实际值与差异。旧证据与文档绿灯不能代替数值核算 |

复用来源由原稿锁定。记录每个被采用文件的上游提交、路径和改动：LangExtract 与 gamedev-skills 为 Apache-2.0，Donchitos、GDS、OpenBot、OpenCode 为 MIT，SPINE 提示使用 CC BY 4.0 署名标注改动。CopilotKit 开源组件若采用则按实际组件许可。Codex CLI 随包分发时保留适用 Apache-2.0 许可及声明。Z3 是 MIT 可选工具。本地代码必须区分真实复用、方法借鉴与选型小样。上游 A2Z 数据用于校准，原稿所核的代码仍未发布。

## 具体边界

- 七项 GDS：直调 `gds-brainstorm-game`、`gds-create-game-brief`、`gds-prd`。共用适配调用 `gds-gdd`、`gds-ux`、`gds-domain-research`、`gds-create-narrative`。白名单由服务强制，保留原生步骤和材料，存在完整宿主时也不发现或执行额外技能。
- 六个本地入口：`local01-design-flow`、`local01-gds-adapter`、`local01-grill`、`local01-extract-mechanics`、`local01-check-gdd`、`local01-review-pillars`。后三项可独立调用，返回候选、发生状态、证据和待人工决定。
- 检查记录绑定源修订、出处和适用层。G1 总是适用。按受影响条目和引用选择性失效，检查历史保留。MDA 融入原有工作流；仅核心体验受资源反馈回路影响时作推演。
- 访谈只问有据且会改变选择的事项。每轮 0–6，共三轮；空轮自动通过，单次最多 18；本项目答题数无终身上限。开关默认关闭，手动开启后可选 G1–G4/SPINE，按修订及稳定问题标识去重。
- 确认人、所见 revision、组合摘要及通过证据为确认身份。退回、自动任务完成和单项选择均不晋升 H1。重复导出同一确认时稳定可读，缺失项有诊断。
- 任务恢复必须先确认原运行和落盘归属，再决定恢复、补收据或等待核对。后台工具拒绝真实报告。助手只有派工，后端摘要不接受自由文本子结果回退。

## Requirements

### E01.1 建立和扫描项目

- **E01-REQ-01 — Project scan:** WHEN the creator opens or rescans the workspace, the service shall list its direct project directories without writing project data.
- **E01-REQ-02 — Project creation:** WHEN the creator submits a valid name, the service shall create or initialize the matching project directory.
- **E01-REQ-03 — Existing directories:** WHEN the creator selects an existing directory, the service shall offer initialization or recover its saved design.
- **E01-REQ-04 — Name rejection:** IF the project name escapes the root or names an invalid directory, THEN the service shall reject the request.
- **E01-REQ-05 — Shared selection:** WHEN the creator selects a project, the client shall load its own revision, options, messages, and available actions.

§1、§4 导入与切换。空根只读；雾港和钟楼独立；已有 GDD 可恢复；空目录先显式初始化；同名提示。验证 Windows 路径、重解析点、只读错误和重新扫描。

### E01.2 从 Windows 双击打开工作台

- **E01-REQ-06 — Windowless launch:** WHEN the creator double-clicks the launcher, the launcher shall open the browser at the verified loopback address without a console window.
- **E01-REQ-07 — Service reuse:** WHEN the same workspace service is healthy, the launcher shall reuse its verified instance.
- **E01-REQ-08 — Startup feedback:** IF the service cannot start, THEN the launcher shall show the cause and a retry action.
- **E01-REQ-09 — Shared CLI:** WHEN the creator starts the CLI from another directory, the CLI shall use its configured workspace.

§1、§4 启动。首端口被占有时打开实际端口；两次双击同一实例；CLI 从仓库外仍找到指定项目。并发启动只有一个工作区启动所有者，陈旧或异源服务记录不可复用。浏览器显示左栏、对话、正文与差异、公共表单，并复用 OpenBot MIT 交互元素。

### E01.3 提交聊天或导入中文文本

- **E01-REQ-10 — Chat source:** WHEN the creator submits chat text, the service shall save the original input as a project source.
- **E01-REQ-11 — Text source:** WHEN the creator imports readable TXT, the service shall preserve the original input and its source positions.
- **E01-REQ-12 — Invalid import:** IF the selected input is unreadable text or lacks a TXT extension, THEN the service shall preserve existing sources and revision.
- **E01-REQ-13 — Revision collision:** IF clients save from the same superseded base, THEN the service shall retain the competing results and show their difference.

§1、§4 导入。扩展名不区分大小写；无效样本 .md、图像和改名后二进制；已有完整 GDD 可进入校验；保存冲突不覆盖。

### E02.1 连接 OpenCode 与 Codex

- **E02-REQ-01 — Executor selection:** WHEN the creator starts work, the service shall use OpenCode unless the project selects Codex.
- **E02-REQ-02 — Execution events:** WHILE a task runs, the service shall report execution events only for the project bound at dispatch.
- **E02-REQ-03 — Session ownership:** WHEN an executor returns a session identifier, the service shall bind it to workspace, project, role, task, executor, and working directory.
- **E02-REQ-04 — Separate contexts:** WHEN a parent delegates, the service shall create independent execution context containing only the task inputs.
- **E02-REQ-05 — Parent projection:** WHEN a child reports results, the service shall construct the parent payload from verified structured design records.

§5.1–5.2。默认 OpenCode HTTP 和备选 Codex JSON 流分别从网页运行和 CLI resume；检查实际主 Agent 请求及历史无原始工具和复述 sentinel。结果格式无效可重试，无原答复回退。

各任务的子权限收敛至本次所需的入口。真实正向 resume 使用工作区、项目、角色、任务、执行器和工作目录匹配保存的原生会话 ID。Codex 使用 `exec resume <thread_id>`，不使用 `--last` 或 `--ephemeral`。已有任务绑定的项目是事件的消费者。工具原文及复述只进入独立详情。先记录派工意图，原请求是否送达未知时暂停核对，不换执行器补发。

### E02.2 使用七项 GDS 设计工作流

- **E02-REQ-06 — GDS discovery:** The service shall limit installed and discoverable GDS workflows to the seven entries in the design registry.
- **E02-REQ-07 — GDS invocation:** IF a direct or nested request names an excluded GDS workflow, THEN the service shall deny that dispatch.
- **E02-REQ-08 — Design routing:** WHEN the creator requests design work, the service shall route the intent to the applicable allowed GDS workflow.
- **E02-REQ-09 — GDD modes:** WHEN a creator submits a complete GDD, the service shall offer validation without rewriting that source.
- **E02-REQ-10 — Candidate binding:** WHEN a GDS task completes, the service shall register candidate artifacts with their original task and revision.
- **E02-REQ-11 — Optional PRD:** WHEN the creator requests an external PRD, the service shall generate it from the selected GDD revision.

§2、§6.2。三项直调、四项共用适配。验证干净及完整 GDS 宿主、上下游禁止路径、原件及 GDD 三模式、无头阻塞、分步问题续接、UX 两份输出及研究断网重试。

GDS 入口发现、直接或传递调用都受同一规则。GDD 原件保留 `gdd.md`、`epics.md` 和设计决定，仅在原生 Epic 中出现的玩法承诺归入来源明确的设计条目。分步模式需要作者的菜单答案时记住当前步骤。

### E03.1 从中文 GDD 提取有出处的规则

- **E03-REQ-01 — Rules:** WHEN a GDD first forms or gameplay changes, the extractor shall produce source-linked triggers, conditions, results, and constraints.
- **E03-REQ-02 — Grouping:** WHEN rules describe one player operation, the extraction entry shall present them as one mechanism.
- **E03-REQ-03 — Unresolved input:** IF a rule detail lacks explicit source support, THEN the extraction entry shall record the unresolved detail.
- **E03-REQ-04 — Targeted invalidation:** WHEN revision changes affect rule inputs, the service shall invalidate affected records and their dependents.

§2.6、§6.3.1。对照 safe_dial 原句与中文跨段源。保留 rev、段、文字位置、短引文、原文/推断/舍弃；未定溢出不伪造数值。

从初稿 J 走 X→K→L。规则关联适用范围、例外、支柱或核心循环。保留只改标题的有效提取；遇到阻断、退回某段或玩法内容改变时从 M→J 只使关联提取与依赖证据失效。

### E03.2 核对 SPINE 支柱与视觉

- **E03-REQ-05 — Pillar critique:** WHEN the creator reviews pillars, the pillar entry shall cite individual issues, group coverage, and mechanism fit.
- **E03-REQ-06 — Pillar decisions:** WHEN the creator disposes of a pillar finding, the service shall retain the decision and reasoning for the draft.
- **E03-REQ-07 — Visual direction:** WHEN the creator reviews the design portfolio, the service shall show visual and interaction evidence for that revision.

§2.3、§6.3.1。SPINE 六种评审与有意保留张力。以代价预判/翻牌为例。可观察问题，视觉引用 GDD 或 GDS UX。

### E03.3 运行并展开 G1 至 G4 核验

- **E03-REQ-08 — G1 structure:** WHEN the creator checks structure, the checker shall report required material and unresolved references with source positions.
- **E03-REQ-09 — G2 references:** WHEN the creator checks consistency, the checker shall compare scoped definitions and consuming terms against their authority.
- **E03-REQ-10 — G3 behavior:** WHEN the creator checks behavior, the checker shall report matched paths, covered defaults, and demonstrated unreachable promises.
- **E03-REQ-11 — G4 calculation:** WHEN the creator checks compound values, the checker shall recompute outcomes from declared inputs and ordered calculation steps.
- **E03-REQ-12 — Applicability:** WHEN a layer does not apply, the checker shall record the reason for excluding that layer from the count.
- **E03-REQ-13 — Rule tables:** WHEN the design needs shared values, ordered branches, or compound values, the workbench shall expose the applicable DBT, RT, or LED evidence.

§2.4–2.6、§4、§6.3.1。G1 总适用。检查过期、失败、问题均不计绿。G2 两处成本；G3 满包分支被遮挡；G4 10/9/3 预期到账1。

公共表单固定显示项目、编辑版本、最近 H1、当前环节、下一操作及四层通过数／适用数。逐层可见待检查、通过、有问题、待复查、理由明确的不适用。未知适用性或缺失应有材料时保留待检查或有问题。

### E04.1 保存项目级选择

- **E04-REQ-01 — Research state:** WHEN the creator skips research, the service shall suppress research prompts until the creator explicitly restarts research.
- **E04-REQ-02 — Narrative fit:** WHEN narrative changes a core decision, outcome, feedback, or pillar, the service shall allow one evidence-linked suggestion.
- **E04-REQ-03 — Decline state:** WHEN the creator declines narrative, the service shall suppress suggestions until the creator explicitly reopens narrative.
- **E04-REQ-04 — Late suggestions:** IF a task returns after its option changed, THEN the service shall honor the project's current choice.

§1.3、§4。项目独立、重新打开/CLI/改稿后保持；叙事纯换皮不建议；迟到建议与旧产物都核对。

重开保留历史决定及成果。研究只有用户跳过才保持静默，失败可重试。未回答的叙事建议保留一个入口，不重复弹出。对照前置项目开关与实际修订核对迟到结果。

### E04.2 定向访谈可暂停恢复

- **E04-REQ-05 — Interview scope:** WHEN the creator starts focused questioning, the service shall limit the interview to selected A2Z or SPINE topics.
- **E04-REQ-06 — Interview cap:** WHILE an interview is active, the service shall limit it to three rounds of zero to six questions each.
- **E04-REQ-07 — Interview continuity:** WHEN the creator resumes an interview, the service shall recover current round, remaining allowance, and answered questions.
- **E04-REQ-08 — Relevant questions:** WHEN the interview proposes a question, the service shall cite the decision, source, relevance, and suggested answer.
- **E04-REQ-09 — Interview deduplication:** IF the related source and decision remain unchanged, THEN the service shall retain answered questions without asking them again.

§2.2、§4。7 问首轮最多6；19 项本次最多18；1/0/0；跨入口保持第2轮 4/6 与已答；下一访谈允许长期累计超过100。

保存暂停、结束时的待决事项与当前余量。无待决项的轮次自动通过。回复与相关修订决定后续问题，同义、无关改动和跨入口重启均不重复提问。

### E04.3 恢复后台任务与写入结果

- **E04-REQ-10 — Reconnect:** WHEN a client reconnects, the service shall replay durable events from its last observed cursor.
- **E04-REQ-11 — Stable operation:** WHEN an operation is resubmitted with identical input, the service shall return its existing result or state.
- **E04-REQ-12 — Known write:** IF a committed write lacks a receipt, THEN the service shall recover its receipt from verified operation ownership.
- **E04-REQ-13 — Unknown write:** IF the service cannot determine write ownership, THEN the service shall pause that step with a visible outcome-review state.
- **E04-REQ-14 — Missing history:** IF the original execution session cannot be read, THEN the service shall start a replacement using stored project memory.
- **E04-REQ-15 — Late candidates:** IF a task's original revision is superseded, THEN the service shall keep its output as a candidate in its original project.
- **E04-REQ-16 — Stop request:** WHEN the creator stops a running task, the service shall retain its last durable checkpoint.

§4、§5.3。停止及重试；关页不停；进程／同机重启；写前、已写无回执、归属未知；事件去重；两个项目 Codex 历史和显式回退。

仍活跃运行应重连。先确认尚未执行且基修订仍有效才用原标识恢复。相同标识不同输入报冲突。已落盘依据操作标识核对，只补回执。无法归属显示原因和待核对差异，单步暂停。原历史不可读时显示缺口、保留旧引用、用本项目的决定及检查点开新会话。任务卡包含项目、任务、基础修订、实际状态和独立明细。按游标及记录 ID 衔接并去重回放。

### E05.1 呈现可签认的实际组合

- **E05-REQ-01 — Review materials:** WHEN the creator opens a review, the service shall display the complete current portfolio and its difference from the last confirmation.
- **E05-REQ-02 — Eligibility:** IF required material, current passing evidence, or pillar disposition is missing, THEN the service shall withhold H1 eligibility.
- **E05-REQ-03 — Return item:** WHEN the creator returns an item, the service shall record the item, reason, person, and reviewed revision.
- **E05-REQ-04 — Deferred observation:** WHEN a permissible detail is deferred, the service shall record its owner and next verification action.

§3、§4。待审状态和差异重开后不变。完整 GDD、机制/规则表、支柱视觉/UX、证据、退回与可延期；已确认 v3 上起草 v4。

材料完整、当前适用证据通过、支柱审阅已处理且无核心阻断，是进入待人审和最终签认的共同守卫。可选入口选择不直接计入资格。

### E05.2 创作者签认并独立导出

- **E05-REQ-05 — Compare at confirmation:** WHEN a creator confirms, the service shall verify the submitted review identity against the current eligible portfolio in the confirmation transaction.
- **E05-REQ-06 — Reject stale review:** IF the reviewed portfolio changed, THEN the service shall show its difference and request renewed review.
- **E05-REQ-07 — Confirmation record:** WHEN H1 succeeds, the service shall record the creator, time, seen revision, and immutable snapshot reference.
- **E05-REQ-08 — Stable export:** WHEN the creator exports H1, the service shall return the original design and machine-readable decision for that snapshot.
- **E05-REQ-09 — Independent reader:** WHEN a recipient opens the handoff, the recipient shall identify the confirmed design and decision using delivery files alone.
- **E05-REQ-10 — Handoff diagnostics:** IF a required handoff item is missing, THEN the reader shall report the missing item.

§3、§4。两客户端提交旧待审版本拒绝；H1 只由作者签认；重复导出 v3 同快照，即使 v4 草稿。Local 02 校验设计后在其产品中加载 ADR；不在此运行 H2。

同一所见修订及组合/证据身份，无论重复请求 ID 相同或不同，都返回原决定。旧请求不能刷写最新 H1。标记草稿、已确认和被取代状态。执行器没有签认端点的凭据或输入。浏览器／CLI 的创作者签认使用隔离的服务权限。包须通过相对来源定位可读正文、素材、机制出处、适用规则表、延期与人的决定，校验成员一致性。独立读不依赖执行器会话、数据库或凭据。外部等价组合由接收者按其支持格式接入。
