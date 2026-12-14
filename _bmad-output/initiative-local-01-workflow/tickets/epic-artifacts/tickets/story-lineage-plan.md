---
title: "核对旧稿、来源与复用记录"
type: feature
ticket: 2
created: '2026-12-13'
status: done
baseline_revision: '43cfaa58598c583646cfe53040ee896b1e0f4618'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick, quick, quick, quick, quick]
review_loop_iteration: 4
followup_review_recommended: false
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md, AGENTS.md, docs/agents/12-execution-rules.md]
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E06-REQ-07, E06-REQ-08, E06-REQ-09, E06-REQ-10, E06-REQ-11, INV-1, INV-8, INV-11, INV-15, OKR-5.

**Problem:** 摘要能找回成果，无法分清不同设计沿用的具体来源及旧 TXT 的可核验范围。

**Approach:** 在项目目录中核对原件及每条来源关系。按版展示，创作者核对后显式追加复用，旧稿原样直接查验。

## Boundaries & Constraints

**Always:** INV-1 项目与版本隔离，INV-8 同一操作幂等，INV-11 逐件查验归属，INV-15 显式选材。E06-REQ-07 保存来源，E06-REQ-08 核实复用，E06-REQ-09 旧稿原件，E06-REQ-10 拒绝猜认，E06-REQ-11 对照两稿，OKR-5 跨稿误入为零。保留历史原件、旧签认、已存回执和现有配对权限。更新不回写原件。

**Never:** 不把预览、修订草稿或未知来源自动算作正式依据。不展开来源的其他后代。正式创作门槛归 8.1 和 8.2，交付匹配归 11.1。不得改变正式权限、绕开配对、操作真实工作区、模型、凭据、公网、签认或导出。

## I/O & Edge-Case Matrix

| ID | 条件 | 输入 | 成功 | 异常 |
|---|---|---|---|---|
| E06-REQ-07, INV-11 | 发布派生组 | 已核实的来源及附属文件 | 一次公布逐件身份、来源版本及当时文件名、根与配组 | 中断、缺件或摘要不符不可冒认 |
| E06-REQ-08, INV-8, INV-15 | 明确核对适用性 | 指定稿及来源的确切版本 | 只追加一条可追溯关系，重放同结果 | 未确认、歧义或冲突拒绝写入 |
| E06-REQ-09 | 旧项目无简报 | 导入完整 TXT，模拟中断并重启两次 | 原始字节不变，预览与直接核验可用 | 不可读显式提示，不增版本 |
| E06-REQ-10, INV-1 | 跨项目或重名 | 同内容旧件、改名、错误关联 | 分别标明待核对 | 未核实关系不作已选输入 |
| E06-REQ-11, OKR-5 | 两主会话共用简报 | 两稿后更新简报并只为一稿复用 | 两稿保留原来源，仅新增指定关联 | 误入另一稿的记录数必须为零 |

</intent-contract>

## Code Map

