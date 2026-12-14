# 第一轮 · BMAD 工程交付核对

## 2026-12-14 预审摘录定向复核 · 39d9859

[Story 11.2](tickets/epic-delivery/tickets/story-preflight.md) 的 E11-REQ-10、12、13 在 2803a97 记录的摘录遗漏已按复现范围关闭。cross-file-9 按可见文字识别，保留原始行号及引文，对本作的约束与设计要求下的正文一并核对。旧规则的覆盖结果不沿用。未改 H1 权限。

三个预审模块的 [40 项定向测试](../../logs/local01/verification/1b90c48-excerpts/green.log)通过。重放原脚本并检查组装后的请求，共七例。两种[简报格式](../../logs/local01/verification/1b90c48-excerpts/markup.log)保留人数行，三种[混合报告](../../logs/local01/verification/1b90c48-excerpts/mixed.log)均有六对，两种[分行及模式表述](../../logs/local01/verification/1b90c48-excerpts/split.log)包含完整要求。纯事实报告仍可留在版本树内，缺值表格或只有标题与来源链接的要求保持待核实。使用隔离材料与受控适配器，未重启正式服务、调用真实预审模型或签认。

## 2026-12-14 第三次双审修复回读 · 交付代码 2803a97

依据 [3954cc0 的三项复现](../../logs/local01/verification/3954cc0-independent/index.md)核对下表。工作流的六个 Epic、17 条 Story、104 个工程要求未变。复核固定到 2803a9750f66fbf36046bf8c66dc0fed496d0887。

| 票据和本地提交 | 生产行为及反例 | 本机证据 |
|---|---|---|
| [E11.2](tickets/epic-delivery/tickets/story-preflight.md) 10–13、E11.3 · a36ad9e | 人数与联网限定可从标题、字段、正文、列表及表格保留原行。新规则使旧缓存失效。四种单人写法与联网双人冲突时均给出两端原文，关闭签认入口。未改签认权限。 | [12 项](../../logs/local01/verification/3954cc0-fixes/mode-green.log)及[最终规则的四组对照](../../logs/local01/verification/3954cc0-fixes/final-mode.log) |
| [E06.2](tickets/epic-artifacts/tickets/story-lineage.md) 08、[E11.1](tickets/epic-delivery/tickets/story-match.md) 01、E11.2 09–11 · 119de20 | 核验过的研究背景仍绑定原件、版本和组合，未提取到设计决定时不分配语义比较。带明确标记的设计要求仍送审。损坏的引用或来源阻断。最终规则 cross-file-8。 | [15 项](../../logs/local01/verification/3954cc0-fixes/facts-green.log)及[零、一、两份报告的匹配](../../logs/local01/verification/3954cc0-fixes/facts-proof.log) |
| [E07.3](tickets/epic-continuity/tickets/story-reconcile.md) 15–16、20、[E09.1](tickets/epic-evidence/tickets/story-evidence.md) 01–02、05、07 · 2803a97 | 仅对原自动任务复核事件、授权、当前输入、规则、执行器、回执与代次。无关笔记后重试沿用原任务，模拟派工一次。拒绝源稿替换、代次不符、执行器变化、授权过期、未知发送和重复重试。 | [12 项](../../logs/local01/verification/3954cc0-fixes/retry-green.log)及[配对接口对照](../../logs/local01/verification/3954cc0-fixes/retry-proof.log) |

另核对[结构、预算、缓存及不确定回执 4 项](../../logs/local01/verification/3954cc0-fixes/final-guards.log)。各次成功套件按名称去重后共 34 项。[验证记录](../../logs/local01/verification/3954cc0-fixes/verified.json)按实际运行版本登记。研究组第一次组合命令指定了错误的测试类，未将该次当作通过。服务、SQLite 和回执使用隔离项目。提供方比较和派工使用受控适配器。未重跑完整套件、正式服务、真实 Edge、真实模型、H1 或正式导出。

