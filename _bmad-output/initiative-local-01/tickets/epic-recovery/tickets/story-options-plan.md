---
title: "E04.1 保存项目级选择"
type: feature
ticket: 1
created: 2026-12-10
status: built
baseline_revision: 7aacb1e8d0a4577b9d7d70fe096e18d8283dc222
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 1
followup_review_recommended: false
context: ["AGENTS.md", "CLAUDE.md", "docs/agents/12-execution-rules.md", "docs/adr/ADR-0011-windows-only-platform-and-ci.md", "docs/adr/ADR-0031-security-profile-host-safe-default.md", "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E04-REQ-01, E04-REQ-02, E04-REQ-03, E04-REQ-04, INV-1, INV-3, INV-4, INV-5, INV-8, OKR-1, OKR-2.

**Problem:** 项目公共表单显示研究和叙事的初始选项，创作者仍缺少跨入口持久选择、带依据的单一叙事建议与迟到结果保护。

**Approach:** 在项目数据库保存选择、可追溯的决定与实际任务状态。Edge 和 CLI 使用同一事务与当前投影。复用现有原生研究和叙事流程及精确来源核对。

## Boundaries & Constraints

**Always:** INV-1 绑定工作区、项目、来源与适用编辑修订。INV-3 同一操作在绑定的执行器处一次启动。INV-4 仅把通过核对且当前适用的结构化结论交给主助手，原始内容留在已有明细。INV-5 当前建议与任务进度须核对证据和项目选择。INV-8 同操作同输入返回对应回执，异输入冲突。各可独立验证小节先通过实机对应入口再单独本地提交。

**Never:** E04.2 访谈、E04.3 通用任务恢复、E05 人审与交付各自处理。沿用七项 GDS、任务隔离、现有权限、正式人工关口和原生公开选题守卫。不得启用额外技能、外部能力或改认证配置、OpenCode 计费和账户。当前只用现有授权的本机夹具和已有原生回执，使用额外模型须得到对应授权或工具同意。工作目录固定为 `C:\kaifa\local01`，分支 `local-01`。只做本地提交。

## I/O & Edge-Case Matrix

| ID | 场景 | 输入或已有状态 | 入口可观察行为 | 异常处理 |
| --- | --- | --- | --- | --- |
| E04-REQ-01、OKR-1 | 研究跳过 | A 跳过公开选题，改稿、重开、切换 CLI | A 保持静默且入口可手动重启，B 独立。重启后原主题可查，能进入原生选题与报告路径 | 失败可重试，保留已验证过的旧报告和来源 |
| E04-REQ-02、INV-5 | 叙事契合 | 盟友背叛改变玩家兑现承诺，或仅换城镇背景 | 有实质影响时展示一次理由和可定位的当前引文。未答复仍留在同一位置。纯换皮保持静默 | 弱证据、嵌入示例和错误适用范围不能作为建议 |
| E04-REQ-03、INV-1 | 拒绝与重开 | A 拒绝后刷新、切 B、改 A，随后手动重开 | 拒绝跨入口持久且静默，显式重开允许相应叙事流程。原决定和文稿仍可查 | 跨项目或未看到的建议不得被处置 |
| E04-REQ-04、OKR-2、INV-3、INV-4、INV-8 | 迟到任务 | 待运行／进行中或待答，期间跳过、拒绝、重开或更新稿件 | 旧窗口不会重新出现建议或待答，旧成果可从原项目历史读。刷新及 CLI 只获得最新可行动状态，同操作只返回原收据 | 跳过后重开仍识别旧任务。旧响应不能覆盖新选择，主助手没有过时内容 |

</intent-contract>

## Code Map

- `workbench/projects.py` 的 `ProjectIndex.project_transaction`、`set_executor`、`_load_or_initialize` 提供持久事务和旧项目默认值。按选项作用域记录单调变更身份，加用已有项目、工作区、源 ID。
- `workbench/execution.py` 的 `register`、`delegate`、`complete`、`save_checkpoint`、`load_design_flow` 和 `read`。在各自事务内核对最新选择、请求代次和来源。以同一快照驱动轮询和现有公开读写。
- `workbench/gds_workflow.py`、`gds_execution_state.py` 和 `gds_research.py` 已保存选题、候选、引文、失败及逐步回执。复用已有公开题目和允许的搜索权限。 `gds_sources.py`、`design_projection.py` 以及机制和支柱现有投影可核对当前稿件的原句、偏移和哈希。建议需有叙事缘由和受影响的真实核心决策、结果、反馈或支柱引文。利用已有选定 GDD 的审阅或已验证记录，禁止由后台自动产生新的模型调用。
- `workbench/service.py`、`execution_cli.py`、`local01_cli.py`、`web/workspace.js`、`web/execution.js`、`web/execution-history.js` 和 `web/index.html` 提供真实共享入口、配对和页面刷新。历史展开可以显示原归属，旧待答操作可见但不可执行。

## Tasks & Acceptance

**Execution:**

- [x] A。接通 `workbench/projects.py`、共享服务、CLI 和小型项目选项面板。实现研究选题、显式跳过／重启，共用既有适配器，保持历史报告及失败重试。实机用 Edge 选跳过、CLI 读状态、改稿及重启，再由另一入口重开并可进入真实工作流。使用两个隔离项目证明互不影响。单独提交。
- [x] B。以 `workbench/design_projection.py` 及现有 GDD、机制或支柱审阅为叙事出处。给服务、CLI 和 `workbench/web` 接入唯一待答建议、理由和来源、拒绝及手动开启，复用原生叙事流程和已有稿件历史。实机验证正反例、重复、拒绝状态保持和重新开启。单独提交。
- [x] C。用 `workbench/execution.py`、`execution_runtime.py` 和 `web/execution-history.js` 守住迟到工作节点、候选、主助手和客户端。用受控返回夹具覆盖慢任务、同修订选择变动、跳过后重开、历史回执、混杂其他项目。再通过真实 Edge 与 CLI 确认当前显示和可行动状态。单独提交。

**Acceptance Criteria:**

- E04-REQ-01、OKR-1。创作者从新项目表单或 CLI 跳过研究后，两端都应保持项目选项并提供手动重启。
- E04-REQ-02。当前可核对的叙事改变实际核心体验时，应有一项带理由的当前建议和可打开的原文。
- E04-REQ-03。创作者拒绝后，相同项目应静默到显式重开。可从两个入口看到历史决定与已经存在的文稿。
- E04-REQ-04、OKR-2。迟到建议、进度、回包或旧稿失去当前资格时，两端应显示最新选择。已有输出可在原项目历史查询。
- INV-1、INV-3、INV-4、INV-5、INV-8。并发或重放时两端应维持唯一决定回执、有效范围、明确当前性和持久的已核实历史。

## Implementation Notes

工作在 `C:\kaifa\local01`。每完成一个独立步骤，先通过该步骤的实际工作台路径和定向测试，再立即当地单独提交，随后才动下一步骤。证据统一写入 `logs/local01/verification`。记录每个提交和真实结果。不要暂存本计划或非本 Story 的文件。已授权本机会话可以直接执行独立小节。测试服务完成即关闭。

条件规则以原文所描述的已确定玩法为准。带有明确适用条件的规则仍可形成建议；完整关联句若只在讨论是否加入、提出未解决的备选成因或询问关系，则不形成建议。跨句因果必须指实为发生的事件。

## Plan Change Log

### 2026-12-10 — 对照原稿 v8 修复候选

已经验证的 A/B/C 与单建议修补保留。依据用户要求在相同分支做正向修补，保留每个历史验证提交。依序处理四个独立修正。一是在新建入口显式开始或跳过，明确开始应落盘，建成后进入选题且只在创作者提交时执行。活动网页应使用已观察到的共同修订。二是按准确原文校验因果，支持原稿例句和可核对的同段多句，排除时间先后、独立成因和纯换皮。复用同一选稿身份及稳定待答规则，原文可定位至长行的真实引文。三是以登记及回包时的项目修订与选项代次判断首次发布资格。保存合法历史，旧问题可只读，回包不得导致新快照倒退。四是提供全部选择记录的可达历史及旧公开选题，CLI 按准确操作身份重放，超过 30 条仍可核对，冲突判定不放宽。

分别完成实现、相应实机入口和定向测试后立即单独本地提交，随后才做下一修补。无需配置或请求模型，仍记录原生正向缺口。

## Review Triage Log

### 2026-12-10 — 第一轮候选 `0d9886f`

- verdicts: 7 findings — high 4, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 时间顺序误当因果，原稿正式正例同时被漏掉。已独立用原校验器重现两个英语假阳性和原稿中文假阴性。用精确出处支持真正关系，覆盖同段多句及独立其他成因。
  - `[high]` `[bad_plan]` 已接受稿遮住创作者另行选择并审阅的当前生成稿。使用实际允许的当前源及已验证报告，同时维持已形成且仍适用的唯一待答建议。
  - `[high]` `[bad_plan]` 同 TXT 的聊天提交推进项目修订，旧审阅的迟到契合仍可首次呈现。核对提交时的项目修订和代次，区分已发布且证据仍适用与事后首次迟到。
  - `[medium]` `[bad_plan]` 有效精确引文超出行首 1000 字，浏览器及 CLI 原文无法复核。绑定行内有效偏移，为该处返回可见上下文。
  - `[high]` `[bad_plan]` 30 条后重放只凭操作 ID 的 CLI 命令无法恢复真实原代次。对该操作直接读取其原回执而不依赖最近历史页。保留输入冲突和各项目绑定。
  - `[medium]` `[patch]` 界面删除旧待答表单时也移除旧问题正文。改为在历史详情保留原问题的只读内容。
  - `[medium]` `[defer]` 已验证新增选择门、原生适配失败可重试、回放和两端显示。真实公开研究正向报告及带新增叙事字段的原生模型回执缺当前现场证据，受限于本轮可用和既有授权配置。E02 历史原生记录仅支撑上游能力。

外部 A 第 6 阶段以原稿 v8 实文确认叙事 P1，另有四个 P2。新建研究表单只提供跳过，未提供明确开始。原文接口有相同截断。旧决定超过 30 条缺少读回路径，旧任务也不公开保存的旧研究题。CLI 改稿后，仍开着的 Edge 轮询已显示新版，随后无选源的研究提交仍发旧版。第 7 阶段确认 218 项、实际 Edge 与 CLI 的当前部分路径和零新模型请求；实机研究入口产生可重试失败。审查结论为先修正上述问题再复核。根会话另追踪同一项目异步打开回包对新选项状态的回退风险，使用单调快照合并和迟到回包复测。

### 2026-12-10 — 第一轮修补复核 `3da9a6f`

- verdicts: 2 findings — high 1, medium 1, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[patch]` 同段引用只匹配事件角色名、因果主张为疑问或可选设想、逆序分句给出另一个可能成因，都可能形成缺乏确证的建议。根会话独立复现四例。外部 A 确认疑问和逆序不确定成因同一根因。应检查完整关联句，且跨句续指指向实际事件。
  - `[medium]` `[patch]` 两段原文在同一长行但偏移不同，网页按行号去重仍会遮掉另一出处。按完整引文身份去重并核对实机当前建议和历史。

外部 A 确认上一轮的主要问题均已修正。224 项 Windows 全量两次通过，独立脚本和 Git 差异检查通过。D 证据索引误把单份链接日志写成 8 项，链接实际为 3 项，已纠正索引。实机 D 的 69 条历史、准确重放和旧公开选题不受影响。研究原生正向报告、新叙事字段的原生回包保持未验证。

### 2026-12-10 — 局部修补与外部 A 定向闭合

两项 Quick 局部修补分别由 `34a2ba3`、`9a945fc` 核对完整因果句和独立精确跨度。外部 A 的定向复核又发现同类动作的不同角色可能被合并、明确「未确认」的前缀遗漏。根会话用旧候选直接重现两例。`3e273c3` 增加限定词和未确认标记，13 项定向测试通过，外部 A 独立读回复核关闭两例。最终实际入口 10 个双端回放和双精确跨度、Windows 226 项回归均通过。研究可重试失败与新增叙事字段原生正向仍分别待补证。

## Design Notes

Library v8 冻结稿 SHA-256 `e8f550cb487cbceb5186c1031d76752f662f6614fcab5464db4a5e85eac637e4` 的第 79–83、242、356、376–377 行核对本 Story。选项选择独立于 GDD 修订和产物状态。一次跳过再重开是两次选择，旧任务即便遇到相同选项也保持原代次。现有 E02 已验的六步研究和十一步叙事属于原生流程证据。新场景用真实浏览器和 CLI 及必要的标记夹具核对新实现的选择门和回执。对发布过的证据引用其原记录，不把重放或本地夹具写成新模型验收。

## Verification

- Windows `python -B -m unittest discover -s workbench/tests -v`。各小节先执行其独立的定向测试并在日志留结果。
- 对变更的 JS 执行 `node --check`，对候选执行 `git diff --check`。
- 真实 Windows Edge 及 CLI 两个隔离项目的共同视图和操作。重启服务还原已保存选择，旧回包下保护实际显示与受控补充测试的任务历史。记录浏览器、场景、结果、日志及测试进程已停止。

## Auto Run Result

Status: built

E04.1 最后代码 `3e273c37d124b31b2cccb270aecba09f65738aab`。三个独立小节和各轮修补均核对后单独本地提交。工作台从项目事务提供研究和叙事选择、明确开始与重开、已验证的当前叙事建议、可分页的决定历史及旧任务原产物。选择变动代次和来源资格同时守住后台与客户端读写。

- 第一次实施 A `7c23c69`、B `e0d8a69`、同稿待答 `575b60a`、C `0d9886f`。 `project_options.py` 和 `execution_choice.py` 保存并投影选择，原执行入口继续负责工作流。 `narrative_options.py` 用实际已验证的支柱审阅候选和同一选源原句。网页和 CLI 使用同一服务。
- 首轮四个修补为 `961b51b`、`56c3a4f`、`6aec169`、`3da9a6f`。实际 Edge 158 和 CLI 覆盖显式启动、跨项目隔离、未处理建议单一持久、迟到结果和旧待答历史，以及 69 项历史中的旧操作回执。 [四组修补证据](../../../../../logs/local01/verification/story-options-review-repairs-evidence.md)
- 因果与双出处的局部复核修补为 `34a2ba3`、`9a945fc`、`3e273c3`。最终实际 Edge 与 CLI 回放 10 例，原稿肯定句、相同角色、已定条件规则可供参考。疑问、假设、明确未确认、其他角色或另有成因的案例保持静默。当前建议和拒绝历史均可以打开同一行相隔 253 个代码点的两个出处。测试服务停止。 [因果回放](../../../../../logs/local01/verification/story-options-review-continuation-T1jalp/result.json) · [出处回放](../../../../../logs/local01/verification/story-options-review-final-anchors-JYN2jR/result.json)
- Windows 独立完整回归 226 项通过，JavaScript 语法和 Git 差异核对通过。外部 A 第 6 阶段定向复核关闭最后同范围问题。第 7 阶段支持已观测工作台入口和回放范围。实际研究适配器仍返回可重试的搜索不可用。新增叙事字段、产生新报告所需的原生正向证据仍缺，回放使用隔离项目、模型请求为零。 [Windows 回归](../../../../../logs/local01/verification/story-options-root-3e273c3-tests.txt)
