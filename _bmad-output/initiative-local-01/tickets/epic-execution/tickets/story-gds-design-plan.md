---
title: '使用七项 GDS 设计工作流'
type: feature
ticket: '2'
created: '2026-12-09'
status: built
baseline_revision: '905495c00aa122f15173be0cc3dc53e9408c9e1f'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 4
followup_review_recommended: false
context: ['AGENTS.md', '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md', '_bmad-output/initiative-local-01/acceptance-contract.md', '_bmad-output/initiative-local-01/tickets/epic-execution/tickets/story-gds-design.md']
warnings: [oversized]
deferred:
  - summary: >-
      OpenCode 的正向生成和同线程续接受当前提供方限额阻断
    evidence: |-
      真实原生请求进入正确的会话和目录后返回 provider.free-limit HTTP 429。当前用户决定保留账户、凭证和计费设置。
    severity: medium
  - summary: >-
      OpenCode 领域研究仍缺边界内可用的获准搜索入口
    evidence: |-
      Edge 实测记录初始化检查点、重试和明确失败。原生工作流需要真实联网来源，当前 OpenCode 任务缺少满足隔离要求的入口。Codex 已于修补 61f2678 核验真实缓存研究。
    severity: high
---

<intent-contract>

## Intent

**Traces:** E02-REQ-06 E02-REQ-07 E02-REQ-08 E02-REQ-09 E02-REQ-10 E02-REQ-11 INV-1 INV-3 INV-4 INV-6 INV-7 INV-10 OKR-1 OKR-2

**Problem:** A creator can reach an executor but cannot safely run the selected GDS workflow, validate a complete GDD, or recover its bound materials.

**Approach:** Expose the pinned seven-entry catalog and shared dispatch guard, save native workflow state and candidates with their original revision, and connect a separate delegate-only main assistant using validated results.

## Boundaries & Constraints

**Always:** INV-1 verifies project, revision and task ownership. INV-3 commits intent before launch, preserves exact resume and pauses uncertain delivery. INV-4 validates output, references and historical records. INV-6 preserves host and platform settings. INV-7 denies ambient and nested GDS outside the seven. INV-10 confines the main assistant to delegation. Verify each numbered slice on Windows and immediately make its separate local commit before starting the next.

**Never:** Edit authoritative originals or published materials, sign H1, create E03 checks or E04 interview flows, modify global skills, credentials, accounts or billing, expand permissions, install unrelated skills, push, merge, deploy, or treat simulations as integration evidence. Record the established OpenCode HTTP 429 and use authorized available executors for independent checks.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|---------------|----------------------------|----------------|
| E02-REQ-06 / INV-6 / INV-7 | Catalog | Clean and full host skills | Edge and CLI both present precisely seven verified entries with their route | Missing or modified package reported unavailable, no ambient fallback |
| E02-REQ-07 / INV-7 | Excluded workflows | Direct CLI/Edge or structured nested proposal | Same exact whitelist before child registration or dispatch | Reject unknown IDs and paths |
| E02-REQ-08 / OKR-1 / INV-3 | Routing | Each allowed ID and missing network for research | Three direct and four adapted routes load pinned stages; UX pair, bounded research retry and exact step resume | Preserve retry state, no fake source or executor fallback |
| E02-REQ-09 / INV-1 | GDD modes | Complete, draft or interactive input | Read-only validation report; draft candidate; precise question/answer checkpoint | Original bytes and sidecars stay intact; mismatched checkpoint rejected |
| E02-REQ-10 / OKR-2 / INV-1 / INV-4 | Delayed candidate | Edit revision, switch workspace, complete original run | Inspect candidate only under original project, task and revision | No foreign display, overwrite, reassignment or duplicate registration |
| E02-REQ-11 / INV-1 | External PRD | Select a historical GDD revision | Input and resulting historical candidate bind to selected snapshot | Reject source absent from that revision or project |
| E02-REQ-05 / INV-4 / INV-10 | Main turn | User intent, verified child summary and raw tool sentinel | Separate native main turn consumes validated context and can propose only bounded child dispatch | Invalid proposal rejected, no raw leaks or state mutation by model |

</intent-contract>

## Code Map