- `workbench/execution.py` 的 ExecutionStore.complete 和 `workbench/gds_publications.py` 的 verified_groups 已有保存事务与逐件证明。复用核对链。主来源 selected_source.id、候选 ID 与每个成员的 source_id 不可混用。
- `workbench/artifact_catalog.py` originals、`workbench/artifact_revisions.py` history/save 已按项目回读。保持原回执中元数据格式兼容。核实 `workbench/gds_sources.py` 与 `workbench/intake.py` 的原件、编码及附属件。
- `workbench/execution_runtime.py` dispatch 和 EXECUTION_ROUTES 贯通配对服务及共享网关。沿用授权路径。按需同步 `docs/adr/ADR-0035-local01-invited-access.md` 的范围记录，不赋予新权限。
- `workbench-ui/src/live/Studio.tsx` 挂载 ArtifactCatalog，`workbench/web/workspace-request.js` 是构建产物。改源码和桥接，保留 `workbench/web/gds.js` 直接核验入口。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/artifact_catalog.py`、`workbench/artifact_lineage.py`、`workbench/tests/test_artifact_lineage.py` 接入旧 TXT 原件与待核对状态。测试编码、历史只读、中断和重开。
- [x] `workbench/execution.py`、`workbench/gds_publications.py`、`workbench/artifact_lineage.py` 与测试固定每项来源，保存事务内登记，验证旧记录证据、共有祖先、配组及修订前后两稿。
- [x] `workbench/execution_runtime.py`、`workbench/execution.py`、`workbench/artifact_lineage.py` 与服务测试提供按版回读和显式核实复用，覆盖表中反例与并发重放。
- [x] `workbench-ui/src/live/ArtifactCatalog.tsx`、`workbench-ui/src/live/artifacts.ts`、桥接、样式和 `workbench-ui/test/artifacts.test.mjs` 实现来源、预览、核对与错误反馈。重建并验证受跟踪的交付资源。
- [x] `workbench/tests/artifact_catalog_edge.py` 复用其隔离设施为本切片补真实 Edge 自动验收，记录来源对照和旧稿原文结果。可独立建 `workbench/tests/artifact_lineage_edge.py`。
- [x] `workbench/gds_sources.py`、`workbench/artifact_lineage.py`、`workbench/artifact_catalog.py` 与测试核对恢复件与项目声明，无论从目录、选材、直接校验或派生回读进入都用同一原件。保留无简报直接核验。对已有 `intake_source.edit_source_id` 指定的 TXT 修订，按当时可查父版本、文件名和配组显示直接来源，区分普通上传、旧表无该列、无效引用和生成 GDD。不得根据唯一候选自动认领。保留原始字节、旧签认和历史未知标记。
- [x] `workbench/gds_publications.py`、`workbench/gds_execution_state.py` 与定向测试重新验证创作者引文和校验发现。用实际保存的 initial_prompt、提交前可得的 checkpoint 答复或逐步回复证明对应来源及位置，防止残缺引文进入。避免重复保留原文或改变公共字段。旧有效回执继续可用，历史缺证明的不得升级为可信。校验报告至少一条有效发现。对照真实解析器的正反样本。
- [x] `workbench/design_portfolio.py`、`workbench/execution_choice.py` 及测试使 UX 选材及主助手 GDS 记录遵循同一组核验，排除不合格组，保留正常配对、非 GDS 记录和历史快照。无循环调用，不破坏原有条件或预置样本。
- [x] `workbench/artifact_revisions.py`、`workbench/artifact_lineage.py` 与测试在只读投影中沿确切父链保留多次修订的所属 GDD 及待核对标志。不得改变旧回执摘要、借用原配组、把草稿提升为正式材料。
- [x] `workbench-ui/src/live/ArtifactCatalog.tsx`、`workbench-ui/src/live/ArtifactLineage.tsx` 与界面测试修复刷新竞态。未返回的详情不能退出编辑导致文字丢失。复用已写但回执丢失后刷新，按相同操作、目标和来源核对成功才能收起待核对，其他情况允许原操作继续核对或离开。每个独立修复带测试和重建交付资源，验证后分别提交。
- [x] `workbench/tests/artifact_lineage_edge.cjs` 和 `workbench/tests/artifact_lineage_edge.py` 在隔离 Edge 实测丢回执后刷新、刷新中开始修订等受影响情形。保留既有原操作重放断言。明确 6.2 实际验证的后补复用范围。
- [x] `workbench/gds_sources.py`、`workbench/web/mechanics.js` 和测试，先从项目记录锁定最新已收 TXT 及版本界线，再判是否可用。新版损坏不将较早版本自动变回当前或备选父稿，目录仍可直接查验完好历史版。关联处采用相同边界，区分正常非 TXT 更新和当前有效新生成稿。
- [x] `workbench/project_chat_context.py` 和测试，普通聊天按需请求某子会话时也必须校验原组、原文和任务，残缺、撤销或不符的组不能注入正文、引用或材料。核对已存回执重用时的失败关闭，保留可用组、运行中提示与会话隔离。
- [x] `workbench/mechanics_revisions.py`、`workbench/projects.py`、`workbench/web/index.html` 及测试，普通 TXT 无明确父稿不沿用其他稿的机制和规则通过项。取消默认“采用已接受的上一版”，同名同内容也不认领。选择原稿后的局部复验及历史已存证据保持可用。直接覆盖现有入口与受影响的规则和机制测试。仅在既有用例意图明确为修订时补显式父稿的准备数据，保留所有旧断言，另补独立导入的反例。
- [x] `workbench/artifact_lineage.py`、`workbench/gds_publications.py` 和测试，将新写组的发布时有效性与组同时固定，迟到后误改为 current 不可成为可信输入。过往完整记录继续核验，不改历史组。保留合法迟到历史的可查性和旧有状态降级的反例，不削弱判据。
- [x] `workbench-ui/src/live/ArtifactLineage.tsx`、`workbench-ui/src/live/artifacts.ts` 与界面测试，借用修订日志模式在复用发送前按工作区、项目、版本保存最小操作身份。整页重载或重挂载后，在对应稿中按原操作、来源和目标回读核对，无重发，未解决仍可手动核对或离开。禁止串项目、记录原文或凭据。构建并核实跟踪资源。
- [x] `workbench/tests/artifact_lineage_edge.cjs`、`workbench/tests/artifact_lineage_edge.py` 扩展隔离 Edge 验收，在回执仍未核对时 page.reload()，验证原操作核对及写请求次数，保留目录刷新和手动重放用例。可将新增场景放在独立脚本，均须小于 400 行。
- [x] `workbench/handoff_passages.py`、`workbench/intake.py` 和受影响测试，在原规则下已保存的历史退回回执按原有可信依据继续定位并阻断。不得让新独立 TXT 继承上一稿的意见、机制或通过项。用真实历史形态的 A、B 及其退回凭据，与新增独立 C 对照。仅兼容已存历史，不授权交付。与下一项共用最小版本边界。
- [x] `workbench/artifact_lineage.py`、`workbench/projects.py` 和测试在显式 TXT 修订同一事务固定直接父组的版本、原名、摘要和组身份。重读逐项比对，父件数据改动不得漂移为错误来源。普通上传与无证历史不得推认。覆盖新旧表、同名、合法文件名改动、重放中断。保留原始 TXT 核验。
- [x] `workbench/gds_publications.py`、`workbench/project_chat_context.py` 和测试共用研究报告的正文与引文回读核验，研究 records 为空仍须核实。报告引文异常时，目录复用、原关系、主对话与历史等不再给出可信结论。沿用现有合法研究样本及执行器配置。
- [x] `workbench/execution_history.py`、`workbench/web/execution-history.js` 与测试，同一证据规则也用于旧 GDS 回执，不能因缺两个合同标识变为当前。保留历史阅读，明确待核对与下一步。非 GDS 结果和真迟到状态照旧。
- [x] `workbench/artifact_catalog.py`、`workbench/gds_publications.py`、`workbench-ui/src/live/ArtifactCatalog.tsx` 与测试，对已登记组缺任务、尝试、父回执、工作流、成员或状态不符等也要按组计一次待核对。只剩被拒组时不要误导为空项目。界面变更同步构建，只针对有登记或真实发布依据的组，未发表中间件仍不可见。
- [x] `workbench/web/gds.js`、`workbench/web/execution.js` 等真实选材调用和测试，完整新清单移除失效输入，清除残余选择，不再提交该身份。不把缺字段、增量或乱序旧响应当作较新完整清单。复核当前旧件核验、项目切换、并发轮询、历史可读和正常 GDD 选择。保持所有旧断言。
- [x] `workbench/handoff_passages.py`、`workbench/artifact_lineage.py` 与测试。对有新合约的 TXT 修订，后继稿预览及退回意见沿用前，使用同一直接父组记录检查。A、B 可选，C 明确基于 A，父 ID 误变为 B 或父名变化不能跨稿。缺证不得变成有效继承或解除自己已存的退回约束。保留无合约的历史退回兼容、普通导入和明确父稿正常路径。
- [x] `workbench/gds_sources.py`、`workbench/gds_execution_state.py`、`workbench-ui/src/live/ArtifactLineage.tsx` 和实际派工链测试。按原文核验绑定预览时的全部原件，逐件版本、原名和摘要须一致。相同行号和版本号下原文或名称变化、恢复件缺配套时，阻止按旧预览派工或加载错误输入，提示刷新。用最小方式解决，保留原 source_id 和历史签认。不要引入新授权或自动任务。核对正常直验和旧表兼容，若改前端需同步构建。
- [x] `workbench/gds_sources.py`、`workbench/web/mechanics.js` 和测试。旧件起初不可读，已有新 TXT 后又恢复，同修订和更晚修订均保持 TXT 为受理父稿。网页与服务的编辑、机制、支柱候选一致，直接核验仍可看历史。避免再次在网页独立推断。
- [x] `workbench/artifact_revisions.py`、`workbench/artifact_lineage.py` 和测试。手工修订研究报告后，按实际所选正文逐版核对已验证引文。无引文、换成未核网址的稿件能作为草稿回读但不能当来源，原关联回读也要查证，正常保留原引用的修订仍可明确复用，简报不受影响。保留历史原件和回执摘要。
- [x] `workbench/gds_publications.py` 与目录测试。旧组无 artifact_group，仅首条引用残缺、余项和凭据证明发布存在时，按组计待核对，不能报空。保留非 GDS、未发布文件和有效历史路径。核对缺件不崩溃不重复计数。

**Acceptance Criteria:**
- E06-REQ-07, INV-11 当从另一个主会话打开成果时，摘要应能逐项核对项目、逻辑 ID、版本、文件名、类型、时间、摘要、工作流、任务及每项来源和组、所属 GDD。
- E06-REQ-08, INV-8, INV-15 当创作者核实并明确复用后刷新时，指定稿应能同时找到原依据和新增记录。
- E06-REQ-09 当无简报的旧项目重新打开时，工作台应允许按原文直接核验。
- E06-REQ-10, INV-1 若原件来源无法证明，工作台应明确提示待核对及补充依据的下一步。
- E06-REQ-11, OKR-5 当用户跨会话比较两稿时，记录修订前后两份来源版本、名称及关联数量，预期只有一次明确复用造成一条增量。

## Implementation Notes
- e145aa9502a77d92c295b5ce2fc285d80ef93807 — 旧稿只读登记，按原始字节、编码和文本核验。21 项定向检查通过。
- d72eecc75ef76306ef2a99f705a46d5eb025ce47 — 同事务写入逐件来源和组。66 项加标准 discover 方式的 13 项叙事检查通过。
- 7764f973848e8a9d71ab57cd87456c00a8f20337 — 按版核实复用与操作回执。35 项目录检查通过，公网未启用。
- 2fe15d89eb6f7efcf3cf183925d976733ab0c2d2 — 工作台来源、核实与回执。24 项界面检查、交付资源构建比对通过。
- 8e6a462d5209821ecffff5eb306cca2067cb5015 — 隔离 Edge 真实配对及操作，合成样本。两稿由各一条变为 A 两条、B 一条，旧稿原件未变。
- 9724723cb11a3093cda1aa594ed27adfd518135d — 恢复件及明确父稿。38 项通过。
- 6ac20c08204a94a666a8895e2deb99ca2bcfc992 — 引文和报告核对。50 项通过。
- afb6ddbf35a8c35dea2c6829565d6ea0ece452c8 — 直接选材与主助手。55 项通过。
- 3fd134eb8b05dfa0b5f5c8f2a2a2bb6a042978fe — 历史根与核对状态。49 项通过。
- 9ed5ab42cb8de17433acdb586adec6e689358144 — 刷新保护编辑内容，25 项界面检查通过。另有 80276db4726ef32a3b8b911661111de550edb154 修复丢回执后刷新，26 项界面检查和构建通过。
- 29d2fa6d70317c736d020767ff89d084051ea6b6 — 隔离 Edge 复核新增两条刷新路径。合成材料，三次客户端中断日志，页面无错误，数据库一致。
- d19411e10e63b8b87f3c5da6567621a487cda45a — 最新 TXT 损坏时保留历史，取消旧版回升为编辑候选。10 项通过。
- fbfac66dc475da315da4c875ccf9d636dc84b241 — 主对话按需引用和重读。10 项通过。
- 9c2a73c2024ae3bd7d8fb939d60ca6cf6d93eeee — 未指定父稿独立导入，修订显式认领。有关机制、规则、CLI 和入口共 106 项通过。
- 69437bd6ab847e506239ad157e0d73ef1e7d1881 — 新组登记发布状态。目录 54 项通过。扩大 GDS 套件后另有一个旧测试替身错误。
- e618a86a4d2a4d6c2ca3d59be7799f24fe01196b — 重载复用回执恢复。30 项前端检查及构建比对通过。
- 97869d9356e98512a074b57e7d500480fc275d89 — 隔离 Edge 真实重载，待核对回执未重发。

- ec560990073f42c31cbd6a945e938a1ca24381ca — 原测试将技能表误作策略插件表，无法验证实际技能身份。仅校准测试响应并新增缺策略拒绝断言。原失败记录保留，修正后全部 42 项 GDS 检查通过。
- c41e3fe2ba0e1bfa6292ecd1f031d2ca09700e06 — 旧退回定位和独立导入阻断对照，历史回执未变。
- 90af252fb9bf9994c82709afdd81cb7607dd4bdd — 显式修订冻结并复验直接父组。22 项目录和规则及 14 项退回和机制检查通过。
- b038bf790e592b9a2eb41041557635077a35d486 — 统一研究正文和引文复查，44 项通过。
- 3a83492eea54bde6a2bae6b0b6e4229446f88e30 — 历史成果明确待核对，57 项后端和 44 项网页检查通过。
- d6aa523bd98a22400218bd3b4baa8c2ffc15e1f5 — 按组计算待核对项并修正空提示，62 项目录及 31 项界面测试通过。
- c82193fff8563f214edc9310b4043f4d1978c70a — 完整清单撤销、乱序更新和提交前复核。44 项后端、17 项 GDS、19 项网页和隔离 Edge 验证通过。
- 6c5b8482207031d942e5963539d231d8ec250a32 — 退回和后继预览核对已存父稿，19 项通过。
- 3a7d7b3d1bf8d7a4af8485b2404c333a3b6e1992 — 原文核验锁定预览时全部文件，35 项服务、6 项网页、31 项界面及隔离 Edge 通过。
- c51deb2c077f4873b1f146ee09ee6c06d7e1354d — 受理父稿资格由同一处给出，34 项后端与 12 项网页通过。
- 547e7aee3db8dce1303e34556e41477456d0754f — 研究修订检查当版引用，26 项通过。
- 8a491e1ec6762cee2d466fbfacf6234b83793c9d — 旧组以剩余有效成员凭据识别并计数，目录全套 70 项通过。

## Plan Change Log

- 2026-12-13，第 1 次修订。根据下方第 1 至 8 项收紧原件、引文、可信选材、修订渊源和刷新恢复。避免摘要和实际选材矛盾、修订丢文字和回执锁死。KEEP 已验证的 5 个独立提交、原件直读、不可变回执、两稿显式复用、原生验证和隔离 Edge。用户要求始终保留既有提交。以 8e6a462d5209821ecffff5eb306cca2067cb5015 为修复起点，逐项向前修正，不退回或覆盖原保存点。只执行未勾选任务。既有提交由协调者记录，无需实施者复写计划。每个小节使用测试通过的最小变更独立本地提交。

- 2026-12-13，第 2 次修订。补选材版本界线、主对话指定子任务、无指定父稿的隔离、迟到组状态和整页重载。KEEP 上轮原文、引文、父链、丢回执手动重放和目录刷新。实施起点 29d2fa6d70317c736d020767ff89d084051ea6b6，保留全部既有提交，单独修复，按每个验证后的小节立即本地提交。只做未勾选项。用户在增量规划后最新指令“那就开始实施吧”已授权本阶段。

- 2026-12-13，第 3 次修订。按上列遗漏改进历史回执兼容、来源冻结、消费者核实及可见反馈。KEEP 原 TXT 的历史直读、独立导入、显式父稿修订、真实报告、单次操作与跨稿隔离。以 ec560990073f42c31cbd6a945e938a1ca24381ca 为当前起点向前修复上述六项。保留已验证提交及用户旧草稿，实施者不改计划，每个小节验证通过后单独本地提交。题外工作留在原故事。不得擅自操作真实签认、导出或服务。

- 2026-12-13，第 4 次修订。仅解决已核实的五项消费者差异。KEEP 本轮已通过的 374 项同提交检查、旧回执、正常校验、完整清单撤回和原操作恢复，保留已验证的用户提交。以 c82193fff8563f214edc9310b4043f4d1978c70a 为起点向前修复，执行未勾选项。避免超出合同的推断或无关重构。

## Review Triage Log

### 2026-12-13 — Review pass
- verdicts: 9 findings — high 4, medium 5, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 指定旧稿上传修订后来源丢失。mechanics.js 的 edit_source_id 经项目检查后落库，fixed_originals 未读取。补按版查证，保留显式来源和配组。
  - `[medium]` `[bad_plan]` 恢复表与项目 design_source 不一致时，目录拒绝而 _fixed_input 仍接受。统一核对并补反例。
  - `[high]` `[bad_plan]` _check_locations 没有核实创作者字段和校验发现，delegation_history 直接索引缺失字段会失败。在仍有检查点时核实引文，回读核对证据并检查必需发现。
  - `[high]` `[bad_plan]` _verified_pair 和 main_records 未纳入来源组验证，可能继续信任目录已拒绝的组。约束两个直接消费者，保留非 GDS 和原 UX 证明。
  - `[medium]` `[bad_plan]` revision_lineage 直接丢弃非 GDD 修订的根。按已核实父链只读展示历史所属 GDD。
  - `[medium]` `[bad_plan]` 草稿投影缺少原件的待核对状态，详情和目录均不会提示。传递核对状态，保持原凭据格式。
  - `[high]` `[bad_plan]` 详情刷新期间可进入修订，迟到读取的 edit(false) 卸载编辑器。阻止该竞态，保留输入并加回归。
  - `[medium]` `[bad_plan]` 刷新后已保存来源从候选消失，旧 pending 仍锁住控件。按原操作查验并释放已解决状态。
  - `[medium]` `[reject]` 现有用例确实未覆盖生成时先选简报。6.2 的 Epic 决定是为已有原件补登和复用，验证了后补关联和 GDS 真实文件输入。以选定简报正式生成两稿的入口和组合实测归 8.2 的 E08-REQ-09、10、15，不能用本次结果声称已验证。

### 2026-12-13 — Review pass
- verdicts: 5 findings — high 3, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 新版 TXT 损坏后只剩老版进入 eligible_edits，可能被当作当前。补登记版本界线、可读历史及反例。
  - `[high]` `[bad_plan]` 主对话引用子会话另有 _reference_context 读取路径，先前的 main_records 检查不足。补引用和重放边界。
  - `[high]` `[bad_plan]` 未选原稿时旧界面默认沿用上一版，predecessor 使独立导入继承检查项。旧版确有此行为，现有项目级来源展示却会说未核实，按增量 AC-20 收紧普通上传。原历史证据不动。
  - `[medium]` `[bad_plan]` 清单未约束 current_revision。新增写入须绑定发布时状态，防止迟到记录错误升级，并保留服务对历史的读取能力。
  - `[medium]` `[bad_plan]` 仅验证目录刷新，页面重载时挂起操作尚未保存。补最小身份恢复与整页刷新实测。

### 2026-12-13 — Review pass
- verdicts: 6 findings — high 3, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` source_lineage 也使用 predecessor，旧退回记录按原始根计算锚点。新增独立默认不能改变既有退回阻断，补历史锚点兼容对照。
  - `[high]` `[bad_plan]` intake 只写父稿 ID，显示阶段重算文件名和版本。增加提交时绑定及复查，防止历史来源漂移。
  - `[high]` `[bad_plan]` 研究的空 records 提前返回，聊天入口检查了引文但复用未检查。统一已存报告核实。
  - `[medium]` `[bad_plan]` 旧回执在执行历史跳过 claimed，被当成当前。统一未核实标签和下一步，不改历史原文。
  - `[medium]` `[bad_plan]` 有登记但连接条件失配的组在 _tasks 消失。增加未核对组计数与空目录显示。
  - `[medium]` `[bad_plan]` mergeDesignInputs 在完整更新时保留失效 ID，后台会拒绝，但界面仍允许提交。补结果先后和完整清单撤销的验证。

