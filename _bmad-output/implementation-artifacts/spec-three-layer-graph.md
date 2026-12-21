---
title: 本版核验的三层依赖关系图
type: feature
created: 2026-12-21
status: in-progress
context: []
baseline_commit: e8ac0fc3bdf4cbfad37d2e28a97a1063a02ebec3
---

<frozen-after-approval reason="human-owned intent">

## Intent

**Problem:** 创作者需要从原型的选择与反馈看懂能力及规则。单一的明细依赖图不说明玩法如何推进，旧提取的数据完整度也不一致。

**Approach:** 在查看核验的依赖关系图内切换核心循环、能力和机制，沿用同一版报告。采用 T4 的关键规则与例外保留，T5 的显式有向转移和依据，T6 的本地原文索引与短路径。保留未匹配机制。

## Boundaries & Constraints

**Always:** 遵循 ADR-0031、0035、0046、0047、0053。只读投影已核实的来源，能力层由用户按需查询冻结的 v2.6 author 包。明确区分候选、原文、缺失。旧记录保留。
**Ask First:** 更换知识库、变更签认合同或重启正式服务。
**Never:** 不把明细前置当作玩法顺序，不用重复节点补全循环，不把候选写成确认，不调用新模型或跑算法实验，不引入评测数据。

## I/O & Edge-Case Matrix

|输入|可见行为|
|---|---|
|本版明确转移及可核实来源|查看步骤、方向、相邻步骤与原文，可定位机制|
|缺失或修订失效|只显示可追溯部分，说明限制|
|多对多能力、未命中、离线|可按两端查找，保留全部本稿机制，离线可继续|
|从表格点依赖|直接进入原机制图，聚焦原明细|

</frozen-after-approval>

## Code Map

workbench/evidence_report.py、mechanics_prompt.py、kb_service.py，workbench-ui/src/live/PrototypeCheck.tsx、DependencyGraph.tsx 及图组件。

## Tasks & Acceptance

**Execution:**
- [ ] 在 workbench 投影本版已有玩法转移并完善提取指引，验证旧稿与失效依据。
- [ ] 在 kb_service 增加受限的能力查询，验证隔离、来源和多对多。
- [ ] 在 workbench-ui 接入三层切换、关联定位和缺失提示，构建正式资源并用 Edge 验证。

**Acceptance Criteria:**
- Given 已核实转移，When 查看核心循环，Then 可追溯至原文且无假闭环。
- Given 当前稿，When 主动匹配能力，Then 只展示有版本的候选与来源，切稿不串用。
- Given 原依赖入口，When 聚焦或追踪，Then 原功能仍可用。

## Spec Change Log

沿用用户已确认的三层设计及分节验证授权。

## Design Notes

不改变签认、预审或旧回执。只在对应操作后读取离线包。

## Verification

**Commands:** 定向 Python、Node、前端构建与隔离 Edge。