- `workbench/gds_registry.py` owns trusted version/tag, IDs, routes, counts and digest constants from `logs/local01/verification/gds-v0.7.2-task-catalog.json`. Manifest is SHA256 of sorted UTF-8 `relative/posix/path<TAB>sha256(bytes)<LF>`. Reuse reparse/link checks in `paths.py`. Read pinned workflow resources under `logs/local01/tooling/gds-0.7.2`.
- `workbench/service.py` authenticated route and browser read policy, `execution_cli.py` real CLI, `web/execution.js` browser task controls.
- `workbench/execution.py`, `execution_runtime.py`, `opencode_native.py`, `codex_native.py` retain project transactions, operation fingerprint, exact NativeTask and strict preflights. Match native allowed catalog and selected-step scope, preserving direct and shared adapter semantics. Official GDS references are in the pinned tree.
- `workbench/intake.py` source blobs and `projects.py` live previews require immutable selected snapshots. `design_projection.py` and `ExecutionStore.parent_history` provide validated records for a dedicated delegate-only model role.

## Tasks & Acceptance

**Execution:**
- [x] `workbench/gds_registry.py`, `service.py`, `execution_cli.py`, `web/execution.js` — expose catalog and wire central structured direct and nested guard. Verify CLI and real Edge and immediately commit the standalone slice.
- [x] `workbench/execution.py`, `execution_runtime.py` and native/entry adapters — run selected pinned workflows; scope files and checkpoints; verify candidates, GDD modes and PRD through actual surfaces. Split checkpoint/mode, candidate and native-verification code into independently testable commits when possible. Commit each before starting the next.
- [x] `workbench/design_projection.py`, `execution_runtime.py` and entry adapters — implement the separate `local01-design-flow` turn and validate its structured proposals centrally. Test real native main and child roles before committing.
- [x] `workbench/tests` — add regression coverage for applicable matrix rows, use temporary synthetic copies and no user data. Record actual native evidence and outstanding acceptance accurately under `logs/local01/verification`.

**Acceptance Criteria:**
- E02-REQ-08: WHEN UX generation succeeds, the workbench shall show both DESIGN.md and EXPERIENCE.md tied to the same task.
- E02-REQ-09: WHEN validation completes, imported GDD and existing sidecar bytes shall match their pre-run hashes.
- E02-REQ-10: WHEN the reader returns to an old task, the workbench shall show its audit history and originally assigned artifacts.
- E02-REQ-05: IF the main proposal contains an excluded workflow or another project's state, THEN service shall reject it before child dispatch.

## Implementation Notes