**新 P1 · E11.2 10、13 / DEL-04、AC-15。** [同一 GDD 的三组输入对照](../../logs/local01/verification/3954cc0-fixes/mixed.log)显示，在调查事实后写“本作限定单人离线。”或“本作仅支持离线模式。”，报告虽在树内，预审输入中只有三对，研究行缺失。前置“设计要求：”后恢复到六对。GDD 均含“必须联网双人匹配”。已证实送审输入遗漏，未验证模型误判或误签。应先区分已核实的纯背景与无法确认适用性的材料，后者不能静默退出比较。另有[加粗数字](../../logs/local01/verification/3954cc0-fixes/markup.log)和[标题与约束分行](../../logs/local01/verification/3954cc0-fixes/split.log)两组反例。前者丢失简报人数行，后者可能只提交标题。合并跟踪为一个预审摘录完整性问题。

[七阶段](../../logs/local01/verification/3954cc0-fixes/seven-stage.md)与[纯模型](../../logs/local01/verification/3954cc0-fixes/llm.md)两个独立子会话均复现了研究遗漏。按影响去重共一项 P1，未发现有充分证据的 P0 或其他关键 P2。未新增实施范围。

## 2026-12-14 第二次双审修复回读 · 交付代码 19bb349

依据 [828598f 两次独立审查](../../logs/local01/verification/828598f-independent/index.md)和[逐票映射](../../logs/local01/verification/828598f-independent/source-map.md)，仅回读四项发现涉及的票据。既有 6 个 Epic、17 条 Story 范围不变。各组测试有重叠。

| 票据与保存点 | 修复与核验 | 本机证据 |
|---|---|---|
| E11.2 · 3b07a02 | 预审保留人数别名和有明确约束的模式标题。规则更新为 cross-file-6。三组单人与联网双人反例均进入冲突。字段值缺失时阻断 | [50 项服务测试](../../logs/local01/verification/828598f-fixes/preflight-green.log)及[受控输入与双侧引文](../../logs/local01/verification/828598f-fixes/preflight-samples.log) |
| E07.1、E11.3 · fc5ebcd | 读原文时重验当前会话、组合、成员版本及摘要。观察端可核对冲突引文与排除理由。无关稿、错误摘要、其他会话和失效组合均拒绝 | [网关及轮次](../../logs/local01/verification/828598f-fixes/evidence-unit3.log)、[两条 Edge 路径](../../logs/local01/verification/828598f-fixes/evidence-edge.log)。新读稿用例未提交签认。原共享签认导出回归仅在合成项目运行 |
| E08.1 · 50faa4e | 只讨论仍在设计模式，否定生成时保留草稿并澄清。后续明确建简报不会把这次讨论当成创作输入 | [网页](../../logs/local01/verification/828598f-fixes/intent-web4.log)、[服务](../../logs/local01/verification/828598f-fixes/intent-service4.log)、[Edge](../../logs/local01/workflow-build/checks/8.1-edge-0e5941636e0a4c9c9f55b62d90b46668.json) |
| E08.3、E10.2、E11.1 · 19bb349 | 核对已采纳的叙事访谈回执、原发布组及 GDD，显式准备主输入引用，保留已有文字。人工发送完成原生步骤后，新旧两版均可选入原树，手工草稿不直接入包 | [服务](../../logs/local01/verification/828598f-fixes/narrative-service.log)、[网页](../../logs/local01/verification/828598f-fixes/narrative-web2.log)、[Edge 与交付候选](../../logs/local01/verification/828598f-fixes/narrative-edge3.log) |

平台为本机 Windows、真实 Edge、临时工作区与受控模型。保留失败记录。首次讨论场景暴露后续简报携带讨论内容，已统一筛选。叙事场景先定位到文件更新提示，再修正验证脚本对首轮设计引用位置的读取。按最终通过日志计。没有在实际项目签认、导出或变更公开入口。

## 2026-12-14 修复回读 · 交付代码 268562b

**工程实施仍为 6 个 Epic、17 条 Story。** 以 [66fde91 双审](../../logs/local01/verification/66fde91-independent/index.md) 为起点。两项 P1、一项含两处界面问题的 P2 均有修复与回归。OQ-5 已由用户决定，见 [2953418 的验收合同](acceptance-contract.md)和 [ADR-0035](../../docs/adr/ADR-0035-local01-invited-access.md)。没有新增 Epic。E06、E08 复用原工程证据。下方旧批次保留当时的权限约束，不用于判定新版签认资格。

