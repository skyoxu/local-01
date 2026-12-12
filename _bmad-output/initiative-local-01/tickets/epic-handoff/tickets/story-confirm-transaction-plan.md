---
title: 'E05.2 所见审阅与创作者原子签认'
type: feature
story_ticket: '2'
created: '2026-12-10'
status: built
baseline_revision: '3c1ed9a5c2731f27004efc13a437dc676b88005c'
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
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-confirm-export.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-comparison-plan.md'
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-edge-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-05 E05-REQ-06 E05-REQ-07 E05-REQ-08 E05-REQ-09 E05-REQ-10 OKR-1 OKR-2 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** 工作台已经能展示确切审阅和资格，但没有持久的所见审阅引用，也没有创作者 H1 的事务性核对和原件冻结。

**Approach:** 先实现由创作者显式保存所见待签审阅，再在独立提交中实现确切 H1 决定。确认时重算已有服务资格，与所见版本、选项、原件和证据比对，冻结被确认原件及判断。网页签认控件、稳定导出和独立接收方后续处理。

## Boundaries & Constraints

**Always:** INV-1 只在已验证的相同 Windows 工作区、项目、材料和审阅选择上动作。INV-2 真实 H1 只由创作者显式执行，网页配对与 CLI 用户仍沿用原受限授权。确认不得置于执行器 dispatch 路由或使用其配置。INV-5 用现有当前组合、证据和任何人的退回，未满足的资格不能写签认。INV-8 同一审阅不重复确认，复用操作 ID 有确定结果。INV-9 同一事务冻结实际核对过的完整原件、证据和决定，后续导出不读取新草稿。

**Never:** 运行真实签认、替用户选择或同意、用模型输出代签、自动通过早期读请求、测试伪造为实际 H1、改凭据/权限/策略、Local 04 v9 条目、推送或修改 C2。

## I/O & Edge-Case Matrix

| ID | 场景 | 输入 | 行为 |
| --- | --- | --- | --- |
| E05-REQ-05 / INV-1 | 创作者准备所见快照 | 确切项目、当前所见 review_id、所选原稿和证据 | 用现有事务构造持久所见引用。重开可以确认之前的身份；这一步不写 H1。 |
| E05-REQ-05 / INV-5 | 精确确认或组合/当前证据已变 | 原已准备引用、所见修订、明确确认 | 仍当前且真实可签时才原子写入。未验证/阻断/错源不接受。 |
| E05-REQ-06 | 两客户端所见不同 | 原引用已留存，期间修订或证据变动 | 返回相对原所见的实际差异与重新审阅状态，无确认写入。 |
| E05-REQ-07 / INV-8 | 已签引用重复提交或作用域冲突 | 同或不同操作 ID，项目范围核对 | 同一已确认审阅返回原人、时间、版本、快照及回执。旧请求不能覆盖较新的决定。跨项目和冲突不写。 |
| INV-2 / INV-9 | 身份与冻结 | 已确认 C1 后改动附件或打开新稿 | 旧确认快照引用及实际绑定的原件不改，执行器和匿名入口无签认能力。 |

</intent-contract>

## Code Map

- workbench/handoff_review.py project_review 返回同一事务的当前报告和原件，handoff_snapshot.py 已有版本化投影、hash、差异和 handoff_confirmation 读取，并有确认表结构。新增待审引用和确认逻辑时复用，不建立第二个资格判断。
- 在独立 handoff_confirm.py 等合适模块组织准备、签认、查旧回执和冻结源文件。原稿/附件使用原读同次保护捕获的 bytes。若选择原生 UX，复用核准候选的来源、SHA 和原始 Markdown，不让模型/文件改写介入。冻结原件建议受项目事务保护的 BLOB/清单，不先写文件等待确认。
- workbench/service.py、handoff_cli.py、execution_cli.py 是认证入口。明确用户动作且拒绝缺确认标志，CLI 最终确认采用可见的人作确认步骤。API 范围保留现有信任同源/本机 CLI；执行器没新增该路由。若 CLI 采用交互，正向单测或回环 fixture 验证守卫和交易，不在真实来源调用签认。
- 已存所见比对可复用 handoff_snapshot.portfolio_changes；选项已过期时报告确切可核对的变化/当前选择待办，不自动换成最新候选。历史确认记录在后续开放稳定导出之前已绑定完整原件。人用服务端 Windows 身份与 UTC 记录。保留原 v8。

## Tasks & Acceptance

**Execution:**
- [x] 将当前所见审阅保存为可核对的持久引用，实现可验证 CLI/认证服务入口。通过专项后单独本地提交，再开始签认。
- [x] 核对显式确认、事务冲突和覆盖边界，冻结绑定原件及真实人作记录，实现 CLI/认证服务。通过专项后独立本地提交。
- [x] 隔离的 Windows 测试涵盖原子性、并行/旧审阅、重复、材料证据改变、真实来源隔离与冻结。浏览器 UI 和导出留给对应后续小节。

**Acceptance Criteria:**
- E05-REQ-05/06：只有显式创作者提交与当下完全一致的可签所见才能确认；陈旧提交返回实际差异和重审。
- E05-REQ-07 / INV-8 / INV-9：所见修订、UTC、Windows 人及不可变快照保留。重复回同一决定，后续草稿不能变更旧原件。
- INV-1 / INV-2 / INV-5：匿名、非本项目、证据不足和任务执行器不能取得有效 H1。

## Implementation Notes

严格绑定 [local Windows workstation] 的 C:/kaifa/local01 与 local-01。保留 C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed。每个独立实现通过对应测试后当场本地只提交本项，随后继续下一项。计划和最终双复核由协调线程维护。只允许隔离项目和测试回执，不启动真实浏览器/执行器/模型，不作真实 H1。保存证据到 logs/local01/verification。

## Plan Change Log

## Review Triage Log

### 2026-12-10 复核

- [high] [patch] BMAD：单个附件读取后的 Windows 保护提前释放。签认改用跨提交或回滚的受限持有，普通审阅保留短时锁。
- [medium] [patch] BMAD：旧所见源退役时对空组合比较误报删除。无法选定时明确待选择，唯一验证后继显示带来源的差异预览。
- [high] [patch] BMAD：原提交回执丢失时没有 H1 只读核对。按相同项目和操作 ID 查已记录确认，不发签认。中断输出原核对入口。
- [low] [patch] BMAD：准备提交 bc574e4 与签认提交 5543d7b 已用在外审和回归的定格引用。保留历史；本计划回链到 AD-1/AD-3/AD-5、ADR-0032、E05.2 与这两个提交。后续修复提交保留理由与引用。
- [high] [patch] 外审阶段 6：同第一项，已核对 Windows 附件保护及事务释放顺序。
- [medium] [patch] 外审阶段 6：同第二项，保持实际差异与未选择后继的区别。
- 阶段 7 只核对隔离的 Windows 夹具和操作路径。创作者实际 H1 仍待其本人选择及提交。


## Verification

- 每个子项各自运行 Windows 真实 CLI 或认证回环夹具，以及直接覆盖该小节的对应测试。记录验证后 local Git commit。
- 校验 fixture 通过不计入真人签认。git diff --check。
- 最终独立验证 26 项通过。定格摘要和逐案结果见 `logs/local01/verification/e05-2-handoff-confirm-final-independent.txt`。Git 差异检查通过。

## Auto Run Result

Status: built

确切所见准备、显式创作者签认事务与原件冻结已实现。当前角色、资格、基线和原件变化已覆盖，缺回执可只读核对。稳定导出、独立接收、网页签认交互和实际验收继续在后续小节。