- 第一次实施从 `905495c` 开始，使用八次本地验证提交。目录与快照 `e3bc578`、`bd1ac79`；执行和候选 `ad1c839`、`f00e690`、`59097c9`；真实主助手 `fe1cac6`；目录回归 `443bdfb`；真实 Express 续接 `ee043a5`。分别适用 AD-1、AD-3、AD-4 及 ADR-0011、ADR-0031。详见 [第一轮实测](../../../../../logs/local01/verification/e02-gds-design-implementation-evidence.md)。
- 复核后的独立修补分别提交。可信原文出处 `aefcdac`，生成 GDD 来源与同页导入 `45593eb`，原生直调与共享适配 `9f39d8e`，公开研究 `61f2678`，两条 GDD 问答模式 `f4005fd`，浏览器输入与历史 `4db4e70`。每项有本地提交前的针对性证据，修补提交正文附对应 Story 和架构引用。详见 [逐项修补证据](../../../../../logs/local01/verification/e02-story-2-2-corrections.md)。
- 领域研究原暂停项在 Codex 下已修复。当前实际工作台从原生缓存搜索观察到 69 个网址，验证报告采用其中 8 个，项目原文没有进入搜索输入。OpenCode 项目维持所选执行器并保留失败状态。
- GDD Express 修复后用真实 Codex 同线程从 discovery 到 finalize，保留原 GDD 和两份附属文稿。后续真实 Facilitative 同线程依次走过支柱、核心循环、机制和类型设计。两种模式的三个候选均可按原任务和修订核对。
- Edge 历史夹具用可复现的 212 条合成事务数据测试真实界面和服务分页。测试检查不到第 50 条以前任务、浏览器输入或迟到回包时会失败。未把夹具事件计作原生模型结果。
- 第二轮修复 `8cd0edb` 将公开检索保留给显式领域研究入口。真实非研究主助手复验仍能读取选定原稿的已核对位置并派发独立子任务。详见 [真实主助手复验](../../../../../logs/local01/verification/story-gds-private-main-3yc4dzkh/result.json)。
- `74b70b5` 与 `1b02bb4` 分别修复失败后精确待答和引导式早期回答出处。真实 Facilitative 已在原生线程从发现走到完成，最终记录涵盖四步原答复。详见 [引导式出处](../../../../../logs/local01/verification/story-gdd-guided-_0nnca0_/result.json)。
- `3ad00f9` 从固定清单的结构字段渲染校验报告。真实 Codex 核对 18 项并保留原件字节。另以真实 CLI 从当前 v2 选择 v1，生成以设计文件为唯一记录出处的 PRD。详见 [完整报告](../../../../../logs/local01/verification/story-gds-evidence-z8gfg6os/result.json) 与 [选稿 PRD](../../../../../logs/local01/verification/story-gds-native-ukYL8J/source-only-result.json)。
- `cd5cdef` 定位与任务绑定的旧原生 UUID 并区分本轮和早期激活。合成回归覆盖 90 天前档案及越界路径拒绝。真实同线程续接确认了本轮锁定技能。详见 [原生回合证据](../../../../../logs/local01/verification/story-gds-native-mXMnXz/turn-boundary-result.json)。
- `1f0731b` 保存原生当前步骤并经实际创作者入口展示阶段草稿。真实 Codex 两条任务在各自同一原生线程完成脑暴 4/4 和叙事 11/11，原生步骤文件、候选名称、哈希与完成记录相符。详见 [脑暴](../../../../../logs/local01/verification/story-gds-staged-od5uq2tn/gds-brainstorm-game-continuation.json)、[叙事](../../../../../logs/local01/verification/story-gds-staged-od5uq2tn/gds-create-narrative-continuation.json) 与 [Edge 草稿批准](../../../../../logs/local01/verification/story-gds-stage-preview-7VvuRs/result.json)。
- `26cbc05`、`df36583` 补齐终步全文审阅、首到终步的问答和正文身份核对。实际 Edge 用经过生产解析和持久化的虚构验证检查点确认 `all` 预览、原任务和原检查点退出请求。真实 4/11 步完成回执独立保留。详见 [终步全览](../../../../../logs/local01/verification/story-gds-final-review-vu4RJi/result.json)。
- `fbb9ea7` 保留原生 blocked 后的原回复和同一检查点，真实 Edge 展示新的阻塞原因并复用原值。详见 [阻塞恢复](../../../../../logs/local01/verification/story-gds-blocked-reply-uQ92cD/result.json)。
- `41ad7fa` 修复同项目旧事件回包覆盖已选 GDD 来源。实际 Edge 在父提交复现，修复候选用相同顺序通过。服务真实接收 TXT。页面保留精确来源 ID 与 v1，夹具在发出后续任务请求时记录这些值，并拦截了该次任务执行。详见 [同页来源竞态](../../../../../logs/local01/verification/story-gds-stale-source-V1EJYc/result.json)。
- `7b4c70d` 实现公开研究六步持久化。真实 CLI 以同一 Codex 线程完成，范围和最终保存没有搜索，58 条报告网址逐字出现在本任务的原生搜寻结果中，确切已阅正文不变。OpenCode 分支两次明确不可用，保留执行器。详见 [六步研究回执](../../../../../logs/local01/verification/story-gds-staged-public-research-2tpjn49c/result.json)。
- `171e384` 验证两种同项目旧回包次序。真实 Edge 在当前 v3 保留所选历史 v2，夹具核对出站请求的来源 ID 和修订。详见 [旧刷新](../../../../../logs/local01/verification/story-gds-stale-open-GHOyxK/result.json) 与 [旧轮询](../../../../../logs/local01/verification/story-gds-stale-source-nEAUys/result.json)。
- `b0e78fa` 让终步显示十项固定叙事审阅、安全全文查看和退出。真实 Edge 使用生产解析和持久化的合成终步，覆盖预览和两次请求的绑定。完整 11 步原生完成证据独立保留。详见 [叙事审阅](../../../../../logs/local01/verification/story-gds-narrative-final-RqyNY3/result.json)。
- `225bdfa` 约束研究中间结构并以已批准阶段确定终稿进度。隔离 Codex 实际运行新版技术趋势阶段，观察到 234 个原生 HTTPS 结果且结构被接收。前四步由夹具提供。原生旧混合稿的重放被拒，真实终稿的有、无及错误进度的只读重放收敛到同一规范产物。详见 [技术趋势复验](../../../../../logs/local01/verification/story-gds-technical-shape-tg0nzqzo/result.json)。

## Plan Change Log

### 2026-12-09 — 修订来源、原生路由与恢复

