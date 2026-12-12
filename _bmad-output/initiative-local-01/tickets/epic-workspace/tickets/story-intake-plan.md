---
title: 'Capture project input and reconcile concurrent revisions'
type: feature
ticket: '3'
created: '2026-12-09'
status: built
baseline_revision: '5d7091748cf8a6e9b238322040c0c8cc09dd9a16'
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: false
context: ['AGENTS.md', '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md', '_bmad-output/initiative-local-01/acceptance-contract.md', '_bmad-output/initiative-local-01/tickets/epic-workspace/tickets/story-intake.md']
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E01-REQ-10 E01-REQ-11 E01-REQ-12 E01-REQ-13 INV-1 INV-6 INV-8 OKR-1 OKR-2

**Problem:** Initialized workbench projects can open, but their first screen cannot accept original chat or TXT input. Concurrent intake must preserve both inputs and let the creator see the difference.

**Approach:** Extend the authenticated loopback service and the pinned project transaction. Expose the same behavior through CLI and the active browser project.

## Boundaries & Constraints

**Always:** INV-1 project isolation, INV-6 preserve originals and authoritative revision, INV-8 browser action authority. Capture exact readable TXT bytes plus decoded text and character offsets. Scope revision and operation identities to the project. Commit each independently verified subsection immediately, before working on the next.

**Never:** Run external agents, make H1 decisions, write the recovered GDD, send data outside the loopback service, or expose local filesystem access from the browser. Defer orchestration and G1-G4 to E02/E03.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|---------------|----------------------------|----------------|
| E01-REQ-10 | Chat | Initialized project, nonempty Unicode text | Original text retained and shown after reload | Empty chat leaves storage unchanged |
| E01-REQ-11 | TXT import | `.TXT` readable text including non-ASCII and CRLF | Exact bytes retained, stable source offsets and decoded text visible | Read failure reports error |
| E01-REQ-12 | Unsupported format | `.md`, image bytes renamed to TXT, undecodable bytes | Existing revision and sources remain intact | Actionable error near intake |
| E01-REQ-13 | Concurrent save | Different clients submit from same base | One current revision and both originals retained, competing text and diff presented | Repeated operation ID returns the prior result; changed request with same ID is rejected |
| INV-1 | Project selection | Two projects with same client operation ID | Each project owns its sources and revisions | Late browser response leaves active project intact |
| INV-6 | Existing GDD | Open a recovered project, then add input | Existing file stays byte-for-byte intact and openable | No implicit migration of original files |
| INV-8 | UI intake | Authenticated same-origin browser tab | UI invokes only bounded input route for active project | Cross-origin request denied by existing guard |

</intent-contract>

## Code Map

- `workbench/projects.py` picks and pins the project and SQLite directory, serializes writes and preserves prior initialized data.
- `workbench/service.py` authenticates the local clients, limits browser capabilities and checks their origin, then validates payloads.
- `workbench/__main__.py` is the actual CLI logic called by `local01_cli.py`.
- `workbench/web/index.html`, `workspace.js` and `workspace.css` render the selected project with existing request and selection semantics.

## Tasks & Acceptance

**Execution:**
- [x] `workbench/intake.py`, `workbench/projects.py`, `workbench/service.py`, `workbench/__main__.py`, `workbench/tests/test_service.py` -- add typed intake and serialization plus real command and service regression tests. Verify and locally commit this subsection before editing the UI.
- [x] `workbench/web/index.html`, `workbench/web/workspace.js`, `workbench/web/workspace.css` -- connect the real public chat and TXT selection to the service. Verify with isolated actual Microsoft Edge plus CLI in the same workspace. Commit the second subsection separately.

**Acceptance Criteria:**
- OKR-1: WHEN two browser projects are opened in an isolated fixture and one receives chat and TXT from both public entry points, the other project shall keep its previous sources and revision.
- OKR-2: WHEN separate clients save from an older shared base, the browser shall expose both inputs, their disposition and their difference after refresh.

## Implementation Notes

- Backend subsection committed locally as `3670b5f` after `python -B -m unittest discover -s workbench/tests -v` passed all 19 tests. This run covered real CLI Unicode, original UTF-16 bytes with CRLF, invalid imports, replay, concurrent same-base writers, project isolation, existing GDD bytes and the browser origin guard.
- Browser subsection committed locally as `31b95c5` after JavaScript syntax, `git diff --check` and isolated Microsoft Edge verification passed. Reproduce the browser and CLI run with `node logs/local01/verification/story-intake-edge.cjs`. Recorded fixture `C:/kaifa/local01/logs/local01/verification/story-intake-edge-bhDjkN` contains `result.json` and `intake-with-diff.png`. The run used the installed Microsoft Edge 158 executable with a separate headless profile and the real CLI from outside the workbench directory.
- OKR-1 passed. Browser chat and uppercase TXT advanced Harbor from v0 to v2. CLI chat and TXT advanced it to v4. The four stored originals matched their submitted bytes, and the browser TXT code point line starts were [0, 4, 10]. Browser rejection of Markdown and a PNG renamed to TXT left Harbor at v4 with four sources. Tower retained its one source and v1.
- OKR-2 passed. A CLI submission from v4 advanced Harbor to v5. A browser submission from the same v4 was retained as competing against v5. Both original texts, their dispositions and the diff remained visible after refresh. The delayed browser response was delivered while Tower was open and left Tower selected. Repeating an input after losing its response returned the existing receipt with one matching original and v6.
- Browser and service cleanup completed. The temporary pairing page was removed, the isolated Edge context was closed, and the CLI reported that the fixture service stopped.
- The input route caps each original at 256 KiB. TXT imports accept strict UTF-8 and Unicode encodings identified by a byte order mark. Offsets are zero-based Unicode code point indices into decoded text with original line endings. Native BMAD review and Story status updates are handled separately.

