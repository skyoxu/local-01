---
title: "E03.3 运行并展开 G1 至 G4 核验"
type: feature
ticket: 3
created: 2026-12-10
status: built
baseline_revision: 8130fd09773f91858bf56241a3910ff8abc90a4f
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 2
followup_review_recommended: false
context: ["AGENTS.md", "CLAUDE.md", "docs/agents/12-execution-rules.md", "docs/adr/ADR-0011-windows-only-platform-and-ci.md", "docs/adr/ADR-0031-security-profile-host-safe-default.md", "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Traces:** E03-REQ-08, E03-REQ-09, E03-REQ-10, E03-REQ-11, E03-REQ-12, E03-REQ-13, INV-1, INV-5, OKR-1, OKR-3.

创作者需要从正常工作台检查选中 GDD 的结构、引用、行为和数值。输出要指回规则原文、实际命中的路径或逐步计算。修改一处时要区分受影响的检查与仍有效的旧依据。

## Boundaries & Constraints

**Always:** INV-1 绑定工作区、项目、选定 GDD 身份、修订、操作与证据。INV-5 只计算当前适用且实际验证通过的层。G1 总适用。缺材料、尚未确认的适用性、失败及过期都不得显示为通过。清楚展示理由和可复核出处。

**Never:** 结构检查通过不会使行为或数值自动通过。模型可以提出候选材料，实际校验、落盘和计数用可重现的本地规则。展示项目修订与所选原稿修订两个归属，不混为同一字段。不发起额外执行器或外部网络检查，不新增 GDS，不签认 H1。访谈和人工验收归 E04、E05。

## I/O & Edge-Case Matrix

| ID | 场景 | 原稿及状态 | 正常入口的结果 | 错误处理 |
| --- | --- | --- | --- | --- |
| E03-REQ-08 | 断引用或缺所需材料 | GDD 提及缺失的相对附件、未定义的表或章节 | G1 定位到引用行、展示短引文及缺少项。修复后该层对当前修订通过 | 禁止探测超出项目的路径。未知参考保持未决 |
| E03-REQ-09 | 同一价格不一致 | DBT 权威范围与单位中定义为 2，另一处相同范围使用 3 | 展示权威、不同取值及在同一作用域的冲突的实际引文位置；不同范围可区分 | 缺权威、单位或范围不清楚时报告待裁定 |
| E03-REQ-10 | 满包分支被遮挡 | 有序 RT 将 `剩余容量 ≥ 0` 放在 `= 0` 之前，显式满包场景和不匹配兜底 | 展示输入状态、实际首匹配、被挡分支及兜底覆盖；仅在可重现的范围内判定不可达 | 无足够条件或分支语言无法成立时保留待检查 |
| E03-REQ-11 | 复算组合结算 | 容量 10、已有 9、奖励 3，稿件声称到账 3；A2Z MOD-06 回收分支 | 逐步计算、预期到账 1、原文到账 3、差异及出处。A2Z 先替代基础、再加成、再截于 10 | 计算失败、单位冲突或输入缺失不会显示通过 |
| E03-REQ-12 | 不适用与缺项 | 明确无相关组合数值的谜题，另有适用但缺参数的稿件 | 仅有根据且说明理由时 G4 不适用；缺参数或未知仍待检查或有问题 | G1 始终适用 |
| E03-REQ-13、OKR-3 | 顺序表与定向改稿 | 有明确 DBT、RT、LED，改动一项价格或容量 | 可展开当前适用表、出处和检查过程。相关层进入复查，无关有效依据及历史可查询 | 不可靠匹配按受影响证据处理，绝不复制旧绿灯 |

</intent-contract>

## Code Map

- `workbench/service.py` 的认证 API、`execution.py` 及 `execution_runtime.py` 的本地路由、`execution_cli.py` 和 `web/` 是现有实际入口。实现 `local01-check-gdd`，可单次由 CLI 或真实网页发起和读回。确定性检查无需启动模型。
- `workbench/projects.py:ProjectIndex.project_transaction/submit_intake`、`gds_sources.py:select_design_input`、`mechanics_revisions.py` 提供项目/工作区/不可变来源、接受编辑及已验证依据结转的示例。新层校验的保存、来源与结果身份、历史、幂等用对应的本地模块，避免不相关改动。
- `workbench/design_projection.py:gds_reference` 与 `markdown_blocks.py` 提供原文位置和证据文本边界。允许现有 GDD/TXT 与真实原生 GDS 原稿。保留 Unicode 码点位置。表格需要语义完整的分支、权威及计算规则，识别明确结构；无法核定一段时准确报告，不发明规则。
- `workbench/design_portfolio.py` 与 `workbench/web/pillars.js` 供同源投影及历史面板参考。公共表单显示项目、编辑修订、最近 H1、当前环节、下一操作、通过数／适用数。E05 尚无真实 H1 时显示尚无 H1。

## Tasks & Acceptance

**Execution:**

- [x] A。添加确定性入口、G1 结构和相对引用检查，支持 GDD 和可安全验证的同项目原件。将上游链接解析及锚点验证移植到已冻结的文档和附件清单，保留 Apache-2.0 许可与修改说明。聚合状态含 G1 总适用，留存本地操作和检查回执，提供真实 Windows CLI 与 Edge。验证缺文件、原句、成功例和没有材料的正确反馈；单独本地提交。
- [x] B。展示 DBT 和 G2 出处，核对同一范围中权威定义与重复消费者的值、单位和范围。验证两个成本出处、准确受影响信息和单位歧义；单独本地提交。
- [x] C。展示 RT，按明确条件有序判断可重现场景和兜底覆盖。验证满包遮挡、直接可达和未指定初始状态三种情形；独立提交。
- [x] D。展示 LED，按声明输入和单位做 Decimal 替换、加减、倍率、舍入、上下限及对账。验证真实固定 A2Z MOD-06 与中文容量回执、错误顺序或缺明确适用依据。单独提交。
- [x] E。让所有适用证据显示在同一公共表单，核对已接受修改后的选择性失效和原历史，保持例如改奖励上限不使无关 G2 价格全失效。任何失败、待查或过期结果不得计绿。真实 Windows 两入口验证后独立提交。

**Acceptance Criteria:**

- E03-REQ-08、OKR-1。当创作者从所选 GDD 触发结构核验，工作台应显示必需材料和未解引用的位置。
- E03-REQ-09。当创作者核对一致性，工作台应给出可复核的作用域、权威定义与消费位置。
- E03-REQ-10、OKR-3。当创作者核对行为，工作台应给出可重跑的前提、动作和真实命中、遮挡或兜底。
- E03-REQ-11。当创作者核对组合结果，工作台应从已声明的输入复算每步及预期差异。
- E03-REQ-12、E03-REQ-13。当层确实不适用时，工作台应给出理由并跳过计数。当设计需要规则表，应展示对应 DBT、RT 或 LED 的当前原文依据。
- INV-1、INV-5。若同一项目接受新修订，工作台应保留历史结论和未受影响的已验证证据，相关的旧依据须等待核对。错项目或错来源的请求不能更新目标记录。

## Implementation Notes

- A–E 本地提交为 78d673b、c8a2ccd、d1222a9、228db72、0ee2307。Windows 最终回归 180 项通过，真实 Edge 与 CLI 证据归档为 story-rule-checks-final-kbDkiw。

- 首轮修补已验证提交为 03c0ad3、a5e98f1、4750803。Windows 188 项通过。已核对实际 Windows Edge 158、CLI 原生收据及测试服务已关闭。

- 第二轮修补 7f06655、c92accb、00f2934。原文、区间并集、作用域和适用性经实际入口验证，Windows 作者回归 199 项通过。

## Plan Change Log

### 2026-12-10 — 依据复核结果修补

保留原计划意图和五笔独立实施提交。先修 G1 普通 TXT 附表、准确表格和必要原件证明，及适用 Apache NOTICE 署名；实际 Edge 能从问题定位同一绑定原文。再修 G2 作用域，并以已有 DBT 映射做 G4 权威引用及 MOD-06 SU4/SU5 真实条件、可复查出处和失效，把这一依赖放在同一独立小节。最后修适用性理由与同修订服务状态变化后的页面更新。各小节验证后立即本地提交。E03.3 锁定 NOTICE 为 gamedev-skills 38c4a026 根文件，保留适用版权和归属。禁止在本地项目规则核验中执行未授权的网络调用、程序式规则或越出项目的读取。用正负案例同时证明修复，保留原稿和 fixture 的证据身份。


### 2026-12-10 — 分层证据可靠性修补

按三笔独立验证推进。第一笔处理 G1 表名、重复表与实时附件原文，保持项目范围及冻结历史。第二笔处理规则表的边界竖线、并集覆盖及破损 DBT 权威影响，保留有证的独立适用范围。第三笔处理排除理由冲突，使 G2/G3/G4 与各自规范一致，并覆盖同一来源实际阅读。按对应行为验证后立即单独提交。保留已关闭的旧发现与既有原生证据，不启动额外模型、外部检索或修改账户。

## Review Triage Log

### 2026-12-10 — 首轮两路复核
- verdicts: 6 findings — high 4, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` 必需表只测同名锚点，同名标题和普通正文会假通过。验证确有对应表原件或显式表材料；保留引用行诊断。
  - `[medium]` `[bad_plan]` 一个作用域的无单位消费行影响另一作用域。隔离可定位的参数与作用域，只有无法定位作用域的条目才影响同名待裁定。
  - `[high]` `[bad_plan]` G4 独立 LED 无法验证 DBT 权威输入，原生 MOD-06 也漏引权威 DBT-E04。支持同作用域、同单位、明确且唯一的 DBT 引用，记录该原文并在 DBT 编辑时准确失效。多权威或引用不明留待查。
  - `[high]` `[bad_plan]` 原生 MOD-06 无条件执行了 SU4 截取。解析确定的 SU4 条件与 SU5 兜底，证明当前声明的顺序、阈值和权威一致。变更阈值后按当前证据出现结果差异或未定，不能保持旧通过。
  - `[high]` `[bad_plan]` 明确叠加但缺参数的 G4 可通过任意非空不适用理由退出分母。验证有根据的适用性质，冲突或缺证据时待检查；纯谜题的明确非组合规则仍可不适用。
  - `[medium]` `[bad_plan]` 同修订的检查或附件变化后，网页继续显示旧通过。用现有绑定轮询重读服务证据，保持操作幂等、跨项目和来源拒绝。验证读回时经过真正的证据变化，而非切换项目才更新。

外审 A 另确认 G1 会忽略普通中文「奖励按附表结算」缺表，是原稿 §2.4 的直接反例。原文出处页面应通过实际作用域定位到相应段落，而不只有一条标签。上游 Apache 脚本适用的 NOTICE 署名需要随修改版本保留。外审验证了固定 A2Z 文件、正常 Edge 和 CLI、180 项终端通过回执，支持已验算的路径，不能替代缺失的 DBT/SU4 依赖、普通 TXT 及通过数刷新。


### 2026-12-10 — 修复复核
- verdicts: 6 findings — high 3, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `[medium]` `[bad_plan]` 同修订的实时附件发现给出尚未冻结的新摘要和位置。只在当前原稿确切范围复查同一受限附件清单，校验哈希、短引文及范围后打开该快照。保留历史冻结资料。外审的同一反例并入此项。
  - `[medium]` `[bad_plan]` 同一文件多张同名表被首个提前返回掩盖。合并枚举确切候选和行号，同名模糊时提示选择。明确锚点仍可定位。外审另有带反引号显式表名丢失的反例，按原文识别声明，同时不启用示例中的普通文本。
  - `[high]` `[bad_plan]` 数值域被多个先行分支共同覆盖时误报兜底未验证。对声明的一维有限或无限数值区间以准确的开闭边界检查并集。多维无可证明时仍待查。
  - `[high]` `[bad_plan]` 列数损坏的另一个 DBT 权威被 G4 索引忽略。保存已辨认的标识和作用域的歧义，使关联 LED 待查；有独立完整依据的其它作用域继续可用。
  - `[high]` `[bad_plan]` 同时声明不适用和实际需要规则时仍可被排除。对 G2/G3/G4 按实际规则与原因识别冲突。缺参数、分支待补充、资格不明均待检查。
  - `[medium]` `[bad_plan]` Markdown 表格允许无边缘竖线，G1 能看到而 G2–G4 漏掉。按经过 G1 证明的表格边界对齐并保持原位置。

外审 A 在候选 `47508031ab18da2e8a31fe131813c3277e32477c` 确认上轮四项均有关闭证据，无新增高优先级外审发现。真实 G1 点击、中文容量、固定 A2Z、六次同修订状态变化及 188 项终端回归分别有证。据此推进已确认边界修补。


### 2026-12-10 — 第二轮候选复核
- verdicts: 4 findings — high 2, medium 2, low 0, false 0, maybe-false 0
- findings:
  - `[medium]` `[patch]` 正常相对链接里的成对括号被截断。沿用已存在的相对项目路径与文件身份验证，使用平衡的目标解析。
  - `[high]` `[patch]` 写有 Markdown 链接的「按附表结算」仍只检查文件。链接文本的表格义务须验证实际目标内的表并定位到原文。
  - `[high]` `[patch]` 在「不涉及组合结算且奖励会叠加」中正确拆分对立子句，后半句的叠加信号不被否定前缀掩盖。
  - `[medium]` `[patch]` G1 接受的无 Markdown 横线的纯 TXT 分隔表可在已声明 DBT、RT、LED 节丢失。采用同一表格成立条件并核对表头和数据原句。

外审 A 已关闭上一轮两个 P2，定向修补与现有实机证据均通过。候选 `00f29340fa2cbfd24a095e9645d134d75aaa71d5` 的 199 项原生终端回归通过。上述具体反例由 Quick 新补。

### 2026-12-10 — 局部补丁复验

- BMAD Quick 的四项局部问题分别由 `7f900d9`、`f8f0237`、`9c54681` 关闭。Windows 当时全量 204 项通过。
- 外部 A 在 `9c54681` 的局部复核发现一项 P2。G1 对有效链接解析完整目标后仍会误报转义括号锚点缺失。局部补丁 `04ebf16` 先处理 Markdown 转义，再保留百分号编码的字面数据。新增回归先在旧候选失败，后在修补候选通过。外部 A 单独复核已关闭。额外用真实 CLI 与 Edge 各观察两个隔离项目中的有效锚点通过和缺失锚点报错。 [锚点实机记录](../../../../../logs/local01/verification/rule-check-anchor-NUoMXg/result.json)

## Design Notes

资料库原稿 v8 SHA-256 `e8f550cb487cbceb5186c1031d76752f662f6614fcab5464db4a5e85eac637e4` 的 §2.4–2.6、§4、§6.3.1。按固定 Apache-2.0 `check_docs.py` 的链接目标与文稿状态检查适配 G1。记录采用的文件、提交、修改及许可，保留实际复用与方法参考的区别。G2/G3/G4 采用 Donchitos 原始框架的权威登记、跨系统推演与公式兼容规则。G4 不依赖可选 Z3。 [G1 固定检查](https://github.com/gamedev-skills/awesome-gamedev-agent-skills/blob/38c4a0267b7fc7e454a53186992ba30d209f04ac/skills/workflows/game-docs/scripts/check_docs.py) · [跨稿一致性](https://github.com/Donchitos/Claude-Code-Game-Studios/blob/abc0de79d6ceb0b5d7aa693945849b3937afbe6a/.claude/skills/review-all-gdds/references/2-consistency.md) · [场景推演](https://github.com/Donchitos/Claude-Code-Game-Studios/blob/abc0de79d6ceb0b5d7aa693945849b3937afbe6a/.claude/skills/review-all-gdds/references/4-scenarios.md)

A2Z 固定原件 `logs/local01/tooling/a2z/74343b5fa8522b4167a355bedbe8c004cb7450e2/gdds/big/siege_deck_2d.md` SHA-256 `7af834a2f229c76bd353f7d5c67d6c4c743a07aaf25ae0e38e30145c5f3b47a6` 的 MOD-06 第 1230 行，参照 SUP-R1 与 SU4–SU5。真实原稿断言例的供应约束 `3→12→13→10` 要在公开入口回指原文，不靠单独手工计算充数。另以中文容量稿核对 `9+3→12→10`，实际新增为 1。 [MOD-06 原件](https://huggingface.co/datasets/KRAFTON/A2Z-GameSpec-Bench/blob/74343b5fa8522b4167a355bedbe8c004cb7450e2/gdds/big/siege_deck_2d.md#L1230)

保留独立提交及历史，运行验证置于既有 `logs/local01/verification` 下。浏览器使用实际 Windows Edge 与正常票据。不能因自动化试样、目录记录或模型陈述发布正式验收。原项目用户资料或设备状态不更改，不开启外部网络或额外执行权限。

## Verification

- `python -B -m unittest discover -s workbench/tests -v`、受影响网页脚本的 `node --check`、`git diff --check`。
- 从正常 `local01_cli.py --workspace <隔离夹具>` 及实际 Edge 导入同一真实输入，按层核对来源身份、检查状态、通过数与适用数、规则表和错误分支。使用上文两份真实或可复算试样，记录终端结果和在用的源 ID。没有替代执行器成功的要求。
- 打开已通过的确切修订后重交同一操作，再在另一个入口修改一个参数并查前后状态。使用外部项目、缺输入、错误顺序、模糊适用、历史选择覆盖负例。所有临时服务停止后再记录回执。

## Auto Run Result

Status: built

E03.3 最终代码为 `04ebf16e5267ba4deedae76dc936698f58792cac`。五个独立小节、两轮修订及最后局部修补均验证后单独本地提交。四层从同一 GDD 源投影当前适用性、可复核引文、检测结果和历史回执。G1 复用 Apache-2.0 脚本中的结构核对逻辑并附归属说明。

- `workbench/rule_check_*.py` 解析同项目材料、DBT、RT、LED 并保留原文坐标与选择性影响。 `rule_checks.py` 绑定当前和历史检查。现有执行路由与 `web/rule-checks.js` 将相同视图接入 CLI 和浏览器。规则采用解释性算术与保守的边界证据。
- Windows 完整回归 205 项通过，JavaScript 语法和 Git 差异检查通过。BMAD 五个 Epic 追踪均干净。 [Windows 回归](../../../../../logs/local01/verification/e03-rule-checks-04ebf16-tests.txt) · [BMAD 追踪](../../../../../logs/local01/verification/bmad-ticket-trace-04ebf16.json)
- 实际 Edge 158 和 CLI 核对同修订重放、错项目保护、新旧稿切换、4/4 到 3/4、G2 原证据保留。中文算例 10／9／3 的到账为 1，原稿声称 3。固定 A2Z MOD-06 真正按 SU4 执行 3 → 12 → 13 → 10，样本其余还缺材料的 G4 场景保留待查。 [实机记录](../../../../../logs/local01/verification/story-rule-checks-final-LUjkft/result.json)
- 外部 A 第 6 阶段关闭锚点 P2。第 7 阶段按真实工作台证据支持 E03.3 后续交接。OpenCode 原生正向、Explorer 实体双击、Retry 及正式 H1 各自待验。
