---
id: 1
type: story
title: "从一版 GDD 匹配可交付组合"
parent: epic-delivery
covers: [E11-REQ-01, E11-REQ-02, E11-REQ-03, E11-REQ-04, E11-REQ-05, E11-REQ-06, E11-REQ-07]
okrs: [OKR-5, OKR-6]
invariants: [INV-1, INV-5, INV-11, INV-15, INV-16, INV-17]
context: [_bmad-output/initiative-local-01-workflow/DESIGN.md, _bmad-output/initiative-local-01-workflow/EXPERIENCE.md, _bmad-output/initiative-local-01-workflow/acceptance-contract.md, _bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md, local01-workflow-requirements.md]
after: ['6.2', '9.2', '10.2', '8.2', '10.3']
refined: true
hitl: false
risk: high
---

# 从一版 GDD 匹配可交付组合

## Description

创作者提前查看树和缺口，按根一键匹配，完整后才开放手动预审。

## Requirements

- **E11-REQ-01 — 锁定根.** WHEN the operator chooses a GDD, the service shall restrict browsing and matching to that root’s verified materials.
- **E11-REQ-02 — 匹配.** WHEN matching a tree, the service shall retain valid explicit choices before filling uniquely determined required items.
- **E11-REQ-03 — 歧义.** IF multiple eligible versions remain, THEN the workbench shall request a choice within that tree.
- **E11-REQ-04 — 正文充分.** WHEN both directions are documented without selected UX files, the service shall ignore incomplete unselected UX candidates.
- **E11-REQ-05 — 成组校验.** IF selected UX files are incomplete or mismatched, THEN the service shall block preflight until correction or explicit deselection and revalidation.
- **E11-REQ-06 — 资格.** IF a required or enabled stage remains incomplete, THEN the service shall deny preflight with the precise missing evidence.
- **E11-REQ-07 (OKR-5) — 选材计量.** WHEN matching finishes, the verifier shall compare every displayed candidate against the approved source graph.

## Invariants & Boundaries

INV-1 — Project and revision isolation、INV-5 — Current evidence、INV-11 — 版本归属、INV-15 — 显式选材、INV-16 — 反馈单向、INV-17 — 手动交付。

简报、完整稿、规则、适用层、支柱评审过程与启用叙事均须完成。旧 TXT 直接核验不授资格。三项状态常显，匹配不预审、不调用模型。按 ART-05、AC-07 在真实选树使用 @，跨树输入被拒，同树引用前后交付成员不变。

## Verification

使用摘要交付选材与服务资格核对下表。对应 AC-13、AC-14、AC-20、AC-23。

| Case / ID | Input / Condition | Expected Observable Output | Check Method |
| --- | --- | --- | --- |
| E11-REQ-01、E11-REQ-02、E11-REQ-03、E11-REQ-04 | 两份同名 GDD 共用简报，分别有正文充足、缺独立 UX 文件两种情况 | 只见选定树，保留有效选择，多候选先问。正文两项充分且未选 UX 时不受残缺候选阻断。 | 正向回读 |
| E11-REQ-05、E11-REQ-06 | 启用叙事未完成、已选 UX 错组或缺件、必需机制缺失 | 准确报错并锁预审，不能借另一版。明确取消选组后重新核对，不强制采纳支柱建议。 | 反例与状态前后对照 |
| E11-REQ-01、E11-REQ-02、E11-REQ-03 | 两版同名 GDD 复用简报，保留树内有效选择，分别测唯一、多组、已选失效、错根和缺来源。 | 浏览、搜索和替补只在本树。唯一匹配可填，多候选先选。已选失效逐项解释预期、实际和补齐入口，不替换、不静默生成。 | 入口与记录对照 |
| E11-REQ-04、E11-REQ-05 | 正文充分且未选残缺 UX，已选后缺件或错组，明确取消并重验，再测试正文不足与合格双件。 | 首种可预审，第二种阻断，取消需重核正文。采用的 DESIGN.md 与 EXPERIENCE.md 同组同版，两项证据合计充分。研究仅对实际所用材料核验。 | 边界结果核对 |
| E11-REQ-07 | 选根后在搜索、替补以及交付阶段的 @ 输入查看共用来源，再换根。 | 各入口跨树候选数为零。无效引用被拒，合法引用前后已选成员一致。切换根只按新树重算资格。 | 对照真实选择与关联清单 |
| E11-REQ-01、E11-REQ-06 | 在 8.1 原主会话中依次查看缺项、选择材料、补齐最后一个必需项，再询问下一步。 | 先提示实际缺口，满足条件后指向摘要的手动预审。只完成选材和引导，不触发预审、签认或导出。 | ROUTE-01 连续路径与任务计数 |

Verify: 对两版设计匹配，比较未选、已选缺件与取消 UX 的资格。用真实选树回验交付 @ 只见本树，引用不改变成员。

## References

- parent — [所属 Epic](../epic-delivery.md#requirements)，切片 11.1。先后顺序见[票据表](tickets.toml)与[决定](../epic-delivery.md#notes)。
- source — [原始要求](../../../../../local01-workflow-requirements.md)，DEL-01 DEL-02 DEL-03 FLOW-01 DEL-05，AC-13 AC-14 AC-20 AC-23。
- contract — [输入和验收反例](../../../acceptance-contract.md#输入结果与失败)，11.1。
- architecture — [架构与责任](../../../arch-spine-workflow/arch-spine-workflow.md#invariants-and-decisions)，[适用范围](../../../arch-spine-workflow/arch-spine-workflow.md#capability-map)。
- design — [工作台布局](../../../DESIGN.md#布局)、[交互反馈](../../../EXPERIENCE.md#delivery)。

## Notes

- Decision: 2026-12-13 规划建议高风险。跨树补件可能错误开放预审。额外核对两个窗口各选不同根后，旧视图的匹配回执不能替换本轮选择。
