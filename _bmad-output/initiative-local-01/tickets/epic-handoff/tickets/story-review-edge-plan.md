---
title: 'E05.1 网页审阅与退回延期'
type: feature
ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: '758f1412b64fb51a2bf421eb601ba94259b9a0b5'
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
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-passage-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** 现有 CLI 已提供审阅、退回及延期。正式工作台浏览器入口还不能使用这些接口。

**Approach:** 在当前项目展示收起式交付审阅。使用与 CLI 相同的当前选择、原件、证据、差异、资格及人作决定。分别实现、验证并提交只读入口、退回、延期。保留原配对安全边界。

## Boundaries & Constraints

**Always:** INV-1 请求绑定确切项目 ID、当前所选材料和请求代次。跨项目或较早响应不能刷新当前 UI。INV-2 浏览器只沿正常本机配对授权，执行器没有决定入口。INV-5 显示实际证据和资格原因。INV-8 同一未核对决定重发使用同一操作 ID。INV-9 只显示本项目最近确认，区分文件内容变化与定位更新。

**Never:** H1 签认或 E05.2 控件、浏览器侧伪造决定、凭据裸输出、脚本控制实际 Edge 或替人配对、将超时转成功、修改 C2 或原审批边界。既有 CLI 保持正常。

## I/O & Edge-Case Matrix

| ID | 场景 | 有效行为 |
| --- | --- | --- |
| E05-REQ-01 / INV-1 | 在本机已配对网页选 GDD、机制集合、支柱和可选 UX | 只返回所选项目。面板可读原件/材料、机制范围、支柱决定、视觉/反馈、四层证据和与最近确认的差异。 |
| E05-REQ-02 / INV-5 | 缺件、过期、退回或核验未通过 | 显示原理由和资格。同项目重开可复查所选材料。旧回复或其他项目的结果不冒充当前。 |
| E05-REQ-03 / INV-8 | 人退回确切项，包括有出处段落 | 发送所见审阅 ID、项目、选项、项、理由及可重放标识。重开可回查人和修订；冲突后重读当前组合。 |
| E05-REQ-04 / INV-8 | 人延后非核心观察 | 发送正文、负责人、下一次验证和理由。规则及退回阻断不变。回执不明可按同请求核对。 |
| INV-2 / INV-9 | 未配对、滞后响应或历史差异 | 原同源与配对控制继续生效，既有确认不改写。 |

</intent-contract>

## Code Map

- workbench/service.py、browser.py 已有配对、同源路由和资产白名单。逐项增 review、return、defer，沿原鉴权。浏览器要求明确 project_id。
- workbench/web/workspace.js、index.html、rule-checks.js 沿现有控件风格。交付审阅负责最近 H1 摘要，读取 review.comparison.baseline，避免规则面板覆写。用当前项目对象与选择代次。
- workbench/web/handoff-review.js 与必要的小组件使用 handoff_review.py、handoff_actions.py、handoff_passages.py、handoff_snapshot.py 的数据。DOM 安全呈现原件，内容足够核对。保护未确认输入与稳定重试标识。
- 按依赖先读后退回再延期。用现有测试和针对的 Node 组件与本机认证回环验证。实际 Edge 当前待配对，禁止通过替代 UI 技术接入旧工作台或绕过配对。真实验收保持待办。

## Tasks & Acceptance

**Execution:**
- [x] workbench/service.py、browser.py 和工作台前端 — 网页只读审阅及其摘要与差异。验证并单独提交。
- [x] 工作台与已有决定服务 — 人作退回与回执对账。验证并单独提交。
- [x] 复用工作台决定入口与已有服务 — 非核心观察延期。验证并单独提交。

**Acceptance Criteria:**
- E05-REQ-01/02：网页可查看和 CLI 一致的项目材料、证据和资格。
- E05-REQ-03/04：人主动提交决定后可以重开核对真实本机持久回执。
- INV-1/2/5/8/9：保留配对，拒绝错误项目、旧响应、错回执和错误资格状态。

## Implementation Notes

严格绑定环境 [local Windows workstation] 的 C:/kaifa/local01 和 local-01。C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed 保留。现有 Edge 会话只观察到过期 Recovery Harbor，不开真实浏览器或模型。每小节通过相应验证后仅对本小节文件做本地提交，然后再做下一项。证据在 logs/local01/verification。计划状态和最后复审由协调会话维护。

## Plan Change Log

## Review Triage Log

### 2026-12-10 复核

- [high] [patch] BMAD：项目头不变时证据和决定可更新，展开的读面板应复查。相同界面保留，失败和超时撤下资格。
- [medium] [patch] BMAD：同项目切换时旧回执可以清理无关草稿。保留草稿，按同工作区项目刷新当前组合。
- [medium] [patch] BMAD：同源关闭标签后丢待核对操作。保存按项目区分的非凭据工作台状态，重开可继续原请求。换端口通过现有服务已保存决定核对，保持配对。
- [medium] [patch] BMAD：独立延期回执的目标形状不足以确认。使用精确服务目标 ID。
- [medium] [patch] BMAD：分层摘要缺确切来源。通过数旁显示其文件与修订。
- [defer] BMAD：真实 Edge 与实际 H1 证据待补。本小节只有 Windows 认证回环与 Node 验证。
- [high] [patch] 外审只读：旧同头资格未及时失效，与第一项同因。
- [medium] [patch] 外审只读：缺每条事实的依赖 ID 与数量标签，现就近呈现。
- [medium] [patch] 外审退回：迟来回执未刷新同项目已换组合，与第二项同因。验收 A→B→A 顺序。
- [medium] [patch] 外审延期：已失效关联材料可静默转为独立观察。保留人工草稿并要求明确选择。


## Verification

- 每个独立小节分别运行对应的 Windows 认证回环服务与 Node 组件验证、语法检查、git diff --check。
- 不将夹具称为 Edge，也不当作 H1 签认。
- 独立验证通过 15 项 Node 与 4 项 Windows 认证回环、JavaScript 语法和 Git 差异。见 `logs/local01/verification/e05-1-edge-review-repair-independent.txt`。

## Auto Run Result

Status: built

浏览器只读审阅、退回、延期各已单独提交，修复维护选择、可见资格、新标签的原操作以及回执对账。真实 Edge 和 E05.2 验收仍待分别进行。
