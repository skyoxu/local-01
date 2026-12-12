---
title: '连接项目级 OpenCode 与 Codex'
type: feature
ticket: '1'
created: '2026-12-09'
status: built
baseline_revision: 'a16b8fe625a6aefbd1ee871beec6c0f144797177'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: true
context: ['AGENTS.md', '_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md', '_bmad-output/initiative-local-01/acceptance-contract.md', '_bmad-output/initiative-local-01/tickets/epic-execution/tickets/story-executors.md']
warnings: [oversized]
deferred:
  - summary: >-
      OpenCode 正向生成及精确续接
    evidence: |-
      两个已标明零价格的模型返回原生 429。实际工作台已验明会话 ID 和目录、运行及明确失败。
    severity: medium
  - summary: >-
      宿主原有 OpenCode 提供方配置的兼容性
    evidence: |-
      独立任务读取隔离配置。本机只实测公开模型，账户及凭据不在此次变更。
    severity: medium
---

<intent-contract>

## Intent

**Traces:** E02-REQ-01 E02-REQ-02 E02-REQ-03 E02-REQ-04 E02-REQ-05 INV-1 INV-3 INV-4 INV-6 INV-7 INV-10 OKR-1 OKR-2

**Problem:** The workbench stores design inputs but cannot select an executor, follow a task, or reuse a verified project session.

**Approach:** Connect authenticated project settings and scoped execution records to Windows-native OpenCode HTTP and Codex JSONL adapters. Construct parent results from validated design records.

## Boundaries & Constraints

**Always:** INV-1 binds every operation and event to the project and revision. INV-3 persists intent before dispatch and pauses uncertain outcomes. INV-4 verifies structured results and excludes raw and repeated tool content. INV-6 retains current host and platform settings. INV-7 excludes GDS outside the approved registry. INV-10 permits the main assistant only to delegate. Each independently verified slice receives its own local commit immediately before the next.

**Never:** Modify host accounts, credentials, billing, global skills, or system security. Use arbitrary user-supplied executable paths, process arguments, network addresses, or broad tools. Use Codex most-recent or ephemeral mode. Dispatch to a second executor when delivery is uncertain. Start E02.2's seven GDS workflow routing in this ticket. Sign H1 or claim unobserved model behavior. Push, merge, or deploy.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----|----------|---------------|----------------------------|----------------|
| E02-REQ-01 | Project preference | Existing project without preference, another explicitly selects Codex | Real CLI and browser show OpenCode by default and retain Codex only on the selected project | Invalid executor leaves both records unchanged |
| E02-REQ-02 / OKR-1 | Native task status | Two initialized projects, one with an active task | Browser switching and CLI polling receive only events of the original project | Drop delayed response in other tab selection |
| E02-REQ-03 / OKR-2 | Resume | Persisted native session ID | Exact workspace, project, role, task, executor and directory resume the existing session | Mismatch rejects before calling executor |
| E02-REQ-04 / INV-3 | Isolated dispatch | Task input and independent projects, duplicate operation or lost response | Only explicit task input reaches child context. Same fingerprint returns existing state, transport uncertainty pauses | Different fingerprint conflicts and original ownership remains |
| E02-REQ-05 / INV-4 / INV-10 | Child result | Valid records, invalid result, raw or quoted tool sentinel | Parent receives only local-schema-validated records and verified source refs. Invalid result stays retryable | Raw, repeated and malformed results stay outside parent payload and history |
| INV-6 / INV-7 | Device authority | Native runtime unavailable, or ambient tools not bounded | Local diagnostic without fallback or broader permissions | Explicit no-model OpenCode condition remains unmet for positive generation |

</intent-contract>

## Code Map

- `workbench/projects.py`: reuse `ProjectIndex._project`, `_transaction` and `_identity` for pinned SQLite and observed project UUID.
- `workbench/service.py`, `instance.py`: reuse existing loopback and authenticated exact-route checks. Use fixed POST JSON for project-bound cursor reads, and capture project identity before a background operation.
- `workbench/__main__.py`: expose preference, run, event and resume commands through existing authenticated client.
- `workbench/web/workspace.js`: existing browser selection token and `api()` share the real project. Use a small execution module registered in `workbench/browser.py` and `workbench/web/index.html` and guard late responses by project plus selection.
- Add focused modules for durable task records, structured design projection, and native adapters. Keep under 400 lines per file. Use `workbench/_private_state.py` for separate private task directories. Keep actual fixtures in ignored `logs/local01/verification/`.

## Tasks & Acceptance

