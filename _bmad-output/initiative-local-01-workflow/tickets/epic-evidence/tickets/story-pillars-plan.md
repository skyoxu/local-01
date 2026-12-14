---
title: '机制变化后阅读支柱建议'
type: feature
ticket: '2'
created: '2026-12-14'
status: done
baseline_revision: '7dfe4398edf4f7bb8a2e68b1142d1f1bcb22edba'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E09-REQ-08, E09-REQ-09, E09-REQ-10, E09-REQ-11, INV-1, INV-3, INV-5, INV-8, INV-16, OKR-4, OKR-6

**Problem:** 原评审只关联 GDD，不能证明同稿新机制已评审，旧交付还逐项阻断未采纳建议。

**Approach:** 复用 9.1 持久登记、提交后派工及原回执。按生效机制修订固定实际输入、评审及可选意见。分开核验过程完成与材料有效。

## Boundaries & Constraints

**Always:** INV-1, INV-3, INV-5, INV-8, INV-16。遵守[上层边界](../epic-evidence.md#invariants)，按项目和版本隔离，恢复只读，数据与权限由服务端核验。

**Never:** 建议和处置不能改稿，不连锁触发。不得借另一稿或过期评审，不允许只隐藏网页按钮。预审、H1 与出包后续 E11 实施。

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|--------------|---------------------------|----------------|
| E09-REQ-08、INV-1、INV-3、INV-8、OKR-4 | 首次与修订 | 保存、单独复核、事实实际弃用和重放 | 每次有效机制修订仅一份评审 | 写失败、重复、过期、重连不派 |
| E09-REQ-08、E09-REQ-09、INV-16 | 建议 | 六类意见及出处，记录采纳、拒绝或保留 | 原文不改，重复无新增，不触发再评审 | 错版拒绝 |
| E09-REQ-10、INV-5 | 中断 | 失败、刷新、明确重试、旧任务迟到 | 失败可见、只重试该次，旧结果只归原卡 | 未核实不计完成 |
| E09-REQ-11、OKR-6 | 资格 | 未处置建议或保留冲突 | 偏好新增强制阻断为零 | 未完成评审、核心依据损坏分别阻断 |

</frozen-after-approval>

## Code Map

- workbench/execution.py complete、discard_mechanics 与 mechanics_lineage.py authoritative。复用 save_evidence.py 的提交后通知，evidence_runtime.py 的原操作授权、重试和回执。先轮次后 SQL。
- workbench/pillars.py PillarSource、pillars_state.py、pillars_decisions.py 与 web/pillar-results.js 已有六类引文和意见处置。旧 web/pillars.js 手动入口不得重复派工。
- workbench/handoff_evidence.py _pillars / _selected_pillars 和 tests/test_handoff_combination.py 旧逐项处置断言须按新合同迁移。

## Tasks & Acceptance

**Execution:**
- [x] `workbench/execution.py` 和 `workbench/pillars_state.py` 绑定真实机制修订、原稿、规则和输入，同事务登记。区分生成、定向复查、实际弃用、迟到或旧证据迁移。验证失败、重放。
- [x] `workbench/evidence_runtime.py` 等按已批准执行器、原权限、回执及同一机制输入安全派工。验证停止、失效、重连、旧任务与失败定向重试。
- [x] `workbench/handoff_evidence.py` 根据同一版证据判断可消费性，保留与旧签认快照兼容。测试未处理建议为零阻断、失败与核心材料缺失不能通过。
- [x] `workbench-ui/src/live/Evidence.tsx` 和网页控制器展示过程和六类建议、出处、记录理由与失败重试。意见处理不得修改设计或再派。
- [x] `workbench/tests/test_pillar_feedback.py` 和 `workbench/tests/pillar_feedback_edge.py` 覆盖矩阵与原票反例。受影响的 9.1、8.2 实测保留原计数，新增支柱请求另计。

**Acceptance Criteria:**

- **E09-REQ-08 — 支柱评审.** WHEN a mechanics revision commits, the service shall register one pillar review for that revision.
- **E09-REQ-09 — 软建议.** WHEN the creator retains a conflicting design, the workbench shall record the decision without starting another review.
- **E09-REQ-10 — 失败处理.** IF review execution fails, THEN the workbench shall show incomplete status and offer targeted retry.
- **E09-REQ-11 (OKR-6) — 资格计量.** WHEN only unadopted advice remains, the verifier shall count mandatory blockers attributed to that advice.

另逐行核查[原票反例与计量](story-pillars.md#verification)。

## Implementation Notes

2026-12-13 工程执行范围。使用 本机 Windows 工作站，environment_management.attach 的 env_id 为 [local Windows workstation]，strict_match=true。工作目录 [project root]，分支 local-01。用户已明确批准实施与工程检查，沿用根 AGENTS.md。每个独立小节验证通过后立即单独本地提交，再做下一小节。仅按明确文件提交，未配置身份时用 git -c user.name=Codex -c user.email=codex@local.invalid commit --only。保留旧 initiative 的未跟踪 story-task-recovery-plan.md。不推送、不合并、不动正式服务、凭据与真实项目、不签认。仅用隔离样本，保留 logs/local01/workflow-build 下的验证记录。依序执行，无需另启实施代理。中断时保留保存点，不改其他人的工作。 已安装依赖使用 logs/local01/remote/venv/Scripts/python.exe -B -X utf8，PYTHONPATH 可设到 workbench/tests。 用户原话「确认，你要持续工作直到完成所有epic和story，期间不用询问授权和确认，我都默认同意」。写入和测试使用 require_escalated 及精确说明。每小节通过后向上级报告提交及验证进度。

- 7ed150c 注册与派工，2fe8861 资格，25c8ca4 摘要，8922f82 / e8300bf 原场景计量，564b874 共用测试夹具，0cf91e8 保护自动评审前的旧入口。
- 0cf91e8 首次独立复验 36 项服务及两组配对 Edge。覆盖修订、迟到与重放，六类证据、三类决定，失败刷新不重派、仅该项重试，建议强制阻断为零、引文损坏排除。隔离样本无真实模型。[service](../../../../../logs/local01/workflow-build/checks/9.2-accept-service-0cf91e8.json)、[pillar_feedback](../../../../../logs/local01/workflow-build/checks/9.2-edge-a8e42513ee834977ab25d1d4b0cd1908.json)、[save_evidence](../../../../../logs/local01/workflow-build/checks/9.1-edge-54c06d0505cb48ebae0bdcf91a2eb25f.json) 含退出或回读时的 10053 日志

复核 9e36666。b9cb978、1316b79、1cda7eb、7af5e87、9e36666 按审阅顺序修复。精确重试与代次发布回执均需匹配。迟到评审不再用于访谈，已弃用事实不能单独作证，单条损坏不阻断任务列表。专项共 18 次含重叠。

40 项服务、两组真实配对 Edge 复验通过。使用受控模型和合成项目。[service](../../../../../logs/local01/workflow-build/checks/9.2-reviewed-service-9e36666.json)、[pillar_feedback](../../../../../logs/local01/workflow-build/checks/9.2-edge-0d515ddd3efa40a087e4d35b0d2c1038.json)、[save_evidence](../../../../../logs/local01/workflow-build/checks/9.1-edge-6582da2ab64f4dda836ef8826ea6bff4.json) 含退出或回读时的 10053 日志

## Plan Change Log

## Review Triage Log

0cf91e8，Quick 5 项。回读调用方、表连接及判据，2 高、3 中。均在原有重试、版本与证据契约内处理。

1. medium / patch。invalid_executor 对应的明确未送达可能被 _recover 原样返回。仅在恢复原执行器和复核权限后允许真正定向重试。
2. high / patch。_snapshot 与 _mechanics 未像 _extract 一样核准上游同代发布回执，不能让缺失上游依据的记录成为交付候选。
3. high / patch。_pillar_review 忽略 history 的有效状态，迟到的旧评审可能误导访谈。
4. medium / patch。机制适配需核实引文与当前有效事实，不能仅靠弃用事实成立。
5. medium / patch。任务历史读取元数据依赖全量快照，损坏单项可中断项目恢复。隔离失败并保持无效项不可消费。

## Design Notes

将资格样本保留给 E11。只在隔离工作区使用受控适配器，禁止真实签认和正式服务变更。已批工程范围内先保证服务端与真实网页一致。

## Verification

**Commands:**
- `python -m unittest workbench.tests.test_pillar_feedback workbench.tests.test_save_evidence workbench.tests.test_handoff_combination` 事件、意见、资格。
- `python -m workbench.tests.pillar_feedback_edge` 配对 Edge 核对六类意见、重放、失败及恢复。
- `python -m workbench.tests.save_evidence_edge` 回读保留的 9.1 计量和新增支柱事件。
