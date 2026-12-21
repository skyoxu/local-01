---
title: 本版核验的三层依赖关系图
type: feature
created: 2026-12-21
status: done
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
- [x] 在 workbench 投影本版已有玩法转移并完善提取指引，验证旧稿与失效依据。
- [x] 在 kb_service 增加受限的能力查询，验证隔离、来源和多对多。
- [x] 在 workbench-ui 接入三层切换、关联定位和缺失提示，构建正式资源并用 Edge 验证。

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

### 验证记录

增量基线 e8ac0fc。5eb4b43 加入原文投影，44b7ff6 和 79c5c10 增加离线候选与分行查询。4b06af9 接入工作台。BMAD Quick Dev 三路独立审查基于同一提交，由通用盲审、边界审查、规格验收分别核对。复核后修订如下。

- 58d8c7e 仅沿验证器走过的已知状态连接。完整状态含变量，缺值导致的有序回退、资源不足的返回路径、同名但余量不同的状态均有反例。验证器判定及签认规则不变。
- 92b5f65 用具体引文和事实编号限定步骤能力，能力筛选后只搜索相应候选。分页逐页复核并同时检查早先回执，过期丢弃整批。

复验使用仓库 runtime/venv 的 Python，在进程内把 workbench/tests 加入 PYTHONPATH。以下都是不同范围的定向验证，不按运行次数叠加。Edge 158.0.4370.45，隔离项目、合成输入、无真实模型派工。已生成正式页面资源，未重启正式服务，未验证正式项目、公网或真实新提取质量。

- 根目录运行 python -B -m unittest workbench.tests.test_mechanics_transitions workbench.tests.test_playable_model，共 26 项通过。
- 读取器及服务联测 17 项通过。最终工作稿验证 python -B -m unittest workbench.tests.test_kb_edge.StudioTests.test_paired_and_cli workbench.tests.test_kb_graph，共 7 项通过。真实 v2.6 author、5 条 CLI 对账、0 次实际模型调用、0 次保存。
- 在 workbench-ui 目录执行 npm.cmd run build 以及 node --test test/graph*.test.mjs test/kb*.test.mjs，构建成功，18 项通过。知识库前端测试依赖此工作目录。
- 在根目录分别执行 python -B -m workbench.tests.mechanics_inspection_edge complete 及 incomplete，node workbench/tests/graph_repair_edge.cjs 和 node workbench/tests/graph_pages_edge.cjs。核对原件、缺值、指向明细、路径与反馈、移动视图和分页过期。分页过期用合成响应。
- 不复用实验目录的数据，不保证与离线 T4–T6 的模型质量相同。知识库只在本机启动进程配置 LOCAL01_KB_ROOT 后可用，未配置时其余功能独立可用。

## Suggested Review Order


**入口**

- 三层均以当前项目、工作稿和提取回执为边界。
  [`PrototypeCheck.tsx:160`](../../workbench-ui/src/live/PrototypeCheck.tsx#L160)


**玩法路径**

- 用完整变量状态编号记录实际走过的边。
  [`playable_model.py:270`](../../workbench/playable_model.py#L270)

- 仅显示本次投影仍有据的步骤。
  [`evidence_report.py:76`](../../workbench/evidence_report.py#L76)


**能力候选**

- 在前后两次项目核对之间只读查询固定创作包。
  [`kb_service.py:70`](../../workbench/kb_service.py#L70)

- 把支持关系和引文绑定到事实编号。
  [`kb_graph.py:37`](../../workbench/kb_graph.py#L37)


**交互与测试**

- 分支停下等待用户，明细入口保留原画布。
  [`LayeredGraph.tsx:17`](../../workbench-ui/src/live/LayeredGraph.tsx#L17)

- 按序分支缺值时不虚构兜底。
  [`test_mechanics_transitions.py:64`](../../workbench/tests/test_mechanics_transitions.py#L64)

- 验证工作稿匹配与回到明细。
  [`kbEdge.cjs:66`](../../workbench-ui/test/kbEdge.cjs#L66)
