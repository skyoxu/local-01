---
title: 'E05.1 审阅身份与相对上次确认的差异'
type: feature
story_ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: '8e73d3e121da2bf2046554377074bda64474563b'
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
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-combination-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** The supported Windows review entry can reproduce selected current GDD and its evidence, but it has no stable identity for what the creator saw or a comparison to the last H1 snapshot.

**Approach:** Derive the review identity from the observed project revision and exact selected materials, evidence, choices and readiness. Read the most recent immutable confirmation in the same scoped transaction if present. Identify what actually changed between the old confirmation and the current review. Return this state through the existing review entrance.

## Boundaries & Constraints

**Always:** INV-1 scope the review and comparison to the same pinned project and workspace. INV-2 this slice does not grant or perform H1. INV-5 carry the actual current evidence and eligibility output into the review identity. INV-8 no state writes from review. INV-9 compare stored confirmed data rather than loading old content from current draft paths.

**Never:** An H1 writer or fabricated live confirmation, review decision mutations, substitute CLI for Edge acceptance, new published catalog dependencies, C2 changes, other repositories, or runtime model requests. Keep existing source-only review compatible with an already running earlier service.

## I/O & Edge-Case Matrix

| ID | Scenario | Input | Expected Output | Error Handling |
| --- | --- | --- | --- | --- |
| E05-REQ-01 / INV-1 | Reopen same combination | Same observed scope, source, evidence and head | Same stable review ID and comparison. Listing a new unselected outcome does not alter the selected identity | CLI can distinguish no GDD selected |
| E05-REQ-01 / INV-9 | First or repeated comparison | Exact v3 confirmed snapshot in labeled isolated fixture, current draft v4 | Stable baseline identity and revision, named changed files with before/after identities and material/evidence sections with before/after values, including changed head | First review indicates no confirmation, prior confirmation unchanged |
| E05-REQ-02 / INV-5 | Evidence changes without project head bump | One scoped digest or current selection/receipt changes | Different review ID and explicit difference; same scoped rule logic as prior subsection | Draft display continues while material is incomplete |
| INV-1 / INV-8 | Foreign same-file project | Confirmation stored under other project/workspace identity | No foreign comparison, original bytes/DB unchanged by read | Provide the current project's own accurate baseline |

</intent-contract>

## Code Map

- workbench/handoff_review.py — existing single snapshot callback returns selected report plus captured originals. Derive stable ID and call the scoped comparison in the existing read transaction.
- workbench/handoff_snapshot.py — canonical JSON review projection and read-only comparison. Exclude UI choice inventories and the mutable latest-approval pointer from digest. Include both head revision and material source revision, document digests, selected evidence and decisions/readiness. Keep helper useful for the subsequent in-transaction confirmation comparison.
- Define the confirmation storage contract here or defer initialization to the later H1 write stage: e.g. scoped ordered SQLite rows containing confirmation ID, reviewed identity, recorded creator/time and immutable canonical portfolio JSON. No new table from read command. In isolated tests use explicit seeded prior confirmed state without invoking a creator operation. Tests must distinguish this synthetic baseline from native human sign-off.
- workbench/tests — validate immutable comparison, same-revision evidence change, old service review compatibility, and cross-project/no-confirmation cases through the Windows CLI with no native model.

## Tasks & Acceptance

**Execution:**
- [ ] workbench/handoff_snapshot.py — stable identity, binding and changed section/member comparison.
- [ ] workbench/handoff_review.py — attach identity and latest confirmation difference to the existing response.
- [ ] workbench/tests/test_handoff_snapshots.py — test matrix with labeled synthetic v3 and current v4, actual CLI and loopback.

**Acceptance Criteria:**
- E05-REQ-01 / OKR-1: WHEN the creator opens the same scoped materials again, the CLI shall show a reproducible observed identity and differences to the same most recent confirmation.
- E05-REQ-02 / OKR-3: WHEN required material or evidence changes, identity and readiness in the report shall reflect the current observation, with the accepted snapshot left intact.
- INV-1 / INV-8 / INV-9: WHEN different projects share filenames or old entries, the report shall compare only a confirmed snapshot scoped to the current project without mutating it.

## Implementation Notes

Use C:/kaifa/local01, local-01 on the exact Windows env [local Windows workstation]. Strict match if attach needed. Leave implementation uncommitted for the coordinating thread. Preserve C2 stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed and prior acceptances. No browser launch or provider work. Save proof under logs/local01/verification/.

## Plan Change Log

## Review Triage Log

### 2026-12-10 复核

- BMAD 三项，外审一项。两条代码归因，保留逐项记录。
- [medium] [patch] BMAD 与 E05-REQ-01。新源修订为未修改的附件生成新定位 ID，造成文件变更误报。现按内容和材料元数据判断，两侧定位 ID 仍可核对。
- [medium] [patch] BMAD 与 OKR-1。同一机制集合的参数顺序误改组合身份。按机制 ID 规范化所选事实和就绪阻断，真实 CLI 复核没有误报。
- [false] [reject] 导出给 Claude Code 的专用说明要求该工具用中文写 Markdown。本计划保留 BMAD 已进入实施的不可变契约和结构，复核结果与对用户的说明使用中文。
- [medium] [patch] 外审阶段 6。未修改附件不能混入内容差异。合成 v3 至 v4 同时覆盖内容变化和只更新定位的附件。
- 阶段 7 核对的是 Windows CLI 与认证回环。夹具中的 v3 供差异验证，真实 H1 留给创作者。


## Verification

- python -B -m unittest workbench.tests.test_handoff_snapshots workbench.tests.test_handoff_review workbench.tests.test_handoff_combination -v
- git diff --check
- 修复后独立验证 19 项通过，含新的定位变更和机制顺序用例。Git 差异检查通过。日志路径为 `logs/local01/verification/e05-1-review-comparison-final-independent.txt`。

## Auto Run Result

Status: built

现有 CLI 返回稳定的审阅身份，并展示相对本项目最近已保存确认的差异。复核未修改原确认快照。退回、延期、Edge 审阅入口、创作者 H1 与导出仍待各自小节。
