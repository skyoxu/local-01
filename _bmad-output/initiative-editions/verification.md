# Local 01 工作版本增量审核

开发前基线 `d8e5969`。BMAD Build 的批准计划从 `6199d64` 起对比，首轮实现及 Edge 用例到 `e6adecf`。需求以本次会话确认的一会话一版本及摘要编辑增量为准。

## 七阶段复核

| 阶段 | 对账依据与结果 |
| --- | --- |
| 1 原始需求 | [R1–4](source.md) 覆盖会话归属、新建及复制、十次历史、锁稿、提醒和状态反馈。旧稿归属不明时保留只读。 |
| 2 PRD | [FR1–4](prd-editions/prd-editions.md) 区分普通复制和回复分支，补明分支锚点与不可验证内容的提示。 |
| 3 SPEC | [CAP-V1–4](initiative-editions.md) 逐项核对当前会话、幂等、错误不写入及签认快照边界。 |
| 4 架构 | [AD-V1–4](arch-spine-editions/arch-spine-editions.md) 复用项目事务、不可变发布和签认，使用线程标识与文档修订标识分别追踪归属和内容。 |
| 5 计划 | [3 Epic、6 Story](tickets/plan.md) 和 [BMAD 计划](../initiative-local-01/plan-working-versions.md) 覆盖正向、过期、跨会话、观察者、重放及恢复。 |
| 6 实现 | 按 `6199d64` 后的源码、测试与调用方复核。排除迟到发布衍生稿，隔离旧独立命令的无归属材料。修复已知主会话 ID 在切换中丢失、手工稿缺任务编号导致整批核验来源被页面丢弃，以及建议栏首次点击依赖摘要按钮挂载的问题。 |
| 7 验收证据 | Windows 真正的 Microsoft Edge 158.0.4370.45 无头运行。启动器一次性配对，隔离工作区，真实 HTTP 和 SQLite。模型答复使用受控适配器，没有生产调用、正式签认、正式出包或公网切换。 |

## 验证记录

- E1 S1–2，FR2–4。运行 `workbench.tests.test_working_versions`，含复制后原件丢失、双击重放、首条消息、跨线程写、旧标签冲突、十次历史边界、Brief 锁及不可信锚点。回滚以旧正文追加同版修订，可重新找回先前当前稿。
- E2 S1，FR1–4。`test_edition_consumers` 核对交付树、机制依据、预审、引用、派工。另有 `test_standalone_version_inputs`、`test_version_observer`、`test_project_chat_branch`、`test_project_main_chat`、`test_project_chat_result`。观察者创建、编辑和回滚均返回 HTTP 403。签认、导出旧记录回放由 `test_delivery_owner`、`test_delivery_export` 共 17 项受控用例覆盖。
- E2 S2–3，FR1–3。Studio 类型检查和生产资源构建成功。最终复测 Studio 73 项、浏览器脚本 121 项通过。旧目录复用测试曾假定任一 GDD 均可直接编辑，按 R1 改为覆盖简报和 GDD 只读下载及其他产物的编辑恢复。
- E3 S1，运行 `python -B -m workbench.tests.working_versions_edge`。先核实 V1 已有机制依据，再切换至只有简报的 V2。修改简报、刷新回读、新建空白 V3、复制 V1 至 V4、确认简报只读、编辑并恢复 V4、重开核对正文、回到 V1。V1 保留原先完成的机制状态。修改 V1 时取消保留输入，确认后机制、预审、签认和导出变为 waiting，第一建议为重新核验。取消核验时调度计数未增加。再次确认核验后，`check-gdd` 对该线程及当前稿件返回 200。页面无脚本错误、无失败 API 回应。核对数据库中 V4 仅有简报和 GDD 正文及其自身的修订，旧状态未复制。随后显式创建 V2 的 GDD，确认消费手改简报。
- 负向复现包括从原会话切换后旧进度误留，副本导致原稿机制状态从 done 误变 waiting，手工稿空任务编号触发 slice 异常，以及重新核验无确认框。校正页面就绪条件后，以同一 Edge 路径重新验证修复。

## 已知范围

- 本轮没有复跑仓库全量。基线 `6199d64` 同样未通过的三个 `test_guided_design` 用例为 `test_direct_effects_and_decline_without_pillar_review`、`test_branch_router_constrains_exact_version_before_delegation` 和 `test_manual_revision_of_an_unlinked_archive_does_not_invent_a_brief`。前两例重复针对已归档原件保存，第三例期望已归档原件仍可选。保留过期写入保护。
- 实施组复现基线与候选的 `test_delivery_repair.RepairTests.test_success_preserves_source_and_rechecks_once` 均因合成 epics 缺少设计摘录失败。未以放宽检查或删除旧断言消除失败。
- 工程交接只覆盖本次工作版本增量。原有修订正文大小限制 64 KiB 不变。没有对真实项目执行批量迁移。

## BMAD Quick 及修复后复核

独立只读审核从原计划与代码差异追踪到三个重要问题，见 [逐项处置](../initiative-local-01/plan-working-versions.md)。同一范围内复核原失效路径，代码候选为 `06a8862d9f13c6c9e8f6d6d6e1bd1bfd3933cc2a`。

1. `b3fddf7`、`f17d365`、`a0422d6`。保存无关笔记后复制 B，原先 A 有 GDD 却返回 0 份可用稿和 historical。现在两边各自返回 1 份。附加的 `working_versions_edge --note` 实测 A → B → A，A 机制为 done，B 没有借用，页面无写操作。
2. `4ebc810`。显式或模型后判定的生成任务在受理、派工与发布时核对双稿。五项生成测试覆盖旧标签、生成期间手改、无冲突正常更新和模型后判定。迟到回执保留为历史。
3. `003d4c4`、`138bd73`。阶段访谈在接收、追问和恢复时核对归属与发布文件。即使任务编号未变，手改后的旧访谈也不能继续派工。
4. `06a8862`。最后一次联测发现 GDD 保存时旧稿的核验轮询偶发 HTTP 400 gds_source_mismatch。修复后先等待读取完成再写入，同稿失败恢复读取，新稿启用独立读取。16 项核验刷新测试纳入 121 项。两个 Edge 场景连续通过，均未记录脚本或 API 错误。刷新中断连接产生的本机服务套接字关闭日志不计入业务响应。

最终 Python 定向批次 53 项通过，模块为 `test_working_versions`、`test_edition_consumers`、`test_standalone_version_inputs`、`test_version_observer`、`test_project_chat_branch`、`test_project_main_chat`、`test_project_chat_result`、`test_edition_interviews`、`test_generation_heads`、`test_artifact_revisions`。Studio 运行 `npm.cmd --prefix workbench-ui run build` 与 `npm.cmd --prefix workbench-ui test`。Node 定向脚本为 guide、project-chat-browser、delivery-match、delivery-export、artifact-source-poll、design-progress、ux-progress、interview-recovery-browser 和 rule-check-refresh。各批次有重叠，不合并计数。

没有遗留已证实的本次 P0、P1 或重要 P2。此记录仅用于工程交接。测试截图位于本机 `logs/local01/edition-qa/`，不入库。
