---
title: 'E05.1 段落退回与相关证据'
type: feature
story_ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: 'dfb48b82ce4cac28d11e5b7ab846ea259149191d'
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md'
  - '_bmad-output/initiative-local-01/acceptance-contract.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-package.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-decisions-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E03-REQ-04 E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** E05 退回目前可以定位材料项，但不能选择现有事实或规则引用的具体 GDD 段落，也未在实际审阅中标出关联证据的失效范围。验收契约 E03.1 的 M→J 要求只使关联提取与依赖证据失效。

**Approach:** 复用现有来源原文及其定位与依赖。把当前选定材料中已引用的 GDD 段落加入实际审阅项，沿用退回事务和人作回执。在当前审阅投影标出受影响事实、传递依赖和规则核验，不改写历史原件或回执。

## Boundaries & Constraints

**Always:** INV-1 段落、机制事实和核验证据绑定所选 GDD、项目、原件及确切出处。INV-2 只有已存的人作退回进入说明，不触发 H1。INV-5 只移除受影响证据的当前资格，其他来源和证据仍能核对。INV-8 退回继续使用相同已验证操作幂等。INV-9 历史材料与确认快照不变化。

**Never:** 直接删除机制事实、把同名的其他来源作同一段、实现 H1 或发模型请求。独立非核心延期不能释放退回。C2及上游不变。未受影响原有路径不重验其真实浏览器认可。

## I/O & Edge-Case Matrix

| ID | 场景 | 预期 |
| --- | --- | --- |
| E05-REQ-03 / INV-1 | 从现有 GDD 选择一个有证据出处的实际段落 | CLI 列出稳定项和相对来源/行/短引文。沿用现有退回写入，重开显示确切人、理由、项及所见修订。 |
| E03-REQ-04 / INV-5 | 有 A、A 的依赖 B 和独立事实 C，另有相邻规则证据 | 退回 A 的出处后，审阅显示 A 和 B 待复核，引用相同出处的规则证据失去当前通过计数。C 及独立规则仍可核对。 |
| INV-1 / INV-9 | 纯标题改动或并行不同源 | 同一作者选定材料的相同出处沿用退回。其他源不挂错退回。初始保存的原件、历史通过记录和既有签认没有被写改。 |

</intent-contract>

## Code Map

- workbench/handoff_actions.py 现在能够生成相同来源或已核定的摄入前驱上的材料项、读决定、检查作用域并绑定观察。扩展可见段落项或将该职责放于单一小模块，保留退回和延期的既有行为。
- workbench/handoff_evidence.py 与 rule_checks.py 已验证同修订的事实、引用、规则层。重用实际依赖 ID、文档名称和摘要，尽量复用现有局部锚。注意同段原文的相邻独立事实不应仅因粗糙字符串命中受影响。段落项在看得见的 CLI 数据上有出处。
- workbench/handoff_review.py 和 handoff_snapshot.py 的公开组合、审阅身份及比较在一事务中计算。展示当前关联退回，同时保留已存层与原确认记录。不要通过新写路径绕开正常 CLI。
- workbench/tests 使用已有真实 Windows CLI 隔离回环夹具。新增针对证据 A→B 与独立 C、实际来源和范围守卫的测试。

## Tasks & Acceptance

**Execution:**
- [x] workbench/handoff_actions.py 或相邻模块 — 段落项与选中组合相关证据的精确影响。
- [x] workbench/tests — 真实 CLI 退回指定段落并重开核对，验证局部影响。

**Acceptance Criteria:**
- E05-REQ-03：在当前审阅退回可辨识的有出处段落后，重开时应显示原项目人的决定和段落位置。
- E03-REQ-04 / E05-REQ-02：有关事实和依赖不再计为有效证据，审阅资格被阻断，其余现行通过的证据保持可见。
- INV-1 / INV-9：相同文字属于另一来源时不错误阻断，已保存原件、历史规则回执与真实签认不改写。

## Implementation Notes

只用 C:/kaifa/local01 的 local-01 和严格绑定环境 [local Windows workstation]。保留 C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed。改动留未提交由协调会话完成独立核验和提交，不推送或合并。证据放 logs/local01/verification。不要打开浏览器、执行器或模型。

## Plan Change Log

## Review Triage Log

### 2026-12-10 复核

- [high] [patch] BMAD：段落退回遗漏共享数量的事实。现与 E03 复用传递依赖和显式数量定义的规则。
- [high] [patch] BMAD：与退回无关的编辑可能清除重复段的回执。现使用局部锚点及重复次序；确切位置有歧义时保留待解决阻断。
- [medium] [patch] BMAD：合法 Unicode 分隔符使机制与规则引用的原行口径不同。现分别核对来源及坐标，按原文 Unicode 码点计算覆盖。
- [high] [patch] BMAD：当前规则视图重跑后仍将退回证据计为通过。现视图与审阅使用同一资格，提示修订原段，未改已有回执。
- [high] [patch] 外审阶段 6：共享 quantity 消费者遗漏。同第一项原因，真实 CLI 覆盖了有共享关系和独立关系的两侧。修复已单独复核。
- 阶段 7 的夹具只核对产品代码的退回和聚合。没有签认真实 H1。


## Verification

- python -B -m unittest workbench.tests.test_handoff_passage workbench.tests.test_handoff_actions -v
- git diff --check
- 独立 Windows 复验共 30 项通过。JavaScript 语法与 Git 差异检查通过，定格摘要和逐案结果见 `logs/local01/verification/e05-1-review-passage-final-independent.txt`。

## Auto Run Result

Status: built

当前审阅支持对确切段落退回，并给出影响的机制事实、依赖与规则证据。现行规则入口反映受影响的资格，既有证据回执可继续查阅。Edge 和 E05.2 在其各自小节验证。
