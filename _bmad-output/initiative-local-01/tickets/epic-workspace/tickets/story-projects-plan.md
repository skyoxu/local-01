---
title: "Open workbench projects"
type: feature
ticket: "1"
created: "2026-12-09"
status: done
baseline_revision: "5788ebedce712bcf1fd06c997bd741da3c434c45"
route: full
route_source: auto
risk: medium
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: ["_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
---

<frozen-after-approval reason="scope from the user's authorized Local 01 delivery and Story 1">

## Intent

**Traces:** E01-REQ-01, E01-REQ-02, E01-REQ-03, E01-REQ-04, E01-REQ-05, INV-1, INV-6, INV-8, OKR-1, OKR-2.

**Problem.** The template has no service for opening and recovering GDD projects.

**Approach.** Provide a CLI backed by the same local service operations the next Story's web client will consume.

## Boundaries & Constraints

**Always.** INV-1 project isolation, INV-6 existing system controls, INV-8 consistent mutations. Keep operational changes inside `C:\kaifa\local01`. Perform Windows-native verification and commit each independently verified subsection immediately before the next. Stage only the relevant files. No push, merge, deployment, H1 action, or external communication. Use approved sandbox escalations as required for writes. If the existing Git author identity is absent, use per-command `Codex <codex@local.invalid>` without setting global config.

**Never.** Import/modify GDD drafts broadly (1.3), browser launch and UI (1.2), model execution, unsafe shell invocation, or change existing template scripts and Godot runtime.

## I/O & Edge-Case Matrix

| ID | Scenario | Input | Expected result | Error handling |
| --- | --- | --- | --- | --- |
| E01-REQ-01 | Read-only scan | Missing root or existing direct child | List empty or identify child, including empty/recoverable project | Explicit path and retryable error when unreadable |
| E01-REQ-02 | Create | Valid Windows name including Unicode | One named project appears with persisted project identity | Same name offers existing project; original stays intact |
| E01-REQ-03 | Recover | Existing GDD or empty directory without configuration | Scan labels recoverable or needs initialization; explicit open/init performs intended work | No automatic scan writes |
| E01-REQ-04 | Deny invalid path | Reserved, rooted, parent, separator, reparse point | Stable error, zero external changes | Same across CLI and API |
| E01-REQ-05 | Switch | Two isolated projects | Project detail is bound to selected identity, revision and options | Unknown project gives a visible error |
| OKR-1 | Normal entry | CLI starts from a separate current directory | CLI targets the configured workspace using the service | Print a corrective path on setup failure |
| OKR-2 | Replay and isolation | Repeat create, then inspect both projects | No duplicate project or changed original | Return existing state |

</frozen-after-approval>

## Code Map

- `workbench/` will hold standard-library Python service, Windows instance discovery and CLI.
- Template `scripts/python/serve_project_health.py` is a reference for loopback and port selection only. It serves different data.
- Preserve `scripts/` and all Godot paths. Apply repository ADR-0011 and architecture AD-1/AD-2.

## Tasks & Acceptance

**Execution**

- [x] Workspace project index subsection. Implement scan, create/open, initial recovery and persisted SQLite identity in `workbench/projects.py`. Add focused tests in `workbench/tests/` using isolated Windows directories. After verification commit only the subsection, including its tests.
- [x] Shared loopback and CLI subsection. Implement a workspace-scoped service with authenticated API and isolated-user instance metadata, and `python -m workbench --workspace <directory>` entry with list, create and open. Keep a trusted workspace root and use one owner before publishing readiness. Verify API and real CLI processes against isolated workspace. Commit independently.
- [x] Re-read the two results and append exact runtime evidence and commit refs here, without marking a product H1.

**Acceptance criteria**

- WHEN the creator selects a workspace, the CLI shall use its actual local service.
- WHEN a project is explicitly opened, the service shall return a detail that identifies that project.
- IF a path is outside the intended project root, THEN the service shall reject it without writing material.

## Implementation Notes

- Project index b3eaa05 and P2 repairs c5c28d8 are local commits. Reconnected and checked the previous instance sources before completing the service and CLI.
- Actual Windows test: `python -B -m unittest discover -s workbench/tests -v` ran 12 tests and exited 0. Three integration tests use the absolute CLI from a different working directory and actual isolated loopback services.
- Tests covered concurrent startup and verified reuse, authentication, read-only discovery, creation, recovery, persisted identity, path rejection, two isolated workspaces and an alternate relative project root. Test services were stopped.
- The initial separate smoke wrapper reached the authentication check and failed because HTTPConnection did not implement the context manager protocol. The committed integration uses contextlib.closing and passed.
- Windows double-click, browser shell, draft input, model execution and creator H1 are later work and were not exercised here.

## Plan Change Log

## Review Triage Log

Quick review used the committed implementation at 72d8189 and the plan/architecture context.

| Verdict | Finding | Evidence and disposition |
| --- | --- | --- |
| high | Running service kept the previous configured project root | 535f800 resolves current trusted root per request. A real CLI changes root while retaining one instance, then writes only to the new root. |
| high | Main SQLite file validation did not hold a handle through open | 9aefdfc pins and checks the main file while opening it, uses read-write without creating replacement paths, and keeps direct path rejection checks. Concurrent manipulation of SQLite sidecars was not exercised. |
| medium | Copied project database carried the same API identity | 9aefdfc scopes the persisted seed to the canonical project directory. The copy and original keep distinct stable IDs and both reopen. |
| medium | Instance ownership followed the private metadata directory | 9aefdfc elects one Windows desktop workspace owner by canonical identity. A second LocalAppData selection cannot own the same workspace. |
| medium | Client timeout could precede a valid SQLite commit | 535f800 gives real operations time to exceed SQLite wait and reports unknown outcome if an operation still times out. |

All 15 Windows tests passed after the fixes in 7.893 seconds. Project operations and CLI are verified. Browser startup and authoring remain later stories.

## Verification

- Run focused Python tests on Windows. Add native CLI verification of scan/create/open/duplication and invalid project names in two distinct workspaces. Check working tree and named commits.
- Leave browser shell and launch verification to E01.2. Record any scenario still unverified.
