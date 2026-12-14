---
id: 2
type: story
title: "低消耗预审并定位冲突"
parent: epic-delivery
covers: [E11-REQ-08, E11-REQ-09, E11-REQ-10, E11-REQ-11, E11-REQ-12, E11-REQ-13]
okrs: [OKR-5, OKR-6]
invariants: [INV-1, INV-3, INV-5, INV-8, INV-15, INV-16, INV-17, INV-18]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: [1, '8.3', '10.3']
refined: true
hitl: true
risk: high
---

# 低消耗预审并定位冲突

## Description

创作者核实可用预算后，手动发起真实预审。发现矛盾时可以访谈并回到原处。

## Requirements

- **E11-REQ-08 — 访谈.** WHEN the operator requests preflight, the router shall offer a skippable interview before review.
- **E11-REQ-09 — 本地优先.** IF local validation fails, THEN the service shall report each affected location without invoking a model.
- **E11-REQ-10 — 语义.** WHEN local checks pass during explicit preflight, the reviewer shall compare necessary excerpts within the confirmed budget.
- **E11-REQ-11 — 缓存.** WHEN identical valid evidence exists, the service shall reuse it without another model request.
- **E11-REQ-12 — 矛盾定位.** IF a contradiction is supported, THEN the reviewer shall identify both passages and the disputed decision.
- **E11-REQ-13 — 未完成.** IF budget, service availability or evidence is insufficient, THEN the reviewer shall withhold clearance and show the reason.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-3 — Single dispatch、INV-5 — Current evidence、INV-8 — Idempotent writes、INV-15 — 显式选材、INV-16 — 反馈单向、INV-17 — 手动交付、INV-18 — 受限委派。

OQ-7 实际额度未决，先验证请求数与受控响应。匹配、恢复、H1 和导出没有语义调用。首次真实预审调用前由创作者核实可用预算。

## Verification

使用手动预审、章节出处与调用计数核对下表。人工部分须单列证据，受控样本不能代替真实操作。对应 AC-05、AC-14、AC-15。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E11-REQ-10、E11-REQ-11、E11-REQ-12 | 两份材料分别声明单人离线和强制双人在线，修订后重复预审 | 先本地检查，再核对必要片段并列出双侧出处。相同组合不重复计费。 | 正向回读 |
| E11-REQ-09、E11-REQ-13 | 本地缺项、模型不可用、预算不足或仅风格偏好 | 本地失败无模型请求。服务异常不计通过，风格仅提醒。预审通过不自动签认。 | 反例与状态前后对照 |
| E11-REQ-08、E11-REQ-09、E11-REQ-10 | 在手动启动前跳过或接受一次访谈。先制造类型、摘要、引用 ID、配组、规则与结构参数错误，再用本地通过的合成组合。 | 本地失败时调用为零。只在获准预算内核对简报与 GDD、叙事与机制、交互与规则及跨文件矛盾。报告列两端文件、版本、位置、理由和处理方式。 | 入口与记录对照 |
| E11-REQ-11、E11-REQ-13 | 重复并发审查同一组合、部分修订、偏好分歧、缺额、超时、模型服务失败和不确定结论。 | 同一有效输入不重复消耗，仅复核受影响关联。矛盾须解决或有据排除，风格不阻断。失败未完成，可按缺口访谈，无自动重试或签认。 | 边界结果核对 |
| E11-REQ-11、E11-REQ-12 | 重放同一组合，再变动其中一个关联项。 | 未变时新增语义调用为零。变化后明确重审受影响项，报告给出冲突两端原文位置和处置依据。 | 受控调用计数和证据回读 |
| E11-REQ-08、E11-REQ-10、E11-REQ-13 | 沿原主会话先遇到矛盾，再完成有据排除并手动复审。 | 先定位原文并可选访谈。通过后指出摘要 H1 所需身份与条件。对话、继续指令及预审结果均不能代为签认。 | ROUTE-01 原会话及签认记录 |

Verify: 在手动预审前跳过访谈，定位跨文件矛盾。修订后复审，同一有效组合再查不重复请求。

## References

- parent — [所属 Epic](../epic-delivery.md#requirements)，切片 11.2。先后顺序见[票据表](tickets.toml)与[决定](../epic-delivery.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，DEL-03 DEL-04 ROUTE-04，AC-05 AC-14 AC-15。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，11.2。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#delivery)。

## Notes

- Decision: 2026-12-14 依 OQ-7 和持续实施授权，工程范围固定为本地先行、一次合并、无自动重试、有效证据复用、未覆盖则待核实。实施和验证只用受控预算及合成输入。首次真实调用仍须创作者核实可用预算，未确认时拒绝真实调用。不设虚构额度，不代为确认。
- Decision: 2026-12-13 规划建议高风险。缓存误用会掩盖冲突或重复消耗。额外核对成员不变但检查规则升级时，旧结论留档且不再自动通过。
- Decision: 2026-12-13 未确认预算时只用本地与受控验证，不消耗真实预审额度。