| 票据 | 修复与反例 | 验证 |
| --- | --- | --- |
| E11.2 · P1 | c9979d9 保留简报的人数、连接方式、列表和表格。缺少可比的有效值不放行。规则升级为 cross-file-5，旧的漏查结论不能直接复用。 | [旧版漏读](../../logs/local01/verification/66fde91-fixes/fields-red.log) · [31 项服务测试](../../logs/local01/verification/66fde91-fixes/final-fields-final.log) · [Edge 双侧引用及人工复查](../../logs/local01/verification/66fde91-fixes/shared-preflight-v2.log) |
| E11.4 · P1 | 原先历史包没有与新版一致的身份检查。812eda8 曾按当时要求只允许原签认人。后续 afc4730 按新决定允许其他有效登录者重导，新旧路径均核实会话。快照中的原签认者不变。会话失效、快照不全均拒绝。 | [旧规则下的差异](../../logs/local01/verification/66fde91-fixes/legacy-unverified.log) · [历史原包与跨登录回归](../../workbench/tests/test_handoff_export.py) · [Edge 与离线读包](../../logs/local01/verification/66fde91-fixes/shared-export.log) |
| E09.1、E10.1、E11.1 · P2 | fefb050 保留当前 GDD 的运行与待答进度。3996fbd 在所选稿内显示核验和定向重试，不展开其他稿、不夺走输入焦点。 | [进度对照](../../logs/local01/verification/66fde91-fixes/progress-red.log) · [选稿及文稿焦点](../../logs/local01/verification/66fde91-fixes/final-root-switch.log) · [重试与刷新零重派](../../logs/local01/verification/66fde91-fixes/final-root-retry.log) · [选稿和重开](../../logs/local01/verification/66fde91-fixes/final-root-delivery.log) |
| E07.1、E11.3、E11.4 · OQ-5 | afc4730 与 e3407a2 允许任何有效登录者主动签认和导出。观察者不接管编辑、选材与预审。268562b 保留内部进度调用，后台查询不返回签认凭据。 | [51 项服务与 CLI](../../logs/local01/verification/66fde91-fixes/login-verified.log) · [6 项兼容与观察核对](../../logs/local01/verification/66fde91-fixes/signed-projection.log) · [Edge 主操作人](../../logs/local01/verification/66fde91-fixes/shared-operator.log) · [双端及并发进场](../../logs/local01/verification/66fde91-fixes/shared-round-v2.log) · [受邀观察者](../../logs/local01/workflow-build/checks/11-shared-edge-c93e2cfb85bf42708afc58ca6ee74648.json) |

**边界与证据。** Edge 158 的临时工作区中，受邀观察者在预审通过后手动勾选，提交一次，重开未重发。分别下载当次与本机先前签认的两版 ZIP，两个文件的 SHA-256 均匹配生成记录，选材和操作人未变。[前端构建](../../logs/local01/verification/66fde91-fixes/shared-build.log)、[33 项组件测试](../../logs/local01/verification/66fde91-fixes/shared-studio.log)与[24 项控制器测试](../../logs/local01/verification/66fde91-fixes/shared-controller.log)通过。各测试组有交集，不相加计数。回环服务在个别页面重开时记录 Windows 10053，测试退出成功且完整回执可读，警告保留。

**复核方法。** [BMAD 票据核对](../../logs/local01/verification/66fde91-fixes/contract-verified.log)检查 status、trace、next 和 104 条 REQ 的唯一归属。按七阶段实施与验收清单回查入口、数据、失败、恢复和证据。复用既有 BMAD Review 及两份独立审查，修复工作不计作一轮新独立评审。旧版确认测试曾替换生产处理器，现仅预置历史材料，经[实际处理器](../../logs/local01/verification/66fde91-fixes/login-legacy.log)确认不能绕过新预审。预审页原先断言按钮禁用数量，现分别验证可进入签认、未同意不能提交、未签不能导出。