### 2026-12-13 — Review pass
- verdicts: 5 findings — high 3, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 退回和后继预览仍使用父 ID 可选性，未比对已保存父组。补跨候选误指的反例并按同一凭据核对。
  - `[high]` `[bad_plan]` 按原文直验只传固定来源 ID，该 ID 没有区分行内内容和配套变化。补预览到派工的原件组绑定。
  - `[medium]` `[bad_plan]` 迟恢复件与有效 TXT 同版或更晚时 currentGddSources 和 eligible_edits 的结果不同。统一选项与历史核验的边界。
  - `[high]` `[bad_plan]` _verified_base 跟到已验证研究原稿，但实际使用时没有检查修订正文的引文。逐版核对后再决定能否复用。
  - `[medium]` `[bad_plan]` 旧组完整性只从首条引用识别，有其他可辨成员时应计待核对。补首条残缺和非发布对照。

### 2026-12-13 — Review pass
- verdicts: 4 findings — high 0, medium 4, low 0, false 0, maybe-false 0
- findings:
  - `[medium]` `[patch]` 主助手把较晚恢复的历史原件列为当前叙事来源。提议和派工共用选材条件，保留历史直接核验。提交 f34e56b108fd3f06be28d4b8e935877b326114ea。
  - `[medium]` `[patch]` 混合旧退回定位时当前锚点遮住原来的锚点。先匹配原锚点，合并定位并消除同一段的重复行。提交 aea332bf9471bc822da8d2842495634881feceaf。
  - `[medium]` `[patch]` 同 ID 的名称或版本改变后，已选项仍可能用于异步上传。按完整版本与名称撤回选择，读取后再次核对。提交 419bb13c53d7503064e06c5a661d826c1495c332。
  - `[medium]` `[patch]` 切换会话或收到项目目录变化时已展开的详情过时。重新取详情，保留正在编辑的文字，忽略迟到的旧结果。提交 a5c8ec1f68b32e16f46b6e620e3615d815701c09。

