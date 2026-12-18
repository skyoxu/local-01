---
title: Local 01 可核对的机制提取
type: refactor
ticket: ''
created: '2026-12-18'
status: in-progress
baseline_revision: '00cb0153c1093b0dfde0f637dfc506846a44ee81'
route: full
route_source: auto
risk: high
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context: ['AGENTS.md','docs/adr/ADR-0047-local01-mechanics-extraction.md','_bmad-output/initiative-local-01/mechanics/SPEC.md','_bmad-output/initiative-local-01/mechanics/stories.md']
---

<frozen-after-approval>

## Intent

同一入口、同一权限和模型调用边界，减少结构错误重试并保留可复核结果。成功信号为 227 条真实记录末轮只读回放通过，损坏引用不得进入交付。沿用用户已确认的四个 Epic 和各小节验证后立即提交规则。

**Traces:** ME-1 至 ME-5。**Always:** 执行于 chatgptPC C:\kaifa\local01 本地 main。不得动原草稿、正式服务、用户资料、模型配置、发布或 H1。禁止推送。每小节只提交已验证文件。仅受控测试和本地回放。

## I/O & Edge-Case Matrix

| ID | 输入 | 输出 | 失败 |
|---|---|---|---|
| ME-1 | 原文带冗余 detail 或短引用 | 严格还原 | 错稿错行拒绝 |
| ME-2 | 五轮后部分无效 | 独立已核实项只读可查 | 依赖污损隔离，禁止选材 |
| ME-3 | 原文插行或修改 | 稳定分块及局部复用 | 超限或歧义不误用 |
| ME-4 | 有据状态读写、循环 | 影响与出口分析 | 不完整不武断 |
| ME-5 | 未覆盖原文和边界 | 非阻塞提醒 | 不替作者填空 |

</frozen-after-approval>

## Code Map

- workbench/mechanics.py、mechanics_patch.py、mechanics_correction.py 的 project、merge、schedule 是首次、补丁和恢复的共同校验点。save_evidence.py 跟踪合同。保留旧引用。短引用的原文由程序选择范围后精确展开。
- workbench/mechanics_revisions.py 与 mechanics_recheck.py 已有修订链和重定位。利用相同来源块索引。单次请求内分批归属，不改变一代一回执、128 KiB 输入和 192 KiB 输出限制。
- workbench/playable_model.py 已有有限状态探索。保留可能边和确定边的区别。prototype_gate.py、evidence_report.py 与 workbench-ui/src/live/Evidence.tsx、PrototypeCheck.tsx 是消费端。

## Tasks & Acceptance

- [x] ME-E01 在上述校验和报告入口实现 ME-1a、1b、2。失败卡片只读预览不得注册正式结果。
- [x] ME-E02 在 mechanics.py 及修订链实现 ME-3a、3b，复用稳定块及依赖判据。
- [x] ME-E03 在 playable_model.py 和核验视图实现 ME-4a、4b，推导关系保持独立。
- [ ] ME-E04 在核验视图与 workbench/tests 实现 ME-5a、5b，核对覆盖、边界及样本。

**Acceptance Criteria:** 按 [逐条触发与预期](mechanics/stories.md) 验收。

## Implementation Notes

ME-E01 已核对 f96b72a、59ede9b、908c49c、a0f8b7f。受控 Edge 158.0.4370.45 在两条回执路径分别刷新，五轮无效后只展示独立引文，完整结果走常规查看核验。测试先在缺失卡片处失败，加载新资源后通过。原稿只读回放与公开数据用例单列。

ME-E02 已核对 d2fae1c、0be14b1。分批共用一次请求，定向修订入口应用增量复用。固定 4 份 A2Z 样本首行插空共保留 61/61 条来源，各复制或编辑一条规则分别保留 57/61，四个歧义或已改位置均需重核。检查新稿哈希和字符区间。

ME-E03 已核对 8653b9d、5403f87。受控 Edge 刷新后在「查看核验」实际展开 energy 写入、读取来源和 active 自环，显示有可达出口。单测另覆盖多节点、无可达出口、不确定及不完整路径，断言解释不改变基础判定。

## Plan Change Log

## Review Triage Log

七阶段审核（SPEC、架构，基线 00cb015）。ME-2 高风险为残缺结果被正式选材。只在独立失败视图展示，并验证错误依赖闭包和无结果 ID。ME-3 分批限同请求，单个任务代次无第二个合法回执。ME-4 既有可达性判定必须保留，不能将依赖环直接作为阻塞。按以上约束进入实施。

## Verification

Windows runtime/venv 下 python -B -m unittest，PYTHONPATH 包含 workbench/tests 与根目录。运行对应测试，含 test_mechanics_patch、test_mechanics_revalidation、test_prototype_gate。涉及前端时 npm.cmd --prefix workbench-ui run build，隔离 Edge 验证。主会话负责历史数据只读回放及外部 A2Z 样本，禁止模型派工。