**仍待实证。** 本次使用真实浏览器、网关代码、CLI、SQLite 和 ZIP，受邀凭证、材料与模型响应为隔离样本。未重启正式服务，未验证实际公网受邀登录或正式材料，未代签或对外分发。正式启动器全程、真实第二身份、当前模型续接与研究取材、OQ-7 预算和首次真实语义预审均沿用原验收边界。

## 历史批次 · 374ec73

2026-12-14 · 本地 local-01 · 仓库交付点 374ec73ed64baf38bfd3974dfb3622334ec48ed0。产品代码最后变动 49aa854。其后仅两项 Edge 验收脚本和工程票据变化。本报告的第二轮对照固定在同一交付点。

**6 个 Epic、17 条 Story 完成工程实施。** 全部工程票为 done。BMAD tickets 的 status、trace、next 核对通过。各组共 104 条 REQ 均恰有对应票据，三个 OKR 均有覆盖，无未启动、阻塞或依赖冲突。覆盖表示有对应实现与检查。真实身份、额度和正式签认仍不能由这些记录证明。

## 复核方式与结论

复用已安装 BMAD Build 的逐票 Quick、BMAD Review 的 Epic 对抗审阅、边界与验证缺口检查、PO 和结构复盘。另按七阶段外审的实施、验收要求核对真实消费路径、失败表现、变更影响和证据来源。逐票链接到冻结意图、服务与页面代码、验收驱动程序和对应复盘。原始结果见各复盘，未把历史各轮计数累加。

| Epic | 复盘结论 | 审阅与证据范围 |
| --- | --- | --- |
| E06 | 工程通过，保留身份与正式交付项 | b85429a、a42a168 分段共 406 项，目录与来源 Edge 回读。签认态在 E11 追加 |
| E07 | 工程通过，保留真实身份联调 | e474567 服务 161、网页 66。E11 再核观察者进度、恢复与旧页拒写 |
| E08 | 通过 | 598dbee 服务 88、网页 82。E11 再核访谈、预审邀请和分支来源 |
| E09 | 通过 | 8640fa3 服务 209、网页 34。E11 复核有效证据、缺件与支柱建议的不同影响 |
| E10 | 通过 | 169e60d 服务 129、网页 130。E11 再核摘要、进度、流式、引用与下载 |
| E11 | 工程通过，保留本人及正式验收项 | 49aa854 服务 151、网页 43、配对 Edge 四条。另五个跨组脚本通过，含两处针对原验收脚本的修正 |

## 分项回读

每行的数字范围沿用所在 Epic 的 REQ 编号。Edge 链接指向实测方法，结果文件从同组复盘打开。

### [E06 项目成果可追溯](tickets/epic-artifacts/epic-artifacts.md) · [复盘与证据](tickets/epic-artifacts/epic-artifacts-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [6.1 从任一会话找回同名成果](tickets/epic-artifacts/tickets/story-catalog.md) · [计划](tickets/epic-artifacts/tickets/story-catalog-plan.md) | 01–06 | [artifact_catalog.py](../../workbench/artifact_catalog.py)、[artifact_names.py](../../workbench/artifact_names.py)、[artifact_revisions.py](../../workbench/artifact_revisions.py)、[ArtifactCatalog.tsx](../../workbench-ui/src/live/ArtifactCatalog.tsx) · [Edge](../../workbench/tests/artifact_catalog_edge.py) | 摘要跨会话读同一目录，按原件标识和摘要回读。并发修订不覆盖父稿，十个视图一致。 |
| [6.2 核对旧稿、来源与复用记录](tickets/epic-artifacts/tickets/story-lineage.md) · [计划](tickets/epic-artifacts/tickets/story-lineage-plan.md) | 07–11 | [artifact_lineage.py](../../workbench/artifact_lineage.py)、[gds_publications.py](../../workbench/gds_publications.py)、[ArtifactLineage.tsx](../../workbench-ui/src/live/ArtifactLineage.tsx) · [Edge](../../workbench/tests/artifact_lineage_edge.py) | 只接受可核实来源。两稿共用一份简报，只改 A 的复用，B 保持原关系，旧 TXT 字节不变。 |