## Plan Change Log

- 2026-12-09。父 Epic 中 INV-6 是遵守现有系统及宿主权限，INV-8 是项目、基础修订及输入的写入幂等。初始意图块中的短名称有误，以父 Epic 为准。复验证据按本条归档。项目原件保护和同源检查仍适用。保留原始计划的意图块及来自 Story 的四项要求。

## Review Triage Log

### 2026-12-09 — BMAD Quick

- 7 项发现。high 2，medium 4，low 1，false 0，maybe-false 0。
- [medium] [patch] E01-REQ-13。旧基础修订的晚到输入曾与提交时最新稿比较。 `7cbff86` 改为只查相同基础修订的已接受后继，并实测 v0、v1、v2 交错及重开。
- [high] [patch] INV-8。旧浏览器只在页面内存保留重试 ID。 `7cbff86` 用输入哈希与操作元数据，从同一标签页刷新后核对两份未确认操作。
- [high] [patch] INV-8。CLI 对连接重置和截断缺乏操作 ID。 `7cbff86` 对可能已落盘的回执错误保留 ID 及基础修订。CLI 回归核对了源记录只产生一份。
- [medium] [patch] E01-REQ-11。页面原先不显示来源位置。 `e1231f8` 在源卡显示逐行字符范围，复跑 Edge 核对刷新后仍可见。
- [medium] [patch] E01-REQ-11。中文 GB18030 和超过 256 KiB 的合法文本此前被拒绝。 `e1231f8` 支持严格 GB18030、将单份预算提高到 1 MiB，并实测 307,200 字节和超限拒绝。
- [low] [patch] INV-6、INV-8。初始计划中的短名称与父 Epic 不一致。依据保留的原意图块，在 Plan Change Log 及本复核按父级精确定义核对结果。
- [medium] [patch] OKR-1、OKR-2。首轮 Edge 摘要缺原生命令和退出值。独立重跑保留本次测试命令、版本、基础修订和结果，CLI 的原生退出及关键字段另有记录。

## Design Notes

Use an additive per-project source table and existing transaction pinning. New source submissions may advance the current intake revision, but a stale submission is stored independently. Validate a submitted payload before SQLite mutation. Source character offsets index decoded text, preserve line endings, and coexist with the original bytes. The isolated Edge test does not require interacting with the user's browser.

Use PowerShell with explicit UTF-8 writing using Python. For write access on C:\kaifa\local01 use require_escalated and the existing authorization. Run local-only Git commits via per-command name Codex and email codex@local.invalid. Never push, merge, deploy, or sign human gates. The Browser fixture uses the real default app-installed Edge executable with an isolated profile. An ignored Playwright Core test dependency is already in logs/local01/tooling/browser-test/node_modules/playwright-core. Attach the selected Windows computer strictly if needed, env [local Windows workstation].

## Verification

**Commands:**
- `python -B -m unittest discover -s workbench/tests -v` -- all tests pass, including real CLI Unicode, valid uppercase TXT, invalid input, idempotency, conflict and project isolation.
- `node --check workbench/web/workspace.js` -- syntax succeeds.
- Actual isolated Microsoft Edge plus CLI run -- submit browser chat and TXT, inspect invalid-file error, switch projects, save with colliding revisions from real clients and refresh. Log fixture path and measured results under Implementation Notes.

## Auto Run Result

Status: built

- 聊天、TXT、原件及来源位置接通真实的 Windows CLI 与 Edge 工作台。原件、当前修订和竞争输入保存于各自项目，操作身份可在丢失回执时核对。实现提交为 `3670b5f`、`31b95c5`、`7cbff86`、`e1231f8`。
- `workbench/intake.py` 与 `projects.py` 维护内容、修订及幂等性。 `service.py` 提供受保护的入口。 `__main__.py` 及 `web/` 供实际命令和界面操作。 `tests/test_service.py` 覆盖有效原文和失败路径。
- 最终工作树运行 `python -B -m unittest discover -s workbench/tests -v` 通过 22/22，`node --check workbench/web/workspace.js` 退出 0。实际 Edge 最终证据为 `logs/local01/verification/story-intake-final-e01-recovery-result.json` 及 `logs/local01/verification/story-intake-final-e01-txt-result.json`。CLI 场景实测记录为 `logs/local01/verification/story-intake-review-cli-results.json`。
- 工程范围已构建与复核。单份输入预算为 1 MiB，TXT 采用严格 UTF-8、带 BOM 的 Unicode 或 GB18030。浏览器收据恢复实测限定同标签页刷新。跨服务启动的任务恢复属 E04，完整 GDD 的产品复核属 E02/E03。
- Follow-up review recommendation: false。已按当前范围复验两个高影响回执问题及修补后的竞态场景。