BMAD Quick 与外部 A 核对候选 `ee043a5`。原稿 Library v8 第 6.2 节与第 6.3 节共 105729 字节，SHA-256 `e8f550cb487cbceb5186c1031d76752f662f6614fcab5464db4a5e85eac637e4`。保留已有分别验证的提交及审计，新修复按以下依赖顺序分别验证与本地提交。后续提交正文关联 Story 2.2 及适用 ADR／AD。

1. `workbench/design_projection.py`、`gds_workflow.py` 和 `execution.py`。GDS 回报取得项目及修订内真实文件的可验证位置。区分意图、菜单回答和设计证据。让原生 `epics.md` 独有的设计项可查，主助手排除旧版缺证据的 GDS 记录，保留原审计供创作者核对。真实 GDD 校验或 Express 与主助理请求确认。普通设计任务的格式和记录保留，相关来源经服务校验后方可进入主助手。
2. `workbench/gds_sources.py`、`gds_execution_state.py`、`projects.py` 和网页来源控件。将生成的 GDD 候选与同任务同操作的附属文稿作为可选原始修订，按项目绑定。升级前已错过旧快照的实时原件只按实际捕获修订标示。文本导入成功或候选完成后，当前页可选择新来源。真实浏览器和 CLI 从已生成的 GDD 候选选修订生成 PRD，原件保持。
3. `workbench/gds_workflow.py`、`execution_runtime.py`、`execution_cli.py` 和原生执行适配器。落地 `local01-gds-adapter` 共享入口和项目范围内的四条映射，将其与三个任务目录内直调路由区分。原稿 365–381、385–390 行为依据，固定原生资料保持逐字节一致。服务记录可核对的实际入口。使用现有可限定的原生能力验证正向执行；当前宿主无法确认为单项原生调用时，保留具体限制和回执，不能以提示标签、自报或模拟代替。无获准联网搜索时保留研究重试点，OpenCode 429 按真实失败报告。
4. `workbench/gds_workflow.py`、持久检查点及 `gds.js`。保存创作者选择的 Express／Facilitative，与任务、修订和原生会话绑定。按原生引导式关键节推进，Express 的真实端到端证据保持有效。现有保存记录不能自动被升级成已完成步骤；复验同线程以及错序拒绝。
5. `workbench/web/execution.js` 或职责清晰的浏览器模块。保留同一检查点表单值和已打开记录。提供浏览器读取最近 50 条以前的任务以及按游标加载完整审计的入口，避免跨项目迟到回包。真实 Edge 验证一次并发事件、旧卡片访问和超 200 条审计。避免突破脚本大小约定。

原生能力复验。Windows Codex 0.173.0 的本地 app-server 可验证发现目录只含一项任务内锁定技能。真实只读回合用 `$gds-prd`，其原生记录包含完整的固定 `SKILL.md`。当已有宿主模式允许时，Codex 的内置缓存搜索也在公开的虚构测试主题返回真实 Web 结果及网址，且未调用其他工具。领域研究可在成功区分直调与适配后独立复验，只使用创作者显式提交的公开选题，只接受原生给出的来源网址。当前宿主仍不可用或关闭时保留可重试失败。OpenCode 原生 `@gds-prd` 的未启动模型测试只确认安全排队，不计入激活或生成。

### 2026-12-09 — 公开研究授权和原生续接边界

第二轮审查锁定 `4db4e70`。保持已验证的修补和原稿契约。将普通主助手目录与公开研究的显式入口隔开。将引导式早期答案保留为可核对的持久来源，在失败时恢复待提交答案和已定模式。选稿校验及对外 PRD 从所选原件确定设计出处，校验报告要有固定版的实质字段。按真实 UUID 定位历史原生记录、区分原始激活和本轮激活。将脑暴和叙事的实际原生文件按单步登记，继续时使用精确步骤。每个独立修正通过对应测试后单独本地提交。保留 62 项 Windows、真实 Edge 主子回合和当时的 OpenCode 429 凭据。

### 2026-12-10 — 末步答复、研究进度与网页来源

第三轮复审锁定 `26cbc05`。已关闭普通主助手的公开研究边界和引导式早期出处。真实脑暴、叙事均完成全部步骤，页面终步预览在真实 Edge 用合成检查点独立验证。保留以上独立提交和回执。为末步增加原生问答先决条件，在全文预览后核对最终正文。补齐原生 blocked 重试的待答恢复，及同项目迟到来源列表的处理。显式领域研究按正式六步推进，范围确认后才检索，逐步保存已验证来源并记录最终阶段。保持现有原生权限，不替换 OpenCode 或把不可用结果计作通过。

### 2026-12-10 — 最后三个有界复核发现