**Execution:**
- [x] `workbench/projects.py`, `service.py`, `__main__.py`, browser asset and tests. Implement and verify project preference through real CLI and Edge for two projects, then commit.
- [x] `workbench/execution.py` and native OpenCode module, service, CLI and UI. Persist task identity and scoped cursor. Implement the bounded OpenCode v2 session/model path, including its real unavailable state. Verify Basic-authenticated 127.0.0.1 startup, empty model availability, lookup by exact ID if available and real caller state. Test failure/replay semantics separately from any actual successful-model acceptance. Commit the verified slice before Codex.
- [x] Native Codex and projection modules, service and test paths. Isolate task materials and tools, start and resume the saved thread, validate records, and project parent context. Verify real native Codex threads through browser/CLI, mismatches and sentinel handling. Commit after verification.

**Acceptance Criteria:**
- OKR-1: WHEN the creator switches from a running project to another, Edge shall show the selected project's execution state only.
- OKR-2: WHEN native CLI resumes a persisted project task, the service shall reuse the exact stored native session identity and its confirmed task directory.

## Implementation Notes

- `a16b8fe625a6aefbd1ee871beec6c0f144797177` 保存实施批准，票据追踪的 11 项 E02 要求均有归属。上游 E01 输入切片已通过实际入口验证，其验收状态见原计划。
- `6f69b3fc92ee8dd3c0dc3cb7cecbb5d712c916ee` 保存项目级执行器。Windows 23 项测试和 Edge 158.0.4370.45 联合 CLI 验证通过，见 `logs/local01/verification/executor-preference-M2QNOv/result.json`。实际覆盖 OpenCode 默认、另一项目独立保存 Codex、无效选择、刷新及切换项目后迟到结果。
- 原生 OpenCode 2.5.0 在目录加载后提供 13 条启用的模型元数据，最初的空列表只代表启动时观察值。真实零基础价格的两条合成任务分别返回 prompt HTTP 200、wait HTTP 204、messages HTTP 200，但原生终态为 429 `provider.free-limit`。没有生成结果。摘要见 `logs/local01/verification/opencode-v2.5.0-native-free-limit.json`。本探测不计产品生成验收。
- OpenCode 在仓库祖先目录内会登记模板额外 GDS。独立目录、单进程隔离配置和明确的固定资源路径实测只登记七个 GDS 名称。范围外注册和实际运行权限是不同的核对点。Codex 0.173.0 已实测逐进程关闭 MCP 后启用数为 0。产品适配器还须验证权限、选定目录及实际派工。

- 派工和 OpenCode 小节提交 `8b2e79caf91ef13afcd93423cf0768c36ba8d9f4`。29 项 Windows 测试通过。实际 Edge 和 CLI 验证 Basic 鉴权、原生版本、明确会话 ID 及其工作目录；切换项目后的迟到事件不进入新项目。工作台记录派工、启动、原生会话就绪、运行和 429 不可用，未改派。产品证据 `logs/local01/verification/opencode-workbench-xlDOHT/result.json`。
- 额外 native scope 步骤确认 OpenCode 的 `skill.use` 策略按固定 ID 收紧目录。完整模板宿主下，原生读取七个固定资料，实际文件路径七个均与固定版本一致，范围外文件请求返回 404。无模型执行。证据 `logs/local01/verification/opencode-v2.5.0-gds-native-scope.json`，供下一条实施 Story 核对。

- Codex 与结构结果小节提交 `b5dde1295cddb3d76624ffaa1ed6f5ae138babd1`。实际 Edge 启动合成任务，正常 CLI 在同一目录按同一原生 Codex 0.173.0 会话 ID 续接，两次退出均为 0。跨项目续接被拒，实际工作台父级接口和持久记录只提供本地验证的有限字段。证据 `logs/local01/verification/codex-workbench-TQJiVP/result.json`。独立主助手模型轮次尚未验证。

- 修补后针对性执行 13 项通过，完整 Windows 测试 36 项通过。实际 Edge 与 CLI 重新核对 Codex 的原生开始和明确 ID 续接，两次退出 0，另一个项目不能续接。最终运行见 `logs/local01/verification/codex-workbench-Qgfy7P/result.json`。

## Plan Change Log

- 2026-12-09。保留已独立验证的偏好、持久化与原生续接提交。按原生票据注记 `abcc524` 将真实主助手的接收安全性纳入 E02.2 的同一 `local01-design-flow` 入口。工作台父级结构接口仍由本 Story 验证。

## Review Triage Log

### 2026-12-09 — BMAD Quick 初审

