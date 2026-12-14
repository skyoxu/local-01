---
type: epic
status: done
title: "E09 每版都有可解释的反馈"
parent: initiative-local-01-workflow
covers: ["CAP-9","E09"]
okrs: ["OKR-4","OKR-5","OKR-6"]
invariants: ["INV-1","INV-3","INV-5","INV-8","INV-11","INV-12","INV-15","INV-16"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: ["epic-artifacts","epic-continuity","epic-guidance"]
refined: true
risk: high
---

# E09 每版都有可解释的反馈

## Description

基于已存版本、操作轮次、幂等派工回执和设计流程的修订事件核对层级、机制与支柱。工作台和交付预审可以区分当前证据、未决问题与软性意见。

## Outcome

创作者可区分必须修正的证据缺口和可以保留不同意见的支柱建议。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |
| **OKR-6 由本人交付** | 主操作人选材和预审，所有登录者均可签认所见组合 | 核对手动签认和独立导出 | 再拒绝失效登录、跨会话提交与旧组合 | 再跨本机、远程及 CLI 比对同一回执 | 在登录、提交、重导时记录角色、决定和清单，不收集凭据 | E07、E09–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-3 — Single dispatch.** The service shall bind each operation to one executor before dispatch and reconcile uncertainty before retry.
- **INV-5 — Current evidence.** The service shall count only current passing evidence for applicable layers.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-12 — 恢复无副作用.** The workbench shall restore a conversation without issuing a new model request.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.
- **INV-16 — 反馈单向.** The workbench shall keep pillar advice separate from mandatory design corrections.

## Requirements

- **E09-REQ-01 — 保存事件.** WHEN a GDD version commits, the service shall register one layer assessment and one mechanics extraction for that input.
- **E09-REQ-02 — 重复保护.** IF a save fails or its event repeats, THEN the dispatcher shall create no additional assessment or extraction.
- **E09-REQ-03 — 分层证据.** WHEN verification finishes, the workbench shall show each layer’s applicability, outcome, source and next step.
- **E09-REQ-04 — 规则来源.** WHEN extraction finishes, the service shall distinguish source statements, inferences and unresolved values for each mechanic.
- **E09-REQ-05 — 过期.** IF an input changes, THEN the service shall exclude affected old evidence from current passing results.
- **E09-REQ-06 (OKR-5) — 证据计量.** WHEN reusing evidence, the verifier shall record which inputs and rules remained unchanged.
- **E09-REQ-07 (OKR-4) — 事件计量.** WHEN a saved event reappears, the verifier shall count dispatches per revision and check type.
- **E09-REQ-08 — 支柱评审.** WHEN a mechanics revision commits, the service shall register one pillar review for that revision.
- **E09-REQ-09 — 软建议.** WHEN the creator retains a conflicting design, the workbench shall record the decision without starting another review.
- **E09-REQ-10 — 失败处理.** IF review execution fails, THEN the workbench shall show incomplete status and offer targeted retry.
- **E09-REQ-11 (OKR-6) — 资格计量.** WHEN only unadopted advice remains, the verifier shall count mandatory blockers attributed to that advice.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 9.1 | 保存设计稿后查看分层与机制证据 | E09-REQ-01、E09-REQ-02、E09-REQ-03、E09-REQ-04、E09-REQ-05、E09-REQ-06、E09-REQ-07 | INV-1、INV-3、INV-5、INV-8、INV-11、INV-12、INV-15 | OKR-4、OKR-5 | CHECK-01 CHECK-02 FLOW-03 · AC-03 AC-10 AC-14 |
| 9.2 | 机制变化后阅读支柱建议 | E09-REQ-08、E09-REQ-09、E09-REQ-10、E09-REQ-11 | INV-1、INV-3、INV-5、INV-8、INV-16 | OKR-4、OKR-6 | CHECK-01 CHECK-02 CHECK-03 · AC-10 AC-14 |

## Done when

- 9.1　从已保存的设计稿查看分层检查与机制出处，能在局部修订后定位失效项。
- 9.2　查看当前机制版本的支柱评审，允许保留原设计，不引发自动改稿或递归评审。
- 对应 OKR-4、OKR-5、OKR-6 的本组贡献达到 Good。比较保存次数、各类派工数和复用依据。旧回执不改变现行结果，意见不制造必改项。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

不自动修改原稿，不将单项支柱偏好转成材料阻断。预审和签认共用本项提供的适用性。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-9、E09。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-6、AD-7、AD-8、AD-10、AD-11。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- Decision: 2026-12-14 按用户授权和[工程复盘](epic-evidence-retrospective.md)关闭本组工程票据。E09 完成两票，交付资格使用的软建议判据由 E11 复核，真实签认仍须创作者本人。

- Decision: 2026-12-13 旧 E05-REQ-02 要求逐条处置支柱意见。v0.2 取消该门槛，E09 提供判据，E11 同步到预审与 H1。
- Decision: 2026-12-13 9.1。使用 6.2 来源、7.3 受控回执、8.2 初稿及 8.3 采纳修订。集成验收同时检查两类保存事件。
- Decision: 2026-12-13 9.2。从 9.1 机制证据产生独立评审状态，交给摘要及交付资格计算。
- Assumption: OQ-8 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
