---
type: epic
status: done
title: "E11 从一版设计到一份交付"
parent: initiative-local-01-workflow
covers: ["CAP-11","E11"]
okrs: ["OKR-5","OKR-6"]
invariants: ["INV-1","INV-2","INV-3","INV-5","INV-8","INV-9","INV-11","INV-13","INV-14","INV-15","INV-16","INV-17","INV-18"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: ["epic-artifacts","epic-continuity","epic-guidance","epic-evidence","epic-studio"]
refined: true
risk: high
---

# E11 从一版设计到一份交付

## Description

创作者在摘要中从一版 GDD 汇合来源、设计选择、核验和操作身份。可以预审指定组合、本人签认并让接收方独立验证历史交付。

## Outcome

接收方能独立验证签认时冻结的那一版设计及其实际依据。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-2 — Human confirmation.** The service shall require explicit creator confirmation of the current eligible reviewed revision for H1.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-9 — Immutable handoff.** The service shall export the original contents and decision for the requested confirmed snapshot.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-13 — 单人操作.** IF an observer requests a change outside explicit H1 or delivery export, THEN the service shall reject that change.
- **INV-14 — 本人签认.** IF a live session, matching reviewed combination or explicit consent is missing, THEN the service shall reject H1.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-16 — 反馈单向.** The workbench shall keep pillar advice separate from mandatory design corrections.
- **INV-17 — 手动交付.** The service shall require an explicit user action for each delivery transition.
- **INV-18 — 受限委派.** The service shall enforce the existing project and material restrictions on every delegated action.

## Requirements

- **E11-REQ-01 — 锁定根.** WHEN the operator chooses a GDD, the service shall restrict browsing and matching to that root’s verified materials.
- **E11-REQ-02 — 匹配.** WHEN matching a tree, the service shall retain valid explicit choices before filling uniquely determined required items.
- **E11-REQ-03 — 歧义.** IF multiple eligible versions remain, THEN the workbench shall request a choice within that tree.
- **E11-REQ-04 — 正文充分.** WHEN both directions are documented without selected UX files, the service shall ignore incomplete unselected UX candidates.
- **E11-REQ-05 — 成组校验.** IF selected UX files are incomplete or mismatched, THEN the service shall block preflight until correction or explicit deselection and revalidation.
- **E11-REQ-06 — 资格.** IF a required or enabled stage remains incomplete, THEN the service shall deny preflight with the precise missing evidence.
- **E11-REQ-07 (OKR-5) — 选材计量.** WHEN matching finishes, the verifier shall compare every displayed candidate against the approved source graph.
- **E11-REQ-08 — 访谈.** WHEN the operator requests preflight, the router shall offer a skippable interview before review.
- **E11-REQ-09 — 本地优先.** IF local validation fails, THEN the service shall report each affected location without invoking a model.
- **E11-REQ-10 — 语义.** WHEN local checks pass during explicit preflight, the reviewer shall compare necessary excerpts within the confirmed budget.
- **E11-REQ-11 — 缓存.** WHEN identical valid evidence exists, the service shall reuse it without another model request.
- **E11-REQ-12 — 矛盾定位.** IF a contradiction is supported, THEN the reviewer shall identify both passages and the disputed decision.
- **E11-REQ-13 — 未完成.** IF budget, service availability or evidence is insufficient, THEN the reviewer shall withhold clearance and show the reason.
- **E11-REQ-14 — 亲签.** WHEN any signed-in participant explicitly confirms the eligible combination viewed in that session, the service shall freeze that exact combination.
- **E11-REQ-15 — 身份.** IF the session or its binding to the reviewed combination is invalid, THEN the service shall reject confirmation without recording H1.
- **E11-REQ-16 — 失效.** IF eligibility or selected evidence changes, THEN the service shall require a new review before confirmation.
- **E11-REQ-17 — 幂等.** WHEN an authorized confirmation repeats, the service shall return the existing receipt for that decision.
- **E11-REQ-18 (OKR-6) — 签认计量.** WHEN confirming through each entrance, the verifier shall compare signer, member digests and decision counts.
- **E11-REQ-19 — 历史导出.** WHEN the creator requests a signed version, the exporter shall package its original frozen materials and decision.
- **E11-REQ-20 — 验证错误.** IF a member digest or reference differs, THEN the reader shall identify the invalid member without external retrieval.
- **E11-REQ-21 — 拒绝替换.** IF the requested snapshot is unsigned or incomplete, THEN the service shall reject export without substituting current files.
- **E11-REQ-22 — 独立验证.** WHEN opening a package offline, the reader shall validate member identities, digests and relative references without workspace state.
- **E11-REQ-23 (OKR-5) — 历史计量.** WHEN a later draft exists, the verifier shall compare repeated historical exports against their original signed manifest.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 11.1 | 从一版 GDD 匹配可交付组合 | E11-REQ-01、E11-REQ-02、E11-REQ-03、E11-REQ-04、E11-REQ-05、E11-REQ-06、E11-REQ-07 | INV-1、INV-5、INV-11、INV-15、INV-16、INV-17 | OKR-5、OKR-6 | DEL-01 DEL-02 DEL-03 FLOW-01 DEL-05 · AC-13 AC-14 AC-20 AC-23 |
| 11.2 | 低消耗预审并定位冲突 | E11-REQ-08、E11-REQ-09、E11-REQ-10、E11-REQ-11、E11-REQ-12、E11-REQ-13 | INV-1、INV-3、INV-5、INV-8、INV-15、INV-16、INV-17、INV-18 | OKR-5、OKR-6 | DEL-03 DEL-04 ROUTE-04 · AC-05 AC-14 AC-15 |
| 11.3 | 登录者亲签所见版本 | E11-REQ-14、E11-REQ-15、E11-REQ-16、E11-REQ-17、E11-REQ-18 | INV-1、INV-2、INV-5、INV-8、INV-9、INV-13、INV-14、INV-15、INV-17 | OKR-5、OKR-6 | DEL-03 DEL-05 ACCESS-01 ACCESS-02 · AC-11 AC-16 AC-21 |
| 11.4 | 独立重读历史签认交付 | E11-REQ-19、E11-REQ-20、E11-REQ-21、E11-REQ-22、E11-REQ-23 | INV-1、INV-2、INV-8、INV-9、INV-13、INV-15、INV-17 | OKR-5、OKR-6 | DEL-03 DEL-06 · AC-16 |

## Done when

- 11.1　创作者提前查看树和缺口，按根一键匹配，完整后才开放手动预审。
- 11.2　主动发起预审，在预算内复核真实矛盾，失败时可跳转定向访谈再回原处。
- 11.3　登录者在自己的会话中核对预审及实际组合并亲签。自动化只核对守卫和合成样本。
- 11.4　由创作者选择真实签认的版本正式导出，在没有数据库或模型的读取端核对原件。
- 对应 OKR-5、OKR-6 的本组贡献达到 Good。比较声明的成员、核对结果、签认回执与离线清单。无 H1 的新稿不可正式导出。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

不代签、不以新稿补旧包，不增加 H2 或跨仓写入。正式版本必须由创作者本人完成签认和导出。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-11、E11。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-6、AD-7、AD-10、AD-11、AD-12。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- 2026-12-14 · OQ-5 后续决定见[验收合同](../../acceptance-contract.md)。签认和导出面向全部有效登录。下列旧结论按原验证时间保留。

- Decision: 2026-12-14 按用户授权和[工程复盘](epic-delivery-retrospective.md)关闭本组工程票据。工程证据覆盖指定版本的匹配、预审、签认守卫与离线历史交付。OQ-5 真实身份映射、OQ-7 首次真实预算、创作者本人签认和正式导出未完成，不凭受控样本验收。

- Decision: 2026-12-13 当前签认使用宿主用户名，旧材料有强制支柱处置条件。按 v0.2 核实本人、保留软评审及原快照。
- Decision: 2026-12-13 11.1。在 6.2 版本、8.2 条件分支、9.2 证据、10.2 只读版本及 10.3 可查资料基础上，独立写入交付选择。
- Decision: 2026-12-13 11.2。只对 11.1 的合格组合，复用 8.3 访谈和 10.3 记录的公开资料，产生可复核的预审决定。
- Decision: 2026-12-13 11.3。在 11.2 的实际所见审阅与 7.1 的身份守卫上加入正向亲签与唯一快照。
- Decision: 2026-12-13 11.4。用 11.3 的冻结记录验证独立读取和重导。旧包另用原格式样本。
- Assumption: OQ-5、OQ-7、OQ-8 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
