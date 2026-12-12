---
title: "Windows desktop launch and workspace page"
type: feature
ticket: "2"
created: "2026-12-09"
status: in-review
baseline_revision: "ca466e444b23485eff086de8785056556b89175f"
route: full
route_source: auto
risk: medium
review: quick
review_source: auto
lenses_ran: []
review_loop_iteration: 0
context:
  - "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md"
  - "_bmad-output/initiative-local-01/acceptance-contract.md"
---

<frozen-after-approval reason="scope from the user's authorized Local 01 delivery and Story 2">

## Intent

**Traces:** E01-REQ-06, E01-REQ-07, E01-REQ-08, E01-REQ-09, INV-1, INV-6, INV-8, OKR-1, OKR-2.

**Problem.** The service and stable CLI exist. Creators also need a double-clickable Windows browser entry and a usable project workspace page.

**Approach.** Attach the launcher and browser to the same authenticated local service as the CLI. Keep the scope limited to the project workspace and verify both paths on Windows.

## Boundaries & Constraints

**Always.** INV-1 binds selection to one project. INV-6 retains existing Windows and application controls. INV-8 preserves one verified instance and one creation per project. Test each independently useful subsection, then immediately commit only its verified scope before starting the next. Record real Windows test evidence. Keep upstream repositories and branches read-only and never push, merge, deploy, or sign creator H1.

**Never.** Save a browser bearer secret in a URL or logs. Use the existing authenticated Workbench service, not a separate HTTP server, cloud service, or OpenBot Intelligence. Draft input, processing, study, narrative, interviews, and H1 are owned by later Story slices.

## I/O & Edge-Case Matrix

| ID | Scenario | Input | Expected Output |
| --- | --- | --- | --- |
| E01-REQ-06, OKR-1 | Windows launcher | Configured workspace, occupied preferred port | Windowless launch and visible workspace on the actual verified loopback address |
| E01-REQ-07, INV-8 | Repeated launch | Service already healthy, launches race | Same workspace instance and service remains available after browser closes |
| E01-REQ-08 | Startup failure | Invalid workspace configuration | Launcher displays the actual error and Retry |
| E01-REQ-09 | CLI continuity | Absolute CLI path launched from another directory | Browser and CLI see the same previously created projects |
| INV-1, INV-6 | Project selection and origin | Switch mounted projects or refresh | Project, revision and actions come from verified current project; no anonymous or cross-origin operation |

</frozen-after-approval>

## Code Map

- workbench/instance.py owns verified workspace identity and startup.
- workbench/service.py owns loopback API and request admission.
- workbench/projects.py is the existing project read/write path.
- local01_cli.py is the existing CWD-independent public CLI.
- OpenBot pinned commit 99d26cf65ee58e4b9b12500d33f5cd7fe2bf6944 provides the reusable MIT sidebar state, transcript row, composer frame and cards. Use excerpts from app/src/lib/sidebar.ts, app/src/components/ui/message.tsx, app/src/components/channels/composer/frame.ts and app/src/components/ui/card.tsx as appropriate and preserve copyright and modifications.

## Tasks & Acceptance

**Execution**

- [ ] Windowless Windows launcher and authenticated browser landing. Verify real launcher path, verified port, repeat launch and explicit failure/retry, then commit this subsection.
- [x] Workbench project shell. Adapt open-source OpenBot controls with the license, bind sidebar scan/create/open to the existing API and show the selected project details. Verify through a real browser together with CLI project creation and commit this subsection.
- [ ] Review and record the native checks and any limits. Do not claim input, model, or H1 acceptance.

**Acceptance criteria**

- WHEN the creator opens the launcher, the workbench shall show its verified local address.
- IF startup fails, THEN the launcher shall show its reason and support retry.
- WHEN the creator opens a project in the browser, the browser shall show its project identity and revision.
- WHEN the CLI creates a project in that workspace, the browser shall display it on rescan.

## Implementation Notes

- The launcher creates or reuses the verified Windows loopback instance and pairs Edge through a one-use ticket submitted in a body. No instance or session bearer travels in a URL.
- Windows `python -B -m unittest discover -s workbench/tests -v` ran 16 tests, all passing in 8.926 seconds. Includes actual CLI subprocesses, different workspace ports, one-use pairing and the browser session route restriction.
- An independent Windows test called the launcher function with only the browser opener substituted by real Edge headless in an isolated profile. The real browser redeemed its ticket on actual port 8765 and exited 0. The test service was stopped.
- Native Computer Use authorization for Explorer timed out, and separately invoking the pyw entry in the shell timed out after 52 seconds waiting for the default association. Interactive Explorer launch and retry dialog remain unverified. This commit is scoped to the verified service/browser transport and launcher entry implementation. It does not close the launch Story.

- The browser shell was exercised in the installed Windows Edge using Playwright Core 1.65.2. It connected with a real temporary service, created a Chinese-named project, opened a project created by the real CLI after rescan, reloaded the selected project, returned the same existing project on duplicates, and remembered the sidebar. Browser and CLI reported the same service instance. Zero page errors. Test fixture: `logs/local01/verification/browser-project-shell-e5vLHP`.
- The automated Windows suite and JavaScript syntax check passed after browser project operations were enabled.

## Plan Change Log

## Review Triage Log

## Verification

- Run the existing 12 Windows tests, including actual CLI subprocesses.
- Verify real browser opening via the Windows launcher in an isolated test workspace.
- Verify multiple projects, duplicate create, rescan, selection, and originating service identity via browser and CLI.

## 启动确认修复复核

- BMAD Quick 从 `ca466e4` 到 `5d7091748cf8a6e9b238322040c0c8cc09dd9a16` 独立检查。确认仅兑换票据时工作台仍可能停在浏览器引导页，也确认异常形状的服务回应可绕过启动重试。已将确认点移至真实页面的认证请求，将错误形状归入可重试提示。
- Windows `python -B -m unittest discover -s workbench/tests -v` 通过 19/19。Edge 158.0.4370.45 的隔离验证记录为 `logs/local01/verification/launcher-ack-XGTdNt/result.json`。关闭 JavaScript 时，即使兑换票据也保持待确认。占用 8765 后实际页面连接到备选端口，两次独立浏览器连接及关页均复用同一服务，所有测试配对页已清理。
- Edge 验证用隔离测试器交接页面。资源管理器物理双击和系统 Retry 按钮仍待实机观察。

## 浏览器选择身份复核

- 修复 BMAD Quick 发现的两处：过期扫描响应会覆盖最新侧栏，存留同名选择及初始化请求可能误指新根。浏览器扫描获得根身份，更新请求验证该身份，恢复选择同时核对已有的项目 UUID。
- `node --check workbench/web/workspace.js` 通过，Windows 工作台测试 19/19 通过。实际 Edge 158.0.4370.45 结果 `logs/local01/verification/selection-binding-ciUExg/result.json`。两次扫描乱序时保留新快照，切换配置后旧初始化被拒绝，刷新后等待主动打开同名新项目。

## 已有 GDD 正文复核

- 复核补齐已有 `gdd.md` 或 `gdd.txt` 的正文查看。服务通过项目内已保护的普通文件句柄读原件，浏览器按文本显示。项目与预览保持绑定。外部删除或无法读取正文时仍可打开项目，查看失败原因。
- Windows 22/22 通过，JavaScript 语法通过。实际 Edge 158.0.4370.45 及 CLI 结果写入 `logs/local01/verification/recovered-gdd-ZaUsTQ/result.json`。中文 UTF-8 BOM 及 CRLF 原文件保持字节一致，另一根目录中同名项目不会沿用此前预览。