### [E07 共享工作台可安全续作](tickets/epic-continuity/epic-continuity.md) · [复盘与证据](tickets/epic-continuity/epic-continuity-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [7.1 在共享工作台区分操作和观察](tickets/epic-continuity/tickets/story-operator.md) · [计划](tickets/epic-continuity/tickets/story-operator-plan.md) | 01–08 | [operation_rounds.py](../../workbench/operation_rounds.py)、[operation_access.py](../../workbench/operation_access.py)、[opencode_shared_auth.py](../../workbench/opencode_shared_auth.py)、[Observer.tsx](../../workbench-ui/src/live/Observer.tsx) · [Edge](../../workbench/tests/operation_edge.py) | 一轮一操作人。浏览、掉线与显式结束分别检查，受控双身份越权写入为零。真实登录在 19bcc59，当前双身份仍待联调。 |
| [7.2 重新打开时回到同一个问题](tickets/epic-continuity/tickets/story-resume.md) · [计划](tickets/epic-continuity/tickets/story-resume-plan.md) | 09–14 | [conversation_state.py](../../workbench/conversation_state.py)、[project-chat-view.js](../../workbench/web/project-chat-view.js)、[Studio.tsx](../../workbench-ui/src/live/Studio.tsx) · [Edge](../../workbench/tests/resume_edge.py) | 草稿、进行中的问题、摘要和子页签按项目与主会话回读。显式关闭后保持关闭，重开不派工。 |
| [7.3 停止或重连后核对原操作](tickets/epic-continuity/tickets/story-reconcile.md) · [计划](tickets/epic-continuity/tickets/story-reconcile-plan.md) | 15–20 | [execution_runs.py](../../workbench/execution_runs.py)、[execution_runtime.py](../../workbench/execution_runtime.py)、[opencode_readback.py](../../workbench/opencode_readback.py) · [Edge](../../workbench/tests/reconcile_edge.py) | Edge 与 CLI 比较原操作。未发 0→1，可能已发 1→1，旧回执不覆盖新选择。 |

### [E08 一个入口引导创作](tickets/epic-guidance/epic-guidance.md) · [复盘与证据](tickets/epic-guidance/epic-guidance-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [8.1 从讨论和研究走到可用简报](tickets/epic-guidance/tickets/story-guide.md) · [计划](tickets/epic-guidance/tickets/story-guide-plan.md) | 01–08 | [design_flow.py](../../workbench/design_flow.py)、[guide_inputs.py](../../workbench/guide_inputs.py)、[project-chat-guide.js](../../workbench/web/project-chat-guide.js) · [Edge](../../workbench/tests/guide_edge.py) | 主会话引导简报及研究，讨论挂起后回到提问。两项目，同研究会话六步，检索与回复受控。 |
| [8.2 从选定简报形成并行设计分支](tickets/epic-guidance/tickets/story-design.md) · [计划](tickets/epic-guidance/tickets/story-design-plan.md) | 09–15 | [design_drafts.py](../../workbench/design_drafts.py)、[guide_inputs.py](../../workbench/guide_inputs.py)、[gds_execution_state.py](../../workbench/gds_execution_state.py) · [Edge](../../workbench/tests/guided_design_edge.py) | 简报消歧，按目标稿开启叙事及 UX，旧稿并行仍使用原版本。同一简报两稿，11 份原件。 |
| [8.3 在阶段收尾选择是否追问](tickets/epic-guidance/tickets/story-grill.md) · [计划](tickets/epic-guidance/tickets/story-grill-plan.md) | 16–20 | [guided_grill.py](../../workbench/guided_grill.py)、[interview_rounds.py](../../workbench/interview_rounds.py) · [Edge](../../workbench/tests/guided_grill_edge.py) | 邀请可跳过，采纳才产生新稿。跨项目恢复独立问题，预审前另按组合与轮次判定。 |