## Design Notes

沿用一处来源核验和已有项目事务，避免每个端点自行推断。旧 TXT 用原始字节校验，显示文本解码不能替代原件摘要。优先按原有不可变记录只读投影。保存与后来核实的复用分开展示。采用完整方案因跨层且超过百行。OQ-6 按验收合同中的可证明来源执行。

## Verification

**Commands:**
- `python -B -X utf8 -m unittest discover -s workbench/tests -p "test_artifact*.py"`，相关 GDS 来源与核验用例通过。各小节先跑针对性检查。
- `npm --prefix workbench-ui test` 与 `npm --prefix workbench-ui run build`，通过并核对生成资源。隔离 Edge 走真实配对和 Studio，不接正式服务。合成数据与真实页面证据分开说明。

**提交约束** 用户授权在 [project root] 的 local-01 分支实施。每个可独立验收小节验证通过立即单独本地提交，再开始下一项。只暂存和提交明确路径，先 git diff --cached --check，缺省身份时仅用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。逐次回报完整提交号、检查和剩余项。协调者维护本计划，实施者不要编辑或提交计划。保留原有未跟踪的旧 initiative-local-01 下 story-task-recovery-plan.md，不暂存、不更改。不推送、合并或部署。只动当前切片。

## Auto Run Result

Status: built

