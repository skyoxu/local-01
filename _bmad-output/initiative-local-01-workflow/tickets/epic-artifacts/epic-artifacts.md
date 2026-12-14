---
type: epic
status: done
title: "E06 项目成果可追溯"
parent: initiative-local-01-workflow
covers: ["CAP-6","E06"]
okrs: ["OKR-4","OKR-5"]
invariants: ["INV-1","INV-8","INV-11","INV-15"]
sources: ["_bmad-output/initiative-local-01-workflow/initiative-local-01-workflow.md","_bmad-output/initiative-local-01-workflow/prd-workflow/prd-workflow.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","local01-workflow-requirements.md"]
companions: ["_bmad-output/initiative-local-01-workflow/DESIGN.md","_bmad-output/initiative-local-01-workflow/EXPERIENCE.md","_bmad-output/initiative-local-01-workflow/acceptance-contract.md","_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md"]
after: []
refined: true
risk: high
---

# E06 项目成果可追溯

## Description

创作者从任一会话找回同名成果、核对旧件并指定更新目标。后续恢复、选材、核验和交付都有固定的版本与来源。

## Outcome

创作者能在另一会话找回并更新指定成果，保留旧版及实际来源。

## OKRs

| ID | Measure | Passable | Good | Excellent | Measurement | Epics |
| --- | --- | --- | --- | --- | --- | --- |
| **OKR-4 回到原问题** | 恢复后问题、草稿、输入及任务归属一致 | 同项目换会话和刷新 | 再覆盖跨项目、显式关闭、服务重连 | 再覆盖未知回执和迟到结果交错 | 每次恢复前后对照原生会话、检查点、回执与新增调用数。空草稿也测 | E06–E10 |
| **OKR-5 选对一版** | 正确定位材料且不借错版 | 两版本同名文件可区分 | 再覆盖复用、成组、缺件和并行修订 | 再验证无数据库重读旧版 | 每次选根对照版本清单、可见候选、缺口与独立读取结果 | E06、E08–E11 |

## Invariants

- **INV-1 — Project and revision isolation.** The service shall bind each operation, result, or decision to its project and applicable revision.
- **INV-8 — Idempotent writes.** The service shall apply each stable mutation identity at most once for its bound project, revision and input.
- **INV-11 — 版本归属.** The workbench shall bind each saved artifact version to one project and its recorded sources.
- **INV-15 — 显式选材.** The service shall restrict delivery candidates to the selected GDD version and its verified references.

## Requirements

- **E06-REQ-01 — 项目目录.** WHEN a user opens any project conversation, the summary shall list every saved project artifact with its status and origin.
- **E06-REQ-02 — 并发命名.** WHEN two saves share a timestamp, the catalog shall retain both versions under distinct identities.
- **E06-REQ-03 — 原件保留.** WHEN the operator selects a named revision for editing, the service shall append a successor preserving every previous version.
- **E06-REQ-04 — 目标消歧.** IF the target name is missing or ambiguous, THEN the editor shall request a specific file and version before updating.
- **E06-REQ-05 (OKR-4) — 回读计量.** WHEN a conversation reopens, the verifier shall compare visible version identities against the project catalog.
- **E06-REQ-06 — 默认命名.** WHEN an unnamed artifact is saved, the service shall distinguish it by timestamp while preserving prescribed native filenames.
- **E06-REQ-07 — 记录来源.** WHEN a derived artifact is saved, the catalog shall record each source version with its original filename and group.
- **E06-REQ-08 — 复用.** WHEN the creator verifies reuse, the service shall link the selected version without replacing earlier associations.
- **E06-REQ-09 — 旧稿查验.** WHEN a user imports an existing design, the service shall support direct verification of its unchanged original.
- **E06-REQ-10 — 拒绝认领.** IF lineage is unverified, THEN the service shall exclude the proposed association from trusted inputs.
- **E06-REQ-11 (OKR-5) — 选材计量.** WHEN a shared source changes, the verifier shall compare both designs against their originally recorded source versions.

## Story Coverage Matrix

| Story | 验收切片 | Requirements Covered | Binding Invariants | OKRs Moved | 原文与场景 |
| --- | --- | --- | --- | --- | --- |
| 6.1 | 从任一会话找回同名成果 | E06-REQ-01、E06-REQ-02、E06-REQ-03、E06-REQ-04、E06-REQ-05、E06-REQ-06 | INV-1、INV-8、INV-11 | OKR-4、OKR-5 | ART-01 ART-02 · AC-06 |
| 6.2 | 核对旧稿、来源与复用记录 | E06-REQ-07、E06-REQ-08、E06-REQ-09、E06-REQ-10、E06-REQ-11 | INV-1、INV-8、INV-11、INV-15 | OKR-5 | ART-03 ART-04 FLOW-02 · AC-06 AC-20 |

## Done when

- 6.1　跨会话生成两份同名简报。用文件名和版本选择其一修订，保留两个原件。
- 6.2　为旧稿和跨设计复用的材料登记可核对的版本关系。后续检查能定位原件。
- 对应 OKR-4、OKR-5 的本组贡献达到 Good。跨主会话比较同名文件的版本、摘要及来源。旧稿关联未知时仍能核验原件。分别留存正向、拒绝原因和未产生的副作用。跨组最终结果在责任组汇合。

## Boundaries

只登记已保存成果。未确认来源留待核实，不修改旧原件、历史签认或其他项目。

## References

- parent — [增量 SPEC](../../initiative-local-01-workflow.md#capabilities)，CAP-6、E06。
- prd — [范围与前置](../../prd-workflow/prd-workflow.md#epic-map)，[需求原文](../../../../local01-workflow-requirements.md)。
- contract — [验收输入与反例](../../acceptance-contract.md#输入结果与失败)，按上表切片逐条检查。
- architecture — [跨阶段决定](../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，AD-6、AD-10。
- design — [工作台布局](../../DESIGN.md#布局)和[交互反馈](../../EXPERIENCE.md)。

## Notes

- Decision: 2026-12-13 用户确认按联合复盘和独立核验结果关闭工程票据。两条 Story 的 11 项需求通过本组检查，后续事项见[复盘](epic-artifacts-retrospective.md)。未进行真实创作者签认或发布。

- Decision: 2026-12-13 当前来源视图不覆盖历史。保留原入口并补充按版本读取。
- Decision: 2026-12-13 6.1。先在现有项目入口建立版本与同名消歧，为旧稿回读和跨项目验证提供对照。
- Decision: 2026-12-13 6.2。在 6.1 的不可变原件上补登来源及复用，提供可核实的项目输入。
- Assumption: OQ-6 的[默认行为](../../acceptance-contract.md#可复查的默认选择)仅用于拆票。上线与真实签认不在本次规划内。
