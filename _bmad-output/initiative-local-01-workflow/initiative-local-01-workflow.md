---
type: initiative
title: "Local 01 · 可恢复的创作与交付"
okrs: ["OKR-4", "OKR-5", "OKR-6"]
sources: ["local01-workflow-requirements.md", "_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md", "_bmad-output/initiative-local-01/prd-local-01/prd-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
companions: ["_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md", "_bmad-output/initiative-local-01-workflow/acceptance-contract.md", "_bmad-output/initiative-local-01-workflow/DESIGN.md", "_bmad-output/initiative-local-01-workflow/EXPERIENCE.md", "_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
risk: high
---

# Local 01 · 可恢复的创作与交付 SPEC

## Description

创作者在多个项目和主会话中往返。系统以工作流实例保存待答进度，以产物版本保存成果，以已签认快照保存交付。三者的身份不可互换。

## Outcome

创作者能回到原问题，选中一版完整设计并确认本人所见的材料。观察者可手动签认和导出，接收方无需工作台即可复核交付。

## OKRs

下表是规划分档。尚无本轮运行基数。全部适用的验收场景与共同约束独立成立，分档不能抵消失败。

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

反向检查分别是恢复新增模型调用为零、候选跨树误入为零、无资格签认新增记录为零。拒绝一切操作不能算成功，每项均须有正向结果。

## Capabilities

| ID | Capability | Owning Epics | OKRs Moved |
| --- | --- | --- | --- |
| CAP-6 | 项目成果与来源 | E06 | OKR-4、OKR-5 |
| CAP-7 | 单人操作与中断恢复 | E07 | OKR-4、OKR-6 |
| CAP-8 | 从想法到可用设计 | E08 | OKR-4、OKR-5 |
| CAP-9 | 自动核验与可取舍建议 | E09 | OKR-4、OKR-5、OKR-6 |
| CAP-10 | 聊天引用和项目摘要 | E10 | OKR-4、OKR-5、OKR-6 |
| CAP-11 | 选材、预审与历史交付 | E11 | OKR-5、OKR-6 |
| E06 | 项目成果可追溯 | E06 | OKR-4、OKR-5 |
| E07 | 共享工作台可安全续作 | E07 | OKR-4、OKR-6 |
| E08 | 一个入口引导创作 | E08 | OKR-4、OKR-5 |
| E09 | 每版都有可解释的反馈 | E09 | OKR-4、OKR-5、OKR-6 |
| E10 | 在聊天中选材和回读 | E10 | OKR-4、OKR-5、OKR-6 |
| E11 | 从一版设计到一份交付 | E11 | OKR-5、OKR-6 |

每项能力的输入、失败分支、成功判据及原始编号在[验收合同](acceptance-contract.md)中展开。改稿不改变已启动任务的来源，旧结果回到原任务。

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
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-13 — 单人操作.** IF an observer requests a change outside explicit H1 or delivery export, THEN the service shall reject that change.
- **INV-14 — 本人签认.** IF a live session, matching reviewed combination or explicit consent is missing, THEN the service shall reject H1.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-16 — 反馈单向.** The workbench shall keep pillar advice separate from mandatory design corrections.
- **INV-17 — 手动交付.** The service shall require an explicit user action for each delivery transition.
- **INV-18 — 受限委派.** The service shall enforce the existing project and material restrictions on every delegated action.

## Done when

- OKR-4 续作。跨项目、空草稿、研究和服务重连均回到正确问题。比较恢复前后的任务与调用，新增派工为零。
- OKR-5 选材。两版同名材料、旧件复用、缺失配对与错误来源均能区分。只给目标树里的有效材料签认资格。
- OKR-6 亲签。按 [OQ-5](acceptance-contract.md) 验证本机、受邀及观察用户均可亲签所见版本。无有效登录、缺少同意、转用他人会话凭据或组合过期时均无新增 H1。独立读者能重读旧版。
- 每项能力以合同中对应的正反例为准。代码检查、合成样本、真实 Edge、真人确认分别列证，未执行项不能记成通过。

## Boundaries

- E06 负责项目材料与版本，E07 使用既有配对、邀请与原生登录。凭据配置和邀请服务的部署归宿主。
- E08 只调现有 GDS 和访谈适配器，E09 保留核验与机制证据。游戏 PRD 后续归 Local 02。没有 H2 或跨仓写入。
- E10 复用 Studio、项目控制器与资料服务。E11 交付给独立读取方。单件下载不得冒充正式出包。
- 受邀访问不增加开放时长，网页不取得自由文件系统、物理删除或 GitHub 操作权限。

## References

- 需求源 — [v0.2 第 2 至 11 节](../../local01-workflow-requirements.md)，原始行为与 AC-01 至 AC-23。
- 产品合同 — [增量 PRD](prd-workflow/prd-workflow.md)，能力、分档、边界、五项取舍。
- 继承 — [原有约束](../initiative-local-01/prd-local-01/prd-local-01.md#invariants)及[原合同](../initiative-local-01/acceptance-contract.md)，有明确变更的条款以增量合同为准。
- 规范性配套 — [验收与适用范围](acceptance-contract.md)、[工作台界面](DESIGN.md)、[交互与异常路径](EXPERIENCE.md)。后二者描述工作台本身，不能作为游戏项目的 UX 证据。
- 架构约束 — [架构主干](arch-spine-workflow/arch-spine-workflow.md)，AD-6 至 AD-12 适用于六个 Epic。

## Notes

- Decision: 2026-12-13 依据 v0.2 的六组切片，先取得版本身份，再恢复和引导，自动反馈可在版本基础上开展，最后汇合到交付。这里只规划，不开始 Build。
- Decision: v0.2 的支柱软评审、邀请观察模式和本人签认取代旧合同相冲突部分。其他原有守卫继续生效。
- Assumption: 合同给出五项保守工作假设及责任人。它们不代表创作者签字，不得借此扩大权限。
- Decision: 2026-12-13 架构复核后采用 AD-6 至 AD-12。将操作轮次与签认身份分离，证据随输入失效，预审缓存与签认快照分开。
