---
type: epic
status: done
title: "E10 在聊天中选材和回读"
parent: initiative-local-01-workflow
covers: ["CAP-10","E10"]
okrs: ["OKR-4","OKR-5","OKR-6"]
invariants: ["INV-1","INV-3","INV-4","INV-6","INV-10","INV-11","INV-12","INV-13","INV-15","INV-18"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: ["epic-artifacts","epic-continuity","epic-guidance","epic-evidence"]
refined: true
risk: high
---

# E10 在聊天中选材和回读

## Description

在正式三栏工作台读回任务进度和核验，使用当前 Skill 引用、查证或下载已保存成果。为交付提供摘要入口及已核实版本和来源的只读视图。

## Outcome

创作者可以在当前会话里查看进度、引用合适的成果和核对来源。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-13 — 单人操作.** IF an observer requests a change outside explicit H1 or delivery export, THEN the service shall reject that change.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-18 — 受限委派.** The service shall enforce the existing project and material restrictions on every delegated action.

## Requirements

- **E10-REQ-01 — 会话入口.** WHEN starting chat without a project, the workbench shall offer visible projects or creation when none exist.
- **E10-REQ-02 — 进度.** WHEN the active GDD changes, the navigation panel shall display the ordered stages and completion states for that version.
- **E10-REQ-03 — 布局.** WHEN the operator opens a conversation for the first time, Studio shall show the summary beside navigation and main chat.
- **E10-REQ-04 — 分支.** WHEN the operator forks a reply, the service shall copy only main conversation context through that reply.
- **E10-REQ-05 — 流式答复.** WHEN a child response begins, Studio shall stream it into the originating conversation.
- **E10-REQ-06 — 可操作.** WHILE a task is pending, Studio shall keep each operator composer editable.
- **E10-REQ-07 — 关闭.** WHEN the operator closes a child view, Studio shall return to the summary without cancelling that task.
- **E10-REQ-08 — 上传.** IF a selected attachment is not TXT, THEN the workbench shall reject it in either composer.
- **E10-REQ-09 (OKR-4) — 视图计量.** WHEN a child task stops, the verifier shall compare task states across both panels.
- **E10-REQ-10 — 引用.** WHEN typing @ in either composer, the workbench shall offer searchable versions permitted for the current stage.
- **E10-REQ-11 — 发送前校验.** IF a reference fails scope or content validation, THEN the service shall reject submission while preserving the draft.
- **E10-REQ-12 — 单件.** WHEN an operator requests a published artifact, the service shall return that exact version independently of H1.
- **E10-REQ-13 (OKR-5) — 下载计量.** WHEN a single download completes, the verifier shall compare its digest with the selected version.
- **E10-REQ-14 — 授权获取.** WHEN an authorized task needs public facts, the assistant shall delegate retrieval through the restricted material service.
- **E10-REQ-15 — 区分保存.** WHEN a task only needs to read content, the material service shall return the result without saving a project file.
- **E10-REQ-16 — 按需留档.** WHEN an authorized task requires retention, the service shall identify the saved project file and its source in chat.
- **E10-REQ-17 — 禁止强制.** IF a user only supplies a link or download instruction, THEN the service shall perform no retrieval.
- **E10-REQ-18 — 拒绝与失败.** IF retrieval fails, THEN the assistant shall explain the failure without claiming access or retention.
- **E10-REQ-19 (OKR-6) — 权限计量.** WHEN a restricted source is requested, the verifier shall count unauthorized retrievals and persisted files.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 10.1 | 在三栏工作台找到并继续流程 | E10-REQ-01、E10-REQ-02、E10-REQ-03、E10-REQ-04、E10-REQ-05、E10-REQ-06、E10-REQ-07、E10-REQ-08、E10-REQ-09 | INV-1、INV-3、INV-4、INV-12、INV-13 | OKR-4、OKR-6 | UI-01 UI-02 UI-03 UI-04 FLOW-01 STATE-03 · AC-08 AC-09 AC-18 |
| 10.2 | 引用和下载指定产物版本 | E10-REQ-10、E10-REQ-11、E10-REQ-12、E10-REQ-13 | INV-1、INV-4、INV-6、INV-11、INV-13、INV-15 | OKR-4、OKR-5 | ART-05 ART-06 UI-02 ART-04 · AC-02 AC-06 AC-07 AC-12 |
| 10.3 | 在授权任务内自动取得公开资料 | E10-REQ-14、E10-REQ-15、E10-REQ-16、E10-REQ-17、E10-REQ-18、E10-REQ-19 | INV-1、INV-4、INV-6、INV-10、INV-13、INV-18 | OKR-4、OKR-6 | ACCESS-04 UI-04 · AC-12 AC-22 |

## Done when

- 10.1　保留主会话并操作右侧摘要和子标签，在左侧看到对应设计版本的进度。
- 10.2　从项目摘要下载指定版本，在主子输入框用 @ 与当前 Skill 共同选材。
- 10.3　让需要公开资料的任务自行委派受控获取，区分读取、保存与项目已有成果下载。
- 对应 OKR-4、OKR-5、OKR-6 的本组贡献达到 Good。通过正式 Edge 核对项目、分支、停止目标、单件摘要和资料出处。观察无写入。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

只传递已核实内容。公开访问须由获准任务委派。聊天引用不变更交付组合，单件下载不生成正式包。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-10、E10。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-6、AD-7、AD-8、AD-9、AD-11。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- Decision: 2026-12-14 按用户授权和[工程复盘](epic-studio-retrospective.md)关闭本组工程票据。19 项已追踪，复核 169e60d 的四组 Edge、129 项服务和 130 项网页测试。正式交付组合由 E11 接续。

- Decision: 2026-12-13 旧页面的手动资料入口和固定 14 项与目标冲突。按 v0.2 同时改正式入口及服务限制。
- Decision: 2026-12-13 10.1。使用 7.3 任务状态、8.3 阶段退出和 9.2 反馈验证三栏与进度。交付控件先显示未就绪。
- Decision: 2026-12-13 10.2。在 10.1 的两类输入框和 6.2 可信来源上提供引用及下载。给后续交付提供只读版本视图。
- Decision: 2026-12-13 10.3。以 10.2 的来源回显和 8.1 的授权任务核验公开资料，保持单件下载独立。提供可复查的资料记录。
- Assumption: OQ-6 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