- 共 9 项。high 3，medium 5，low 1，false 0，maybe-false 0。
- [high] [bad_plan] 主助手接收面。服务接口和持久历史已有真实验证，独立主模型调用仍缺。将此作为 E02.2 的 `local01-design-flow` 真实接收验证，不把已提交切片当作整个验收。E02.1 留有对应证据缺口。
- [high] [patch] Codex 非零退出且无开始或终态事件时，现有会话的续接结果无法核实。需要保留先前绑定并暂停后续续接。
- [high] [patch] 原操作回执曾指向最新续接状态。原标识与不同尝试各自的状态应独立核对。
- [medium] [patch] Codex 诊断输出只验证了任务目录，没有拒绝环境 XML 的额外字段。收紧该结构，保留真实配置的已有权限。已验证的原生会话与固定目录续接测试仍应保留。
- [medium] [defer] OpenCode 独立应用目录使用隔离配置，宿主已有用户目录模型配置未与工作台接入。当前授权要求保持账户、凭据和计费设置。本机实测启用公开免费目录并报告真实 429。为其它宿主配置保留未验证边界。
- [medium] [defer] OpenCode 真实模型成功及同 ID 正向续接待核对。当前返回 429，接下来可做 GDS 清单和使用 Codex 的范围内路径。
- [medium] [patch] 切出并返回同一项目期间，迟到的保存回执和已读的旧偏好可能失配。补回读或按项目应用回执，复核其它项目仍受隔离。
- [medium] [patch] OpenCode 畸形助手正文可能越过线程异常处理。对原生正文做明确类型判断，并保留待核对状态。
- [low] [patch] `workspace.js` 超过约定的 400 行。以小幅连线调整恢复限制。

### 已验证修补

- `c1e8828` 对无原生回执的续接保留会话并暂停，拒绝上游环境记录的未验证字段。
- `60b1d53` 提供原操作相应回执，验证新尝试未覆盖历史回执。
- `1176626` 畸形 OpenCode 正文进入待核对状态。
- `e2427db` 恢复同项目快速离开再返回时的已确认选择，`workspace.js` 保持 398 行。两种异步顺序及原选择隔离经 Edge+CLI 实测。结果见 `logs/local01/verification/executor-preference-reopen-mhAsqd/result.json`。

## Design Notes

Use additive transaction-scoped records so older projects still open. Preserve the current preference and authority in the operation snapshot. Reuse existing native runtime configuration without modifying accounts. Fail closed if process tools and discovery cannot be narrowed per invocation. Dedicated per-task input contexts exclude tools, global instructions from other projects, and other project history. Select source references locally, store sensitive detail separately, and consider worker shutdown and restart a recoverable boundary. Existing OpenCode 2.5.0 binary lives below `logs/local01/tooling/opencode/node_modules/@opencode/cli-windows-x64`. Prior Codex 0.173.0 and OpenCode probes are recorded in the initiative review log.

The chosen full route exceeds 100 changed lines and spans persistence, native adapters, and real UI. Apply strict machine identity `[local Windows workstation]` and work root `C:/kaifa/local01`. Use Python UTF-8 with LF for writes and approved escalated writes only. Use per-command Git identity Codex and codex@local.invalid. Respect the serial commit cadence.

## Verification

- `python -B -m unittest discover -s workbench/tests -v`. Confirm pass, including targeted failure and ownership regressions.
- Run syntax checks of changed browser JS. Use separately isolated real Microsoft Edge and normal CLI.
- Record native available/unavailable model state and task start/resume status with exit codes. Use only fictional prompts for the real Codex cases. Report fixture-only results explicitly. Leave positive OpenCode model acceptance open if availability is absent. No real H1 is part of these tests.


## Auto Run Result

Status: built

工作台已实现项目级执行器偏好、持久原生派工、按项目查询、精确会话、独立任务目录和结构回报。偏好、派工、Codex 及后续复核修复各有本地提交。Windows 36 项回归与两份 JS 语法检查均通过，实际 Edge 与 CLI 的 Codex 运行和续接均成功。OpenCode 实际任务经过鉴权及会话绑定，模型以 429 结束。

- 核心文件 `execution.py` 保存身份及操作回执，`execution_runtime.py` 管理派工，`codex_native.py` / `opencode_native.py` 连接原生执行，`design_projection.py` 验证持久的有限结构，`web/execution.js` 供用户操作。
- 复核修复六条（high 2、medium 3、low 1）。主助手的实际独立模型轮次由同一 Epic 的 E02.2 承接，OpenCode 两项运行证据保持待补。
- 再审建议为 true。需要验证真实主助手接收和所见历史、OpenCode 可用模型下的正常原生完成，以及工作台与已配置宿主模型提供方的边界。