### [E09 每版都有可解释的反馈](tickets/epic-evidence/epic-evidence.md) · [复盘与证据](tickets/epic-evidence/epic-evidence-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [9.1 保存设计稿后查看分层与机制证据](tickets/epic-evidence/tickets/story-evidence.md) · [计划](tickets/epic-evidence/tickets/story-evidence-plan.md) | 01–07 | [save_evidence.py](../../workbench/save_evidence.py)、[evidence_runtime.py](../../workbench/evidence_runtime.py)、[evidence_report.py](../../workbench/evidence_report.py)、[Evidence.tsx](../../workbench-ui/src/live/Evidence.tsx) · [Edge](../../workbench/tests/save_evidence_edge.py) | 实际保存才触发分层核验及机制提取。回读不重发，错稿的证据不计入当前版。 |
| [9.2 机制变化后阅读支柱建议](tickets/epic-evidence/tickets/story-pillars.md) · [计划](tickets/epic-evidence/tickets/story-pillars-plan.md) | 08–11 | [pillars.py](../../workbench/pillars.py)、[mechanics_lineage.py](../../workbench/mechanics_lineage.py)、[Evidence.tsx](../../workbench-ui/src/live/Evidence.tsx) · [Edge](../../workbench/tests/pillar_feedback_edge.py) | 机制变动触发支柱评审。实测六类提示、三种决定，未采纳不强制修稿，执行失败不能标为完成。 |

### [E10 在聊天中选材和回读](tickets/epic-studio/epic-studio.md) · [复盘与证据](tickets/epic-studio/epic-studio-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [10.1 在三栏工作台找到并继续流程](tickets/epic-studio/tickets/story-studio.md) · [计划](tickets/epic-studio/tickets/story-studio-plan.md) | 01–09 | [project-list.js](../../workbench/web/project-list.js)、[project-chat-view.js](../../workbench/web/project-chat-view.js)、[conversation_state.py](../../workbench/conversation_state.py)、[Studio.tsx](../../workbench-ui/src/live/Studio.tsx) · [Edge](../../workbench/tests/studio_workflow_edge.py) | 主子输入、进度、流式回复、分支与关闭恢复。联测增加本地预审拒绝时的灰态和有效材料就绪。 |
| [10.2 引用和下载指定产物版本](tickets/epic-studio/tickets/story-mention.md) · [计划](tickets/epic-studio/tickets/story-mention-plan.md) | 10–13 | [artifact_mentions.py](../../workbench/artifact_mentions.py)、[mention_bindings.py](../../workbench/mention_bindings.py)、[ArtifactCatalog.tsx](../../workbench-ui/src/live/ArtifactCatalog.tsx) · [Edge](../../workbench/tests/artifact_mentions_edge.py) | 主子输入可带受限 @，过期版本拒发，四次逐件下载核对。E11 收紧到目标树及所选快照。 |
| [10.3 在授权任务内自动取得公开资料](tickets/epic-studio/tickets/story-materials.md) · [计划](tickets/epic-studio/tickets/story-materials-plan.md) | 14–19 | [material_delegation.py](../../workbench/material_delegation.py)、[material_intent.py](../../workbench/material_intent.py)、[material_fetch.py](../../workbench/material_fetch.py) · [Edge](../../workbench/tests/material_delegation_edge.py) | 仅在适用任务自动取材。受控传输核对读取、留档与拒绝，查证只传选中网址，未经授权不下载。 |

### [E11 从一版设计到一份交付](tickets/epic-delivery/epic-delivery.md) · [复盘与证据](tickets/epic-delivery/epic-delivery-retrospective.md)