交付候选 `a5c8ec1f68b32e16f46b6e620e3615d815701c09`，基线 `43cfaa58598c583646cfe53040ee896b1e0f4618`。在工作区和项目内按版本核对原件组、派生来源与后续主动复用。独立导入保持独立。旧稿可按原始字节直接核验。复用回执丢失后可恢复同一操作。未经核实的材料不能成为设计、审阅或任务的可信输入。

五轮 BMAD Quick 共 29 项，24 项修订实施方案并在保留验收保存点的前提下分项纠正，4 项局部修补，延期 0 项。唯一退回的是在新建 GDD 时先选同一份简报的组合场景，依赖 8.2 的正式创作入口。本票覆盖已保存版本核实复用和已有真实直接输入。最后一轮修补 high 0、medium 4、low 0。四个原问题均有针对性回归，未识别同一范围内仍缺验证的独立修补风险，followup_review_recommended 为 false。

### 验证与边界

- 七阶段审核第六阶段沿交付入口核对资格、派工、回读与旧稿兼容。第七阶段核对候选、选中用例、实际执行数和受控范围。结果支持本条工程结论。证据索引 `logs/local01/workflow-build/checks/6.2-review-a5c8ec1.json`。保留此前失败运行和单独的测试夹具修正，OpenCode 策略插件校验未放宽。
- 本候选 Python 原件 70 项、关联后端 182 项、Node 网页 103 项、Studio 32 项共 387 项通过，无跳过。工作台构建后交付资源无差异。`git diff --check` 通过。五条 E06-REQ-07 至 11 可按索引定位单项结果。
- 隔离 Edge 实际配对、Studio 与服务，证据 `logs/local01/verification/e06-2-lineage-b6fbf0d2e8d1466fb0987701f338b1ec.json`。两会话同名稿 A 的来源数从 1 到 2，B 仍为 1，跨树误入为 0。响应丢失后同操作两次请求仅一条关系，目录刷新和整页重开各一次请求。原件校验前后字节一致。用合成材料与受控回复、身份及撤回事件，实际模型调用为 0。客户端中断日志 WinError 10053 计 0 处，按服务回执和重开结果判定。
- 同 ID 改名时异步读取和线程切换时的详情更新由控制器测试覆盖。没有据此声称真实提供商、正式共享网关、创作者 H1 或导出已验收。跨树匹配与出包按 11.1 起的范围另验。

