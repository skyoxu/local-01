---
epic: epic-artifacts
date: 2026-12-13
verdict: accepted-with-open-items
criteria: declared
headless: true
---

# E06 项目成果可追溯复盘

## Epic summary

[项目成果可追溯](epic-artifacts.md) 下 6.1 与 6.2 均为 built，pending_tickets 为空。

| 验收切片 | 工程状态 | 本轮版本区间 | 非合并提交 | 路径 |
| --- | --- | --- | --- | --- |
| [6.1 同名成果](tickets/story-catalog.md) · [实施记录](tickets/story-catalog-plan.md) | built | `12c83f8761357e2e46c6356c1bd419883145b359..43cfaa58598c583646cfe53040ee896b1e0f4618` | 20 | 45 |
| [6.2 旧稿与复用](tickets/story-lineage.md) · [实施记录](tickets/story-lineage-plan.md) | built | `43cfaa58598c583646cfe53040ee896b1e0f4618..3153de58dd645a7f3a1adec4e8855d81e661ce77` | 36 | 69 |

两个基线都在本机分支上，后一段以复盘前 HEAD 推定截止。BMAD git_evidence 与 Git 分段对照，无合并，合并路径去重后 90 个文件。原生 status、find 和 trace 回读 [票据](tickets/tickets.toml) 与两份实施记录，E06-REQ-01 至 11、INV-1/8/11/15 和 OKR-4/5 均有映射。无缺项、漂移、悬空引用或丢失的计划链接。工程记录分别见 [6.1 审查](tickets/story-catalog-plan.md#review-triage-log)、[6.2 审查](tickets/story-lineage-plan.md#review-triage-log)。本轮无独立的运行文档子目录，保留按候选编号归档的测试、Edge 回执和本地提交。没有单独归档的完整会话日志，不据此推断人员决策或过程原因。

联合审查发现的问题按独立修正继续推进。后续 `3153de58dd645a7f3a1adec4e8855d81e661ce77..a42a168e36ffbaf8bcbc0df3bc769232ce25d10d` 有 16 个分项提交。原始区间、失败证据与最终回归分开保存。

## Findings

### 工程结构

- 对比全段两端的 Python AST 与 Studio 静态相对导入，排除生成包。116 到 121 个服务模块，加载时模块依赖 564 到 618 条，两端都无环。计入函数内导入后最大互达模块组从 26 个到 62 个。[目录读取](../../../../workbench/artifact_catalog.py#L123) 和 [修订历史](../../../../workbench/artifact_revisions.py#L82) 互相依赖，[来源](../../../../workbench/gds_sources.py#L78) 与 [发布组](../../../../workbench/gds_publications.py#L107) 也互相调用。Studio 源码静态相对导入 23 到 30 条，无环。接受当前加载行为，今后新增读者优先复用只读投影，避免继续扩展双向依赖。静态互引没有证明运行时递归。
- 去除测试和生成包后，两段分别净增 980 和 1297 行。在涉及改动路径的跨文件比较中，去空白和整行注释后连续六行相同的片段由 1 处降至 0 处。最大的原有 ExecutionStore 从 389 行变为 384 行。[来源模块](../../../../workbench/artifact_lineage.py) 的 323 行包括父版绑定、投影和事务。未因文件长度单独要求拆分。[回执存储](../../../../workbench-ui/src/live/artifacts.ts#L114) 两类日志有不同作用域和负载。允许分别校验，若合并存取逻辑需保留精确回读。
- [单任务回读](../../../../workbench/execution_history.py#L115) 仍须校验项目的发布组。延期到实际出现长历史性能证据时再评估索引或范围复用，禁止跳过祖先和配组核验。没有在用户项目测试性能，不给出延迟结论。

### 需求与证据

- E06-REQ-01 至 06 对应 [项目目录](../../../../workbench/artifact_catalog.py#L123)、[命名](../../../../workbench/artifact_names.py) 与 [修订事务](../../../../workbench/artifact_revisions.py#L130)。回执、原件及重放绑定项目和精确版本。6.1 的 242 项为原候选记录，独立保留。OKR-4 本组核对不同主会话、分支、异项目和刷新后的版本、来源、状态与任务游标。
- E06-REQ-07 至 11 对应 [逐组核对](../../../../workbench/gds_publications.py#L193) 和 [原件、复用](../../../../workbench/artifact_lineage.py#L123)。6.2 的 387 项覆盖修订、来源、发布、旧件、拒绝和回执。OKR-5 本组核对同名、复用、缺件和并行修订。INV-1 与 INV-11 由版本、摘要、项目及父稿约束，INV-8 由原操作重放核验，INV-15 在本组只验证显式复用不扩展其他稿的子树。工作流恢复、生成前选简报和交付候选终验分别落在 7.2、8.2、11.1。

### 跨 Story 审查与修正

审查以 `3153de58dd645a7f3a1adec4e8855d81e661ce77` 为基准，差异 SHA-256 为 `2389d6cc80560e85346d91704d63172d27df799c56dce7424ef8169be6eb9a66`。下列修正均在独立开发步骤验证并保留提交。复盘按后继代码与证据复核。反例与验证缺口重复指出的同一问题只处置一次。

| 检查来源 | 触发条件、影响和处置 | 防止重现的依据 |
| --- | --- | --- |
| Adversarial、Edge-Case | 子任务在缺失原会话后由替代任务完成，主助手可能读到另一会话的上下文。已修正 `b450e3a`。 | [沿替代链识别子任务](../../../../workbench/project_chat_context.py#L350)，含连续替代的对照。 |
| Adversarial | UX 回执登记了与执行器不符的证明。已修正 `e37b5b2`。 | [共享证明校验](../../../../workbench/gds_publications.py#L20)，相同反例覆盖项目目录、主助手和组合选项。没有把合成回执解释为原生调用。 |
| Adversarial | 迟恢复文件干扰最新生成稿，或高于项目修订号的 TXT 挤掉合法输入。两项已修正 `db94d68`。 | [边界测试](../../../../workbench/tests/test_artifact_intake_lineage.py#L19) 对比生成稿、受理稿、越界数据和直接读取。 |
| Adversarial | 文字编辑后仍用较早 GDD 委派叙事，刚发布即显示历史。已修正 `fb7ec37`。 | [按派工时选项和修订核对](../../../../workbench/tests/test_artifact_catalog.py#L80)。原无效模拟输出已保留，用受控完整发布记录检验，不声称原生生成。 |
| Adversarial、Verification Gap | 同 ID 改名后普通 GDS 仍保留选中项，来源撤回后可选工作流变成无源派工。已修正 `50ab243`、`68323b5`。 | [普通、直接核验和可选表单](../../../../workbench/tests/artifact-source-poll.test.cjs#L196) 比较完整身份和撤回后请求数。 |
| Adversarial | UX 一件失效后仍可按旧标签预览另一件。已修正 `9f4368a`。 | [重新核对两个成员](../../../../workbench/web/pillars.js#L87)，[不完整配组反例](../../../../workbench/tests/artifact-history-browser.test.cjs)。 |
| Adversarial、Verification Gap | 游标未变但完整清单已变，已打开目录或重开报告显示缓存。取消编辑也会显示旧来源。已修正 `b85429a`、`2474138`。 | [摘要变化通知](../../../../workbench/tests/artifact-invalidation-browser.test.cjs)、[报告重开](../../../../workbench/tests/project-chat-browser.test.cjs)、[取消后只读重取](../../../../workbench-ui/test/reuse.test.mjs#L48)。 |
| Adversarial、Edge-Case | 首次提交的父稿已明确失效时编辑器误切换为待核对。已修正 `b20b182`。 | [区分明确拒绝和回执丢失](../../../../workbench-ui/test/artifacts.test.mjs#L146)。若先丢回执、父稿又缺失，`a42a168` 支持取回正文和编号、主动确认退出本标签的核对，不会自动重发。 |
| Adversarial、Edge-Case | 草稿发布回执存在但正文行缺失。已修正 `1c8ed12`。 | [发布记录为准](../../../../workbench/artifact_revisions.py#L82)，待核对数增加，拒绝重新创建。 |
| Edge-Case | 显式研究链接尾部标点被误去掉。已修正 `bf76d48`。 | [链接与正文句号对照](../../../../workbench/tests/test_gds_research.py#L39)。 |
| Adversarial、Edge-Case | 口语化修改请求遗漏，流程咨询被误拦。已修正 `ddfe560`。 | [主子输入框正反例](../../../../workbench-ui/test/artifacts.test.mjs)。自然语言提示只辅助选材，服务仍要求精确版本。 |
| Verification Gap | 同逻辑 ID 的手工 GDD 修订单独复用，旧签认与新稿同时存在。两项补查见下文。 | 隔离样本核对目标版本和状态。未将旧快照的实际鉴权判定计入本组。 |
| 综合复验 | 原脚本发送额外折叠操作导致超时。已修正 `5476acb`。不同操作并行修订再打开的场景已固化 `a0adfce`。 | [目录重开](../../../../workbench/tests/artifact_catalog_edge.cjs#L176)、[并行修订](../../../../workbench/tests/test_artifact_revisions.py#L99)。 |

## Behavior verification

- [6.1 原检查索引](../../../../logs/local01/workflow-build/checks/6.1-review-fe0d83b.json) 和 [6.2 原检查索引](../../../../logs/local01/workflow-build/checks/6.2-review-a5c8ec1.json) 保留独立候选和原始结果。6.2 候选至本轮复盘起点的产品与测试源码完全相同。其 [Edge 回执](../../../../logs/local01/verification/e06-2-lineage-b6fbf0d2e8d1466fb0987701f338b1ec.json) 中两份已保存的同名设计共用一份简报，只有 A 核对后新增一条关系，B 和两份原关联保持，跨树误入为零，旧 TXT 字节不变。
- 最新候选真实 Edge、隔离配对、Studio 及 SQLite。原 6.1 [补测](../../../../logs/local01/workflow-build/checks/E06-catalog-edge-3153de5/result.txt) 一度等待 Tide A 超时。[延迟打开诊断](../../../../logs/local01/workflow-build/checks/E06-catalog-delayed-open-3153de5/result.txt) 直接观察到项目最初折叠，自动恢复后展开，旧脚本再次点击使其收起。用正常控件展开后 [十个视图](../../../../logs/local01/verification/e06-1-catalog-be1c597d8d9745f783a09867233c6162.json) 均通过。另一次 [只记录状态的诊断](../../../../logs/local01/verification/e06-1-catalog-b3e945f54f1b4cc992ea4196697e6fa1.json) 通过，浏览器重载时有一条 WinError 10053。诊断与未改脚本首次运行分开保留。模型、登录、分支原生响应、同秒发布和丢回执均受控。实际模型调用为零。
- 临时项目的 [两个独立操作同时修订](../../../../logs/local01/workflow-build/checks/E06-parallel-3153de5/result.txt) 读回两个原件和两个草稿，父稿相同，任务新增为零。[草稿目标复用](../../../../logs/local01/workflow-build/checks/E06-draft-only-3153de5/result.txt) 只新增草稿关系，原版、另一设计与正式输入未变。[合成签认快照](../../../../logs/local01/workflow-build/checks/E06-historical-3153de5/result.txt) 两次重开，列表和详情仅原 GDD 和配套 UX 显示 signed，新 TXT 未签，旧回执不变。没有使用真实项目、签认或公网。

- [联合回归索引](../../../../logs/local01/workflow-build/checks/E06-aggregate-a42a168.json) 共 406 项。产物 76 项、关联后端 192 项、网页控制器 105 项在 `b85429aa84977658d02f785f023ba06fe41ddb8f` 验证。后继只涉及 Studio 编辑器、回执存储、相应用例及生成资源，Studio 33 项、类型检查和资源重建在 `a42a168e36ffbaf8bcbc0df3bc769232ce25d10d` 通过。无跳过，差异空白检查通过。
- 最终候选的 [目录实测](../../../../logs/local01/verification/e06-1-catalog-f7f40b79002048d29fc6bdeca4186855.json) 与 [复用实测](../../../../logs/local01/verification/e06-2-lineage-525db2ac57c04366b602420780265e09.json) 都使用 Microsoft Edge，十个视图目录一致，A 由 1 到 2，B 仍为 1，误入另一稿及撤回后新增派工均为零。后者发生一次模拟丢回执期间的客户端中断 WinError 10053。原操作回放与重开计数成立，未自动调用模型。

## Previous-retro follow-through

这是本轮增量的第一个 Epic。没有前序复盘文件，也没有可核对的前序行动项。

## Action items

1. 工作台维护者在长项目历史出现可复现性能问题或新增高频读者前，按 [单任务回读](../../../../workbench/execution_history.py#L115) 的调用链量测发布组查询成本。保留完整性检查。本项延期，没有因静态调用次数推断实际卡顿或增加门槛。
2. 8.2 实施者按原范围补齐“先指定同一简报、正式生成两份设计、只修订其中一份”的连贯场景。6.2 的显式后补关联只证明已保存版本的独立性。[8.2 设计文件选择](../epic-guidance/tickets/story-design.md) 已承担该项，不重复拆票。

## Decision records

复查两份实施计划的意图、设计、实施与变更说明。[AD-6](../../arch-spine-workflow/arch-spine-workflow.md#ad-6-版本和来源) 和 [ADR-0035](../../../../docs/adr/ADR-0035-local01-invited-access.md) 已记录项目内版本、原件核对、显式复用和权限边界。其余界面选择和诊断手段可以独立替换。未提出或新增 ADR。

## Acceptance verdict

accepted-with-open-items。按 [声明条件](epic-artifacts.md#done-when) 判断，版本回读、原件追溯、错配拒绝和两项本组衡量都有真实入口及独立记录。两条票据均已构建，未完成票据为零。列出的后续事项不阻断 E06 工程交接。这是机器复盘，保留工程看板的确认步骤。

## Open questions

受邀、本机和 CLI 的实际身份关联由 7.1 核实。正式创作与 H1 需使用实际版本和本人身份，未在此执行。旧材料明确复用不等同于签认或出包。

## Assumptions

按本轮顺序以显式目录选择 E06，使用无人值守模式，未举行团队讨论。复盘起点的审阅结果与其后按已授权开发范围单独提交的修正分别记载。根据后继证据作出上述机器结论。两项行动均为后续建议，未以用户身份决定验收、登录或部署。
