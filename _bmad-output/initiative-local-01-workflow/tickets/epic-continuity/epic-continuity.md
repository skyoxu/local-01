---
type: epic
status: done
title: "E07 共享工作台可安全续作"
parent: initiative-local-01-workflow
covers: ["CAP-7","E07"]
okrs: ["OKR-4","OKR-6"]
invariants: ["INV-1","INV-2","INV-3","INV-4","INV-6","INV-8","INV-10","INV-11","INV-12","INV-13","INV-14"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: ["epic-artifacts"]
refined: true
risk: high
---

# E07 共享工作台可安全续作

## Description

以可核实的项目成果验证单人操作，主操作人重新连接后找回待答问题和原任务。设计路由、后台核验、工作台及签认复用同一轮次、派工与回执，现有 H1 入口也拒绝无资格者。

## Outcome

主操作人可恢复原任务，其他参与者只能浏览，掉线不转权。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-2 — Human confirmation.** The service shall require explicit creator confirmation of the current eligible reviewed revision for H1.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-4 — Private execution detail.** The service shall construct main-agent requests and history from validated design records without raw or repeated execution detail.
- **INV-6 — Bounded permissions.** The service shall operate within existing system and host security controls.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-10 — Delegation-only assistant.** The service shall give the main assistant only the ability to delegate.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-13 — 单人操作.** IF an observer requests a change outside explicit H1 or delivery export, THEN the service shall reject that change.
- **INV-14 — 本人签认.** IF a live session, matching reviewed combination or explicit consent is missing, THEN the service shall reject H1.

## Requirements

- **E07-REQ-01 — 单一轮次.** WHEN the first authenticated participant enters a new round, the service shall reserve operation rights for that identity.
- **E07-REQ-02 — 只读浏览.** WHILE an observer browses, the service shall expose published progress without changing shared state.
- **E07-REQ-03 — 轮次交接.** WHEN the authenticated operator explicitly ends the round, the service shall open the next round for a new login.
- **E07-REQ-04 — 拒绝转权.** IF the operator disconnects or expires, THEN the service shall preserve that reservation until explicit authenticated release.
- **E07-REQ-05 — 写入检查.** IF an observer requests editing, selection, preflight or dispatch, THEN the service shall reject it.
- **E07-REQ-06 — 拒绝代签.** IF the caller has no valid signed-in session, THEN every H1 entrance shall refuse confirmation.
- **E07-REQ-07 — 登录复用.** WHEN an authorized project task starts, OpenCode shall reuse the workspace login within that task’s isolated session.
- **E07-REQ-08 (OKR-6) — 身份计量.** WHEN two identities enter concurrently, the verifier shall count operators and unauthorized writes across both entrances.
- **E07-REQ-09 — 独立状态.** WHEN an operator changes views, the service shall preserve the active skill and panel selection per project and main conversation.
- **E07-REQ-10 — 恢复草稿.** WHEN a composer reopens, the workbench shall restore its text and references independently of panel visibility.
- **E07-REQ-11 — 恢复实例.** WHEN reconnecting after restart, the workbench shall display the recorded checkpoint without new dispatch.
- **E07-REQ-12 — 显式关闭.** WHEN the operator explicitly closes a skill, the workbench shall remember that choice independently of draft text.
- **E07-REQ-13 — 失效.** IF an original session is unavailable, THEN the workbench shall identify it as unavailable before offering a replacement.
- **E07-REQ-14 (OKR-4) — 恢复计量.** WHEN recovery ends, the verifier shall compare checkpoint identity and model request counts against the prior session.
- **E07-REQ-15 — 未发重试.** WHEN the operator retries a confirmed unsent operation, the service shall reuse its original identity.
- **E07-REQ-16 — 未知先查.** IF dispatch remains uncertain, THEN the service shall reconcile the original receipt before permitting another dispatch.
- **E07-REQ-17 — 完成回读.** WHEN an operation completes late, the service shall attach its result to the original task and revision.
- **E07-REQ-18 — 身份冲突.** IF the native scope differs from its recorded binding, THEN the service shall reject continuation.
- **E07-REQ-19 — 按需回读.** WHEN asked about a child task, the main assistant shall receive only verified results relevant to that question.
- **E07-REQ-20 (OKR-4) — 回执计量.** WHEN an operator stops a task, the verifier shall compare dispatch counts and receipt identities for that task.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 7.1 | 在共享工作台区分操作和观察 | E07-REQ-01、E07-REQ-02、E07-REQ-03、E07-REQ-04、E07-REQ-05、E07-REQ-06、E07-REQ-07、E07-REQ-08 | INV-1、INV-2、INV-6、INV-13、INV-14 | OKR-6 | ACCESS-01 ACCESS-02 ACCESS-03 · AC-11 AC-19 AC-21 |
| 7.2 | 重新打开时回到同一个问题 | E07-REQ-09、E07-REQ-10、E07-REQ-11、E07-REQ-12、E07-REQ-13、E07-REQ-14 | INV-1、INV-3、INV-8、INV-11、INV-12、INV-13 | OKR-4 | STATE-01 STATE-02 STATE-03 · AC-04 AC-08 |
| 7.3 | 停止或重连后核对原操作 | E07-REQ-15、E07-REQ-16、E07-REQ-17、E07-REQ-18、E07-REQ-19、E07-REQ-20 | INV-1、INV-3、INV-4、INV-8、INV-10、INV-12、INV-13 | OKR-4、OKR-6 | STATE-04 ACCESS-03 · AC-09 AC-19 |

## Done when

- 7.1　由本人准备两个已授权身份，核对同一工作区的轮次、观察限制与登录复用。
- 7.2　保存待答步骤和独立界面状态。在研究、普通会话和项目间往返后继续原步骤。
- 7.3　在聊天和研究中按任务找回原生回复，区分停止时未发与可能已发。
- 对应 OKR-4、OKR-6 的本组贡献达到 Good。同机与授权测试身份比较写入数、调用数和原回执。重连无新增调用，无资格确认无记录。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

本机与受邀端共享工作区。禁止接管、扩展邀请期限或复制登录信息。已存在的 H1 写入口先统一拒绝无资格者，组合与本人正向确认归 E11。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-7、E07。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-7、AD-8。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- 2026-12-14 · OQ-5 后续决定见[验收合同](../../acceptance-contract.md)。签认和导出面向全部有效登录。下列旧结论按原验证时间保留。

- Decision: 2026-12-13 用户确认按联合复盘和独立核验结果关闭工程票据。三条 Story 的 20 项需求已完成工程核对，7.1 受控身份已验证，正式双身份联调仍待本人核实，后续事项见[复盘](epic-continuity-retrospective.md)。未进行真实创作者签认或发布。

- Decision: 2026-12-13 现有共享访问与单操作人有差异。实施先更新 ADR-0035 的应用权限约定，再调整入口与服务守卫。
- Decision: 2026-12-13 7.1。使用 6.2 已登记的同源文件核对观察权限、轮次和现有 H1 拒绝。轮次裁定供恢复、派工与签认复用。
- Decision: 2026-12-13 7.2。先用 7.1 权限和 6.1 版本目录保存状态。可用已有任务和固定输入验证，不依赖后续 @ 控件。
- Decision: 2026-12-13 7.3。在 7.2 可恢复原问题后补齐原生回执核对，给设计委派与后台任务使用。
- Assumption: OQ-5 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
