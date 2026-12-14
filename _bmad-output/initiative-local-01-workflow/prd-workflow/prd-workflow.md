---
title: "Local 01 · 从对话到可签认的游戏设计"
template: prd
version: 1.5.0
intent: create
status: final
created: "2026-12-13"
updated: "2026-12-13"
sources:
  - "local01-workflow-requirements.md"
  - "_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md"
  - "_bmad-output/initiative-local-01/acceptance-contract.md"
  - "_bmad-output/initiative-local-01/studio-v1/prd.md"
  - "docs/adr/ADR-0034-local01-shared-chatgpt.md"
  - "docs/adr/ADR-0035-local01-invited-access.md"
---

# Local 01 · 从对话到可签认的游戏设计

## Table of Contents

- [创作者的困难](#problem-and-users)
- [四条用户路径](#journeys)
- [本轮范围](#scope-and-non-goals)
- [如何判断有用](#okrs)
- [共同约束](#invariants)
- [对象与边界](#shared-nouns-and-seams)
- [能力归属](#capabilities-matrix)
- [六个交付增量](#epic-map)
- [产品选择与风险](#deferred-decisions-and-risks)
- [规划假设](#assumptions)

## Problem and users

创作者在主聊天里提出想法，途中会去研究、追问、换项目，再回来改稿。旧工作台把 14 个步骤和工具放在一起。用户能找回一段聊天，却难以判断该继续哪个问题，或同名材料究竟属于哪版设计。受邀测试者还可能先于创作者登录。

本轮让创作者从同一项目的任一会话找回成果，从一次中断处继续，并且只为一份能独立读取的组合签认。观察者能跟进进展，接收方无需本机环境就能复核交付。

[需求源 v0.2](../../../local01-workflow-requirements.md)（63b2c62）控制本轮增量。[原 PRD](../../initiative-local-01/prd-local-01/prd-local-01.md)、[验收合同](../../initiative-local-01/acceptance-contract.md)和 [Studio v1](../../initiative-local-01/studio-v1/prd.md) 保留未被明确调整的行为。本文供产品、架构和实施人员共同使用，未授予上线、代签或实施权限。

## Journeys

| 用户路径 | 起点、转折和结果 |
| --- | --- |
| **UJ-4 讨论后成稿** | 创作者聊玩法，也可直接复核旧 TXT。正式写新稿时选一份简报（E06），由总路由引导成稿（E08）。有初稿后并行做适用的叙事、视觉交互与自动核验（E09），摘要可定位缺口（E10）。 |
| **UJ-5 暂停再继续** | 简报问题还未回答，创作者切到公开研究，另开普通会话。返回后找回原问题和未发送内容（E07），自行决定是否采用讨论结论（E08）。输入框可同时使用 Skill 和指定成果（E10）。 |
| **UJ-6 多人看一人操作** | 主操作人编辑与预审，掉线不换人（E07）。受邀者和观察者均可在其有效会话核对预审依据并手动签认，选择已签快照导出（E11）。 |
| **UJ-7 从版本到交付** | 创作者在一项目生成两版同名成果（E06）。选 v3 只看 v3 的来源及衍生件（E10、E11），补齐必要证据（E09），手动预审、本人签认。起草 v4 后，接收方仍可独立验证 v3。 |

## Scope and non-goals

| 处理 | 产品边界 |
| --- | --- |
| 保留 | 正式 Windows 启动器、Edge、CLI 续接、在线流式聊天和分支。保留 [ChatGPT 登录复用](../../../docs/adr/ADR-0034-local01-shared-chatgpt.md)、既有 Codex 路径、七项 GDS 白名单及原稿原件。 |
| 改变 | 普通聊天无标签。简报必做，初稿后可并行。默认显示简报、GDD、机制、视觉交互、预审、H1、导出七项，叙事按需插入。公开研究、讨论、访谈随时切换。分层核验与支柱评审进摘要。 |
| 增加 | 项目成果目录、按阶段引用、操作权与只读观察、可恢复的工作流、按版本自动反馈、手动预审中的限量语义检查、交付树。 |
| 取代 | 从原 E05 的签认条件移除逐条处理支柱意见的要求。保留支柱评审过程。编辑和预审由一人操作，所有登录者均可亲签并导出。手动外部获取改为任务内受控委派。实施前更新[邀请决策](../../../docs/adr/ADR-0035-local01-invited-access.md)的相关条款。 |
| 排除 | 不建设多租户、掉线接管、外部配额平台或新全局技能。不执行游戏 PRD 生产迁移、H2、Local 04 服务、跨仓写入、部署和延长公网开放。旧稿和历史签认不重写。 |

## OKRs

下表是规划分档。尚无本轮运行基数。全部适用的验收场景与共同约束独立成立，分档不能抵消失败。

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

反向检查分别是恢复新增模型调用为零、候选跨树误入为零、无资格签认新增记录为零。拒绝一切操作不能算成功，每项均须有正向结果。

## Invariants

继承[原有十项约束](../../initiative-local-01/prd-local-01/prd-local-01.md#invariants)。主会话可以引导和解释，只有服务端能执行有副作用的操作。

- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-13 — 单人操作.** IF an observer requests a change outside explicit H1 or delivery export, THEN the service shall reject that change.
- **INV-14 — 本人签认.** IF a live session, matching reviewed combination or explicit consent is missing, THEN the service shall reject H1.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-16 — 反馈单向.** The workbench shall keep pillar advice separate from mandatory design corrections.
- **INV-17 — 手动交付.** The service shall require an explicit user action for each delivery transition.
- **INV-18 — 受限委派.** The service shall enforce the existing project and material restrictions on every delegated action.

## Shared nouns and seams

| 共同对象 | 状态与责任方 |
| --- | --- |
| 操作轮次 | 工作区服务记录唯一操作人及有效、暂离、明确结束。邀请系统证明身份，登录先后不改变所有者。 |
| 主会话与工作流实例 | 主会话保存当前选择，实例独立保存所用来源、子会话、待答点及已完成动作。OpenCode 负责原生会话。 |
| 产物版本 | 项目保存候选、已采用和历史版本。名称供人阅读，版本 ID 负责区分，同一来源可复用。 |
| 设计树 | 一份 GDD 为根，来源仅显示已用版本，派生组按根筛选。全项目目录保留所有成果。 |
| 检查证据 | 核验方记录适用性、出处、结论及失效原因。待核对、失败和不适用可区分。 |
| 预审组合 | 服务冻结选材与有效证据的对应关系。变更后需重新核对。 |
| H1 快照 | 创作者确认过的决定和成员原件。导出器只读快照，接收方凭包独立复核。 |

## Capabilities Matrix

| ID | Capability | Owning Epics | OKRs Moved |
| --- | --- | --- | --- |
| CAP-6 | 项目成果与来源 | E06 | OKR-4、OKR-5 |
| CAP-7 | 单人操作与中断恢复 | E07 | OKR-4、OKR-6 |
| CAP-8 | 从想法到可用设计 | E08 | OKR-4、OKR-5 |
| CAP-9 | 自动核验与可取舍建议 | E09 | OKR-4、OKR-5、OKR-6 |
| CAP-10 | 聊天引用和项目摘要 | E10 | OKR-4、OKR-5、OKR-6 |
| CAP-11 | 选材、预审与历史交付 | E11 | OKR-5、OKR-6 |

## Epic map

### E06 项目成果可追溯

CAP-6，OKR-4、OKR-5。先做本项，后续的续答与交付都需要稳定输入。跨会话能找回同名成果、明确更新目标、解释复用关系。详见 ART-01 至 ART-04。

### E07 共享工作台可安全续作

CAP-7，OKR-4、OKR-6。用 E06 的版本恢复原任务。观察者可浏览，不能派工或接管。入口重开后能区分未发、可能已发和已完成。详见 ACCESS-01 至 ACCESS-03、STATE-01 至 STATE-04。

### E08 一个入口引导创作

CAP-8，OKR-4、OKR-5。依赖 E06、E07。按 FLOW-01 至 FLOW-03、ROUTE-01 至 ROUTE-04 支持选简报、原生 GDS 成稿、讨论、研究及可跳过的访谈。优先一个总路由，不改原生技能。

### E09 每版都有可解释的反馈

CAP-9，OKR-4 至 OKR-6。依赖 E06 的持久成果。按 CHECK-01 至 CHECK-03 在保存后核验、提取机制、评审支柱。重放不重复执行，建议不改稿。

### E10 在聊天中选材和回读

CAP-10，OKR-4 至 OKR-6。汇合 E06 至 E09。按 UI-01 至 UI-04、ART-05、ART-06、ACCESS-04 调整三栏、引用、下载与受限公开资料。首开摘要，主动关闭后不抢焦点。仅授权任务确需时由 AI 判断获取，聊天可核查来源与成败。粘贴链接不直接触发获取。

### E11 从一版设计到一份交付

CAP-11，OKR-5、OKR-6。汇合 E06 至 E10。按 DEL-01 至 DEL-06 匹配树、验证所选证据、预审后由已登录用户明确签认。GDD 已具备两项证据时未选的 UX 缺件不阻断，选定后须同版同组齐全。v4 草稿不改变 v3 原件。

## Deferred decisions and risks

| ID | 仍需验证的取舍 | 负责人及最迟时点 |
| --- | --- | --- |
| OQ-5 | 用户已决定所有有效登录者都可手动签认和导出，项目无额外身份限制。见[交付合同](../acceptance-contract.md)。 | 2026-12-14 · E07、E11 |
| OQ-6 | 各阶段的可引用清单、旧件关联办法和观察者单件下载范围 | E06、E10，启用引用前 |
| OQ-7 | 少量语义额度的上限、缓存和待核实出口 | E11，首次真实预审前 |
| OQ-8 | 支柱任务失败时如何收尾，防止把失败当成功或形成自动循环 | E09、E11，启用预审前 |
| OQ-9 | 旧游戏 PRD 直达入口保留多久 | E08，与 Local 02 正式交接前 |

## Assumptions

分档和六组排期为规划建议。文档定稿表示可派生规格，不代表交付通过或人工批准。选材、角色、缓存和失败处理的保守默认值由 SPEC 单列，涉及授权的变化须经原决策流程。需求源第 11 节的五项不视为已经签认。首个可展示切片是 E06 的同名版本回读，不能据此取消其余范围。
