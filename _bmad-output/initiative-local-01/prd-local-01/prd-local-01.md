---
title: "Local 01 本地 GDD 工作台"
template: prd
version: 1.5.0
intent: create
status: final
created: "2026-12-09"
updated: "2026-12-09"
sources:
  - "local-01-design-prd-v0.1.md (revision 8)"
---

# Local 01 本地 GDD 工作台

## Table of Contents

- [Problem and users](#problem-and-users)
- [Journeys](#journeys)
- [Scope and non-goals](#scope-and-non-goals)
- [OKRs](#okrs)
- [Invariants](#invariants)
- [Shared nouns and seams](#shared-nouns-and-seams)
- [Capabilities Matrix](#capabilities-matrix)
- [Epic map](#epic-map)
- [Deferred decisions and risks](#deferred-decisions-and-risks)

## Problem and users

Windows 上的一人或小团队游戏创作者需要把一句创意或既有 GDD 整理成可复核、可恢复、可独立交付的设计组合。浏览器是默认入口，CLI 接续同一项目。创作者对所见组合完成人工签认（H1）后，接收方可独立读取交付文件。

模板提供原型输入、语义检查和持久运行的参考实现。工作台新增多项目状态、独立执行和 H1 交付。工程基线见 [godotgame 8cc6098](https://github.com/skyoxu/godotgame/tree/8cc609834f389f2356542fb8d83bf5f9368c6235)。

来源为资料库原稿第 8 版完整 625 行，§4 定义真实验收，§6.3.1 定义论文能力复用与证据。

## Journeys

- **UJ-1 完整稿直接复核**。创作者启动工作台，扫描或新建项目，导入中文 TXT。工作台保留原文，直接复核 GDD，提取规则、审阅支柱、检查适用层。创作者修复阻断并签认所见版本，接收方独立读取交付。见 E01、E02、E03、E05。
- **UJ-2 由创意逐步形成 GDD**。创作者在网页输入创意，通过可用执行器整理简报、写稿和局部修订。研究、叙事与深入追问有各自的启动条件。创作者关闭标签页后可从同一项目续作。见 E01 至 E04。
- **UJ-3 审阅和继续下一版**。创作者退回明确条目，查看差异与受影响的检查，确认所见修订。新草稿不影响上次确认的导出，工作台重启后恢复待审或草稿状态。见 E01、E03 至 E05。

## Scope and non-goals

- 本轮包括 Windows 双击、网页和本机 CLI、项目扫描与 TXT、两种真实执行器、七项 GDS、论文能力、选项与恢复、完整人审和独立导出。
- 首个验收切片使用完整 TXT，对照一个共享参数冲突，检查定位、复查、签认和导出。后续走一句创意与可选访谈路径。
- Local 02 拥有工程 ADR、正式 Requirement、Capability、MVG Flow、H2 和试玩计划。Local 01 提供原文及确认记录。跨仓正式契约由 Local 02 后续规划。
- 首版限相同设备和工作区。跨设备同步、Paseo/Orca 编排、CopilotKit Intelligence，以及额外 GDS 角色或技术生产入口不纳入工作台。
- 产品规格 §5.1 内的全权限示例受本次委托的安全边界约束。受控的项目任务可以后台执行，执行器权限不得高于现有系统与宿主许可。失败应可见。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| OKR-1 | 创作者可从真实入口取得交付 | 双击、完整 TXT 复核及所见版本签认后，独立读取方能读出交付 | §4 所有适用项目经原生操作验证，含两种执行器及 CLI 接续 | 同一设备隔离出的第二个工作区可独立复现关键验收 | Windows 浏览器、CLI、底层日志、独立读取器逐场景查证 | E01–E05 |
| OKR-2 | 状态、证据和人的决定一致 | 版本、项目、任务与 H1 互不串写 | §4 中断前、落盘后和未知归属三条路径均正确，重复操作只产生一个结果 | 已验证的故障矩阵覆盖可用两种执行器 | 核对项目数据、操作记录和实际消耗结果 | E01–E05 |
| OKR-3 | 设计问题可定位并复核 | G1–G4 均对有针对性的坏样本给出处 | §6.3.1 的转盘、组合结算与中文跨段样本均通过原生入口核对 | 同一组样本可独立复跑且与界面公开证据一致 | 对照原 GDD、出处、判定路径、算例及修订 | E03–E05 |

三个 Good 级目标来自原稿，Passable 和 Excellent 为 BMAD 规划分带，不形成独立放行或 H1 条件。

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-2 — Human confirmation.** The service shall require explicit creator confirmation of the current eligible reviewed revision for H1.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-7 — GDS capability boundary.** The service shall limit installation, discovery and direct or indirect invocation to the seven GDS workflows in appendix A.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-9 — Immutable handoff.** The service shall export the original contents and decision for the requested confirmed snapshot.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.

H1 的资格由完整组合、当前适用层通过和核心阻断归零共同决定。提交时以原子方式核对所见审阅材料，失效则显示差异并返回人审。预览、全绿、跳过、访谈结束和单项采纳均不产生 H1。G1 总适用，其余层须记录不适用理由。

## Shared nouns and seams

| 名称 | 含义及所有者 |
| --- | --- |
| Project | 根目录下一项目。工作台持有配置、素材、决定、状态和回执 |
| Revision | 项目中可定位的 GDD 候选或待审内容。工作台保存正文和来源 |
| Operation | 同一请求的稳定标识。工作台记录执行计划、结果、恢复与去重 |
| Executor session | 选定执行器持有原生会话。工作台记录项目、角色和任务映射 |
| Evidence | 含原段与修订的层或支柱结论。原始执行明细另由执行记录持有 |
| Interview | 由工作台归档的项目范围、轮次、稳定问题、答案与余额 |
| H1 snapshot | 工作台保存创作者实际看过并确认的具体内容和决定。独立接收方持交付文件可读 |

| 外部接口 | 流转内容 |
| --- | --- |
| OpenBot MIT 网页源码 | 复用侧栏、对话时间线、输入框与卡片，接本地工作台 API |
| OpenCode 默认与 Codex CLI 备选 | 独立会话、运行状态或 JSON 事件、候选内容 |
| 原生 GDS 与 grill-me | 固定工作流资源、适用配置、原生文稿和需要人的问题 |
| 论文、开源参考 | A2Z 规则方法和样本，LangExtract 出处定位，文档、跨 GDD 检查和 SPINE 规则 |
| 外部创作宿主 | 共用项目操作，可单次调用机制提取、四层校验或支柱审阅 |
| Local 02 或独立接收方 | 人的决定、设计组合、出处、延期事项。Local 02 负责 ADR 加载和 H2 |

## Capabilities Matrix

| ID | Capability | Owning Epics | OKRs Moved |
| --- | --- | --- | --- |
| CAP-1 | Windows 工作台、同源项目与素材 | E01 | OKR-1, OKR-2 |
| CAP-2 | 可接续的 GDS 创作执行 | E02 | OKR-1, OKR-2 |
| CAP-3 | 有出处的机制、支柱与四层证据 | E03 | OKR-1, OKR-3 |
| CAP-4 | 可选创作、访谈和持久任务恢复 | E04 | OKR-1, OKR-2, OKR-3 |
| CAP-5 | 所见版本人审与独立交付 | E05 | OKR-1, OKR-2, OKR-3 |

## Epic map

### E01 本地工作区

CAP-1，OKR-1、OKR-2。Windows 双击复用后台回环服务，网页与 CLI 新建、扫描、切换、初始化或恢复项目，接收聊天和纯文本。先做 E01，后续都需要同一项目与修订身份。

### E02 创作执行

CAP-2，OKR-1、OKR-2。以默认 OpenCode 和可选 Codex 分别验证一条流式工作。七项 GDS 的三个直调及四个适配入口保留原生资料和产物，完整稿可直接复核。依赖 E01。

### E03 设计审阅

CAP-3，OKR-1、OKR-3。使用 §6.3.1 的三项方法，从当前中文稿提取规则，审查 SPINE 和适用的 G1–G4，显示相同修订的证据及 DBT／RT／LED。依赖 E01，候选来源使用 E02。

### E04 可选创作与恢复

CAP-4，OKR-1、OKR-2、OKR-3。研究、叙事、深入追问支持各自的长期选择，后台进度可续接。核对落盘不明的任务，不能确认归属时暂停该步。原会话历史不可读时显示缺口，保留旧引用并用当前项目记忆新开会话。依赖 E01–E03。

### E05 人审与交付

CAP-5，OKR-1、OKR-2、OKR-3。创作者审阅完整组合和差异，退回或确认实际所见修订。独立接收方读出 v3，即使项目有 v4 草稿。依赖 E01、E03，跨重启验收联动 E04。

## Deferred decisions and risks

| 项目 | 责任 | 验证时点或条件 |
| --- | --- | --- |
| OQ-1 运行配置、持久化、信任边界与进程调度 | 工作台架构及各实现 Story | 架构阶段固定跨 Epic 约定，Build 核对实际工具权限与本地入口 |
| OQ-2 真实模型配置 | 当前工作区的模型配置方 | 两种执行器各自走真实入口验收时，H1 责任见 INV-2 |
| OQ-3 下游对接 | Local 02 责任方 | 接入时验证 ADR 加载、缺失诊断和 H2。Local 01 先验证独立读取 |
| OQ-4 可选 TypeScript Runtime 与 Z3 | E01、E03 的实现 | 所选组件依赖 AG-UI 或普通断言不足以表达约束时评估 |