候选 `7b4c70d` 的真实研究完成六个固定步骤、同一线程、58 条精确原生引文。核查原始阶段输出发现 step-05 的已接受正文带有早期综合内容。现有终稿实际有正确 `stepsCompleted`，补校验防止遗漏或错误进度。另补齐同项目旧 `/open` 反向覆盖来源、原生叙事十项审阅菜单和全文选择。只针对上述三处修复，分别运行回归和实际入口，保留早期真实证据的覆盖范围。

## Review Triage Log

### 2026-12-09 — Review pass 1 at `ee043a5`

- verdicts: 8 findings — high 4, medium 3, low 1, false 0, maybe-false 0
- findings:
  - `high` `defer` 正向领域研究未接通。原生亲测只覆盖批准搜索缺失、记录、重试和停止。宿主没有符合任务隔离的已获准搜索入口，维持权限并保留验证缺口。
  - `high` `bad_plan` 引导式 GDD 可跳过关键节。核对发现与结束两段转换和固定上游工作模式，按计划第 4 小节补齐，并保留通过的 Express。
  - `high` `bad_plan` GDS 设计出处绑定不充分。真实 Express 的七条结构记录指向仅含菜单动作的一行，主助手会加载为已验证历史。按第 1 小节绑回不可变设计原件位置，并排除旧记录的未验证回流。
  - `high` `bad_plan` 生成的 GDD 和升级前漏捕获的恢复稿无法进入来源选择。按第 2 小节接通候选与附属文件，同时按真实捕获修订保存旧实时原件。
  - `medium` `patch` 同项目轮询会替换待答表单，核对调用可使另一个任务的进度丢失当前值。按第 5 小节维护检查点表单。
  - `medium` `patch` 浏览器没有最近 50 条以前的任务入口，详情忽略下一批事件游标。按第 5 小节提供旧任务读取与完整分页。
  - `medium` `defer` 双执行器正向度量未闭环。原生 OpenCode 成功到指定目录和会话后收到 HTTP 429，按已授权边界保留原配置和真实凭据。
  - `low` `patch` 第一轮八条提交正文缺少工程引用，且证据清单遗漏 Express 复测。实施记录补齐提交对应 Story 2.2、适用 AD/ADR 及实跑，保留现有历史，从修复小节起在本地提交正文添加引用。

外部 A 第 6 阶段于同一候选独立确认两个 P1 和两个 P2。除已列的 GDS 出处和历史卡片，契约要求的共享适配入口仅有提示标签，以及导入回执没有刷新浏览器 GDD 来源。原稿第 6.2、6.3 节复核支持第 3、2 小节的修复。第 7 阶段记录 46 项 Windows 回归、真实 Edge/Codex，及 OpenCode 429、未获准搜索、创作者 H1 等未验证事项，保留正式验收状态。

### 2026-12-09 — Review pass 2 at `4db4e70`

- verdicts: 7 findings — high 2, medium 5, low 0, false 0, maybe-false 0
- findings:
  - `high` `patch` 普通设计助手可将原话交给公开研究。外部 A 独立确认同一边界，修复为显式公开入口，服务在任何研究子任务和网络调用之前拒绝泛化提案。
  - `medium` `patch` 从选定快照执行的校验或 PRD 仍可能将通用操作指令混作设计出处。收紧选稿操作，保留允许创作者陈述设计内容的其他工作流。
  - `high` `bad_plan` 脑暴和叙事的层级只记录 SKILL.md。核对上游两份逐步加载规则和原生叙事首轮记录，调整为实际逐步加载并保存菜单。
  - `medium` `patch` 续接技能证明可误用老记录，旧线程的初始记录也可能超出日期窗口。验证时拆开当前轮和历史激活，并支持与任务绑定的真实旧 UUID。
  - `medium` `patch` 完整稿校验报告只核对文件名和非空，补上固定版报告要素与精确证据验证。
  - `medium` `patch` 失败后的原菜单允许提交相反模式，与已存模式冲突。保留待答状态和已定模式。外部 A 还发现早期引导式回答缺少可引用来源，一并分小节复验。
  - `medium` `defer` OpenCode 正向度量仍由真实 429 阻断。Codex 缓存研究的独立实测已补齐，原研究暂停记录更新为当前 OpenCode 分支。

### 2026-12-10 — Review pass 3 at `26cbc05`