| 票据和审阅 | REQ | 代码与验收入口 | 工程核验 |
| --- | --- | --- | --- |
| [11.1 从一版 GDD 匹配可交付组合](tickets/epic-delivery/tickets/story-match.md) · [计划](tickets/epic-delivery/tickets/story-match-plan.md) | 01–07 | [delivery_tree.py](../../workbench/delivery_tree.py)、[delivery_match.py](../../workbench/delivery_match.py)、[delivery_selection.py](../../workbench/delivery_selection.py)、[Delivery.tsx](../../workbench-ui/src/live/Delivery.tsx) · [Edge](../../workbench/tests/delivery_match_edge.py) | 锁根后只列树内候选，验证歧义、缺件、取消选择和关闭摘要。派生稿上游原件仅作来源。 |
| [11.2 低消耗预审并定位冲突](tickets/epic-delivery/tickets/story-preflight.md) · [计划](tickets/epic-delivery/tickets/story-preflight-plan.md) | 08–13 | [delivery_preflight.py](../../workbench/delivery_preflight.py)、[delivery_receipts.py](../../workbench/delivery_receipts.py)、[delivery_semantics.py](../../workbench/delivery_semantics.py)、[Preflight.tsx](../../workbench-ui/src/live/Preflight.tsx) · [Edge](../../workbench/tests/delivery_preflight_edge.py) | 手动预审、访谈、预算、本地阻断、冲突与缓存。受控服务及原回执，首次真实预算仍待确认。 |
| [11.3 登录者亲签所见版本](tickets/epic-delivery/tickets/story-owner.md) · [计划](tickets/epic-delivery/tickets/story-owner-plan.md) | 14–18 | [delivery_owner.py](../../workbench/delivery_owner.py)、[delivery_frozen.py](../../workbench/delivery_frozen.py)、[owner_identity.py](../../workbench/owner_identity.py)、[DeliveryOwner.tsx](../../workbench-ui/src/live/DeliveryOwner.tsx) · [Edge](../../workbench/tests/delivery_owner_edge.py) | 受控身份正反例、回执中断重开、版本变化和幂等。未接入真实所有者映射，未签创作者 H1。 |
| [11.4 独立重读历史签认交付](tickets/epic-delivery/tickets/story-export.md) · [计划](tickets/epic-delivery/tickets/story-export-plan.md) | 19–23 | [delivery_export.py](../../workbench/delivery_export.py)、[delivery_package.py](../../workbench/delivery_package.py)、[handoff_reader.py](../../workbench/handoff_reader.py)、[DeliveryOwner.tsx](../../workbench-ui/src/live/DeliveryOwner.tsx) · [Edge](../../workbench/tests/delivery_export_edge.py) | 仅从指定已签快照生成包。新增未签稿后旧版 ZIP 逐字节相同，离线按清单验证。仅隔离包。 |

## 偏差与未关闭验收

- 62aa2f5 初审保留了派生稿漏原件、过晚发现无法出包、相对链接、原轮次回执、短值漏读、摘要状态及两条交付验证缺口。已在 49aa854 覆盖，另由 424562f、65d36f5 确认早期入口与 E11 共存。当时未发现其余阻断项。66fde91 双审后新增差异及修复见本文开头。重开期间记录过 Windows 10053，原日志保留。没有用首次超时作为通过证据。
- [服务默认设置](../../workbench/service.py#L60)在 374ec73 尚未绑定正式所有者验证器。当时 OQ-5 要由所有者核实本机、受邀端与 CLI 到同一人的可信映射，接入后再完成真实双身份及过期、结束轮次联调。首登、配对和 Windows 账号均不能代替本人证明。该条件已由本次 OQ-5 决定取代。
- OQ-7 在真实材料上首次调用前由创作者确认可用预算。受控响应只验证请求边界、冲突定位、覆盖不足、失败、缓存和手动复查。规则词表不能保证理解任意自然语言。未调用实际预审模型，未使用真实创作内容。
- 真实 H1、正式 ZIP 及独立验收须在上述条件满足后由创作者操作。受控签认和 ZIP 只用于工程核对，摘要校验不提供第三方数字签名。未变更正式服务、外部身份、发布或凭证配置。
- 11.4 的一次放宽来源与项目校验修改及串联测试被自动审批拒绝，未执行。采用 25dc28a 起的严格版本、摘要、项目及任务身份核对，后续派生稿按真实来源补齐，未移除校验。

## 证据的适用范围

Windows Edge、工作台、HTTP、SQLite 与离线读取使用真实入口，项目内容为隔离样本，身份及模型按各报告注明。19bcc59 的 OpenCode 真机登录复用只能说明当时的原生路径。E11 没有重跑真实模型或创建正式回执。既有 E01–E05、上游文档及旧签认按各自验证时点保留。此处不把新版测试追溯记入旧版。
