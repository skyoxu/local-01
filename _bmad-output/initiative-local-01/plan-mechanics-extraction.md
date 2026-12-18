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
- [x] ME-E04 在核验视图与 workbench/tests 实现 ME-5a、5b，核对覆盖、边界及样本。

**Acceptance Criteria:** 按 [逐条触发与预期](mechanics/stories.md) 验收。

## Implementation Notes

ME-E01 已核对 f96b72a、59ede9b、908c49c、a0f8b7f。受控 Edge 158.0.4370.45 在两条回执路径分别刷新，五轮无效后只展示独立引文，完整结果走常规查看核验。测试先在缺失卡片处失败，加载新资源后通过。原稿只读回放与公开数据用例单列。

ME-E02 已核对 d2fae1c、0be14b1。分批共用一次请求，定向修订入口应用增量复用。固定 4 份 A2Z 样本首行插空共保留 61/61 条来源，各复制或编辑一条规则分别保留 57/61，四个歧义或已改位置均需重核。检查新稿哈希和字符区间。

ME-E03 已核对 8653b9d、5403f87。受控 Edge 刷新后在「查看核验」实际展开 energy 写入、读取来源和 active 自环，显示有可达出口。单测另覆盖多节点、无可达出口、不确定及不完整路径，断言解释不改变基础判定。

ME-E04 对应 413d20e、8d3c522。可展开核对未覆盖片段与三组试玩问题，点开原文核对待查内容。容量补丁 a786206 通过 1,800 条短行、24,500 字符修正上下文及原版 128 KiB 边界。新增索引装不下时仅缩减可选元数据，原稿和修正优先。

### ME-5b 对比记录

候选 8d3c522，基线 00cb015。以下回放分别核对输入、原文投影和浏览器消费。没有调用在线模型、重试历史任务、发布产物或授权签认。

| 证据 | 基线 | 候选与判断 |
|---|---|---|
| 2026-12-18 UTC 07:30–07:38 的原始修正回执，按工作区、项目、任务、代次和操作号核对原输入，内存合并补丁 | 五轮均在原文明细多余说明处拒绝 | 第 1、2、5 轮均通过 227 条。第 3、4 轮仍因动作证据重叠被拒绝。末轮与首轮修正原始响应 SHA-256 前缀均为 4bbc4d8de760。其余依次为 94cd0199a746、e6927a4d3751、59a296d15f4a。不是初次生成成功率。|
| 固定 A2Z 的 4 份游戏说明，61 条规则来源 | 正常 61 条。各附冗余说明后 4 份均拒绝 | 正常与附说明均 61 条。错行、错稿两组分别 0 份通过。映射使用顺序 ID、原引文和程序构造的类别，只评估引用还原。|
| 54 条短引用及 7 条文字引用 | 全文字引用 JSON 27,896 字节 | 等价 JSON 17,446 字节。四份合计请求从 187,032 增至 315,841 字节。字节数不能替代模型成本、时延或准确率评估。|
| 插空、复制或修改各样本的一条规则 | 不声明旧版性能 | 分别保留 61、57、57 条。真实案例原文 20,515 字节，实际请求 49,138 字节，197 个结构块、3 个逻辑批次，同一请求。|

Windows 本地 runtime/venv 和 Edge 158.0.4370.45。根目录及 workbench/tests 加入 PYTHONPATH。测试命令如下。

```text
python -B -m unittest test_mechanics_patch test_mechanics_revalidation test_prototype_gate test_mechanics_recovery_scale test_mechanics_excerpts test_mechanics_preview test_mechanics_blocks test_mechanics_coverage test_mechanics_projection test_mechanics_feedback test_playable_model test_playable_explanations test_mechanics_revision_review test_mechanics_focused_review
python -B -m workbench.tests.mechanics_a2z_replay
npm.cmd --prefix workbench-ui run build
python -B -m workbench.tests.mechanics_inspection_edge
python -B -m workbench.tests.mechanics_revalidation_edge
```

修正不存在的模块名后整组运行 84 项，全部通过。构建和类型检查通过。两个 Edge 程序均退出 0，覆盖失败卡片、完整核验、原回执重核及单次纠正后评审四种受控路径。使用临时服务和合成响应。未验证真实提供方接受新 schema、实际短引用选用率、正式服务热切换或正式交付。公开样本版本、下载位置和校验值见 workbench/tests/mechanics_a2z_replay.py，原始样本、私有回执及用户正文不入库。

## Plan Change Log

## Review Triage Log

七阶段审核（SPEC、架构，基线 00cb015）。ME-2 高风险为残缺结果被正式选材。只在独立失败视图展示，并验证错误依赖闭包和无结果 ID。ME-3 分批限同请求，单个任务代次无第二个合法回执。ME-4 既有可达性判定必须保留，不能将依赖环直接作为阻塞。按以上约束进入实施。

## Verification

Windows runtime/venv 下 python -B -m unittest，PYTHONPATH 包含 workbench/tests 与根目录。运行对应测试，含 test_mechanics_patch、test_mechanics_revalidation、test_prototype_gate。涉及前端时 npm.cmd --prefix workbench-ui run build，隔离 Edge 验证。主会话负责历史数据只读回放及外部 A2Z 样本，禁止模型派工。