- verdicts: 5 findings — high 1, medium 4, low 0, false 0, maybe-false 0
- findings:
  - `medium` `patch` 终步首次可直接登记候选，评审别名和原生叙事菜单识别不全。修正当前步骤守卫和全文确认，保留未请求前不展开其他流程。外部 A 独立确认全文和最后正文身份需要绑定。
  - `high` `bad_plan` 领域研究可在初始化登记最终报告。真实搜索和来源核对已证明，补复核了原生六步范围确认、同线程状态和失败重试。
  - `medium` `patch` 原生 blocked 返回覆盖正在等待重试的原答案。保留正确原步骤、待答和真实阻塞原因。
  - `medium` `patch` 同项目迟到事件的旧来源列表覆盖同页导入回执。修复后以真实 Edge 保留当前选择。
  - `medium` `defer` OpenCode HTTP 429 仍阻断真实正向度量，历史受限配置和真实回执保留。

### 2026-12-10 — Review pass 4 at `7b4c70d`

- verdicts: 3 findings — high 0, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `medium` `patch` 真实技术趋势草稿含过早综合。保持中间稿只进入对应段，结合持久化的真实六步约束最终进度元数据。
  - `medium` `patch` 源选择竞态的反方向仍会发生，旧项目刷新可清掉刚由轮询发现的候选。合并同项目不可变来源并实际覆盖两种到达顺序。
  - `medium` `patch` 固定叙事审阅正常选项可能超过通用六项限制，未给出时也缺全文查看入口。补终步原生菜单与安全退出及预览，保留原已完成原生回执。

外部 A 复核关闭上一轮 P2，保留第 7 阶段 OpenCode 429、物理启动与创作者签认。验证范围中的浏览器夹具故意在请求边界拦截退出和执行，分别核对页面状态和发送内容。

## Design Notes

Use the same registry for root and child authorization and preserve ordinary executor behavior. A checkout without the pinned runtime package shows a missing dependency with a local provisioning diagnosis. OpenCode V2 verified exact seven using a pinned skill root and deny-all then explicit seven `skill.use` entries. Keep selected-workflow execution narrower. Codex preflight remains deny-by-default and receives only service-selected pinned workflow instructions. Candidate registration and attempt ownership commit together; exact source bytes live outside the model projection. If GDS domain research cannot reach approved search, persist a retryable blocked state instead of inventing references.

## Verification

- `python -B -m unittest discover -s workbench/tests -v` and `node --check workbench/web/execution.js` pass on Windows; include focused tests per slice.
- Run actual `local01_cli.py` and real Windows Edge fixture for catalog, authorization and persisted modes, source bindings and history. Archive sanitized assertions.
- Run real permitted Codex with synthetic input to prove workflow execution and separate validated proposal. Record existing OpenCode 429 and any missing positive evidence in the review. Confirm expected IDs and files against native scope probe and exact pin.
- `git diff --check` and per-slice changes only. Compare source and sidecar SHA256 before and after. Find no surviving fixture servers or uncommitted partial edits.

## Auto Run Result

Status: built

实现候选为 `225bdfa23222a100f2f4a53c6cacf309f6c9bfae`，从 `905495c` 起保留 28 次逐小节验证的本地提交。工作台限制七个 GDS 项，三个原生直调和四个共享适配按任务绑定。主助手派工只使用已核验的结构结果。来源、原生会话、步骤、重试、审阅与候选按项目和修订保存。

- `workbench` 的目录、执行运行时和原生适配器绑定任务与白名单。设计出处、GDD 步骤、原生激活、校验及研究分别有独立对照和回执。
- `workbench/web` 维护当前身份、来源选择、待答表单和完整历史。真实 Edge 复验范围在上方按夹具记录。
- 四轮 BMAD Quick 的判定与修补已逐项列出。末轮三项已复核所列定向证据，无待处理代码修补。外部 A 分别记录第 6 阶段实现复核与第 7 阶段部分验收。
- 最终带代码候选在 Windows 通过 79 项回归、四个 JavaScript 文件的 `node --check` 及 Git 差异检查。原生 BMAD 五个 Epic 追踪均通过，共 63 项。详见 [Windows 测试](../../../../../logs/local01/verification/e02-workbench-225bdfa-tests.txt) 与 [BMAD 追踪](../../../../../logs/local01/verification/bmad-ticket-trace-225bdfa.json)。
- 复审后续标记为 `false`。修补复验后的剩余证据是 OpenCode 真实 HTTP 429 下的正向生成和原生续接、E01.2 Windows 资源管理器物理双击与 Retry 对话框、创作者 H1。E03–E05 保留为等待实施范围确认的草案。