### Changed files

- `_bmad-output/initiative-local-01-workflow/tickets/epic-artifacts/tickets/story-lineage-plan.md` — 记录逐项提交、审查处置和证据边界。
- `docs/adr/ADR-0035-local01-invited-access.md` — 登记回环查询与复用的原有权限边界。
- `workbench-ui/src/live/ArtifactCatalog.tsx` — 项目目录、只读旧稿、修订及待核对提示。
- `workbench-ui/src/live/ArtifactLineage.tsx` — 核对来源、恢复回执、预选原文校验。
- `workbench-ui/src/live/Studio.tsx` — 摘要面板和原有工作流联动。
- `workbench-ui/src/live/artifacts.css` — 来源详情和可滚动预览。
- `workbench-ui/src/live/artifacts.ts` — 逐件核对、原始字节、类型和操作日志。
- `workbench-ui/src/live/workspace-request.js` — 连接 Studio 复用与原文校验。
- `workbench-ui/test/artifact-controls.mjs` — 测试实际 React 处理程序的会话环境。
- `workbench-ui/test/artifacts.test.mjs` — 目录、原文、修订和空状态测试。
- `workbench-ui/test/reuse.test.mjs` — 复用刷新恢复与错误处理。
- `workbench/artifact_catalog.py` — 生成件、原件、组完整度和状态的项目级投影。
- `workbench/artifact_lineage.py` — 保存、核实、追加及复验来源关系。
- `workbench/artifact_revisions.py` — 只读原件保护、草稿根和引用状态。
- `workbench/design_flow.py` — 主助手提议前复用当前可选设计稿条件。
- `workbench/design_portfolio.py` — UX 选项只使用通过核验的配组。
- `workbench/execution.py` — 同一事务发布与复用路由。
- `workbench/execution_choice.py` — 主助手历史只消费可信 GDS 组。
- `workbench/execution_history.py` — 审核视图、发布状态和完整来源列表。
- `workbench/execution_intent.py` — 原件组摘要与操作身份绑定。
- `workbench/execution_runtime.py` — 复用调度和原文变动提示。
- `workbench/gds_execution_state.py` — 候选身份、检查点和派工前的来源核验。
- `workbench/gds_publications.py` — 逐件核实发布、重建来源和核算缺组。
- `workbench/gds_research.py` — 核对研究正文与引用集合。
- `workbench/gds_sources.py` — 原始字节核对、受理版本边界及原件组摘要。
- `workbench/gds_validation.py` — 核对已存报告及引用位置。
- `workbench/handoff_actions.py` — 区分旧退回与当前可用来源。
- `workbench/handoff_passages.py` — 原退回锚点兼容及后继识别。
- `workbench/intake.py` — 明确父稿时在原事务固定关系。
- `workbench/mechanics_revisions.py` — 独立上传不沿用其他稿的证据。
- `workbench/project_chat_context.py` — 按需回读子会话前验证任务和原件。
- `workbench/projects.py` — 导入、打开和选材列表声明。
- `workbench/rule_checks.py` — 历史退回意见的适用性复验。
- `workbench/service.py` — 目录相关请求严格辨认重复键。
- `workbench/tests/artifact-edit-sources.test.cjs` — 独立导入与父稿选择。
- `workbench/tests/artifact-history-browser.test.cjs` — 审阅和对话中的状态标识。
- `workbench/tests/artifact-source-poll.test.cjs` — 完整清单撤销、迟到、原稿绑定。
- `workbench/tests/artifact_lineage_edge.cjs` — 真实 Edge 操作及请求计数。
- `workbench/tests/artifact_lineage_edge.py` — 隔离工作台、配对、受控适配与数据库断言。
- `workbench/tests/test_artifact_catalog.py` — 目录、组状态及缺凭据反例。
- `workbench/tests/test_artifact_chat_context.py` — 子会话材料、引用状态及撤回。
- `workbench/tests/test_artifact_consumers.py` — 主助手可信性及未损记录回退。
- `workbench/tests/test_artifact_evidence.py` — 引文、答复与校验发现复核。
- `workbench/tests/test_artifact_intake_lineage.py` — 父组、普通导入、改名和历史形态。
- `workbench/tests/test_artifact_legacy.py` — 旧组兼容、证据标识及历史状态。
- `workbench/tests/test_artifact_lineage.py` — 编码、旧稿、派生组和中断恢复。
- `workbench/tests/test_artifact_reuse.py` — 复用、关系重放、并发及报告草稿。
- `workbench/tests/test_artifact_revisions.py` — 继承所属设计及旧稿状态。
- `workbench/tests/test_artifact_validation.py` — 同 ID 下原稿变动和派工前重查。
- `workbench/tests/test_design_portfolio.py` — 不完整 UX 组不得入选。
- `workbench/tests/test_gds_registry.py` — 分离插件及技能测试响应，缺策略拒绝。
- `workbench/tests/test_gds_sources.py` — 旧件可读但不再为当前父稿。
- `workbench/tests/test_handoff_passage.py` — 历史退回与直接父稿不一致的对照。
- `workbench/tests/test_mechanics.py` — 显式指定已有用例的修订父稿。
- `workbench/tests/test_mechanics_authority.py` — 独立导入不继承机制依据。
- `workbench/tests/test_mechanics_focused_review.py` — 明确局部复核用例中的父稿。
- `workbench/tests/test_mechanics_revision_review.py` — 指定逐版修订的上游版本。
- `workbench/tests/test_rule_check_lineage.py` — 独立导入重新核验、指定修订选择性复用。
- `workbench/web/execution-history.js` — 执行历史统一展示可信状态。
- `workbench/web/execution.js` — 完整清单轮询及任务提交前复查。
- `workbench/web/gds.js` — 快照次序、原文核验与统一结果行。
- `workbench/web/index.html` — 默认独立导入及明确修订入口。
- `workbench/web/mechanics.js` — 机制选材沿用服务端资格。
- `workbench/web/pillars.js` — 支柱选项撤回后清空已选项。
- `workbench/web/project-chat-guide.js` — 共享只读核对与历史提示。
- `workbench/web/project-list.js` — 从工作台入口复用项目材料和位置渲染。
- `workbench/web/workspace-request.js` — 交付 Studio 绑定资源。
- `workbench/web/workspace.css` — 重建的工作台样式。
- `workbench/web/workspace.js` — 项目刷新次序、原件导入与桥接注册。
