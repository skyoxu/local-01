---
title: "原稿核对与整源隔离回归"
type: feature
ticket: ''
created: '2026-12-19'
status: built
baseline_revision: '5d226c1db56261834d04aa3a13eb91e1323e7f06'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
followup_review_recommended: true
context: ["AGENTS.md","_bmad-output/initiative-kb-review/initiative-kb-review.md","_bmad-output/initiative-kb-review/arch-spine-kb/arch-spine-kb.md","_bmad-output/initiative-kb-review/prd-kb/prd-kb.md","execution-plans/2026-12-19-local04-gdd-integration.md"]
warnings: [oversized]
deferred: []
---
<intent-contract>

## Intent
**Traces:** E12–E15, CAP-12, CAP-13, CAP-14, CAP-15, OKR-7, OKR-8. See tickets for each AC.

**Problem:** 创作者无法对照外部参考，也不清楚接入是否会扭曲已有设计。

**Approach:** One opt-in, offline post-extraction review service for web, CLI and isolated comparison. Full BMAD Build with local per-slice commits. Keep default path independent.

## Boundaries & Constraints
**Always:** INV-7, INV-8, INV-9. Test synthetic projects. Only work in C:/kaifa/local01 main on chatgptPC (attach if necessary ccarenv_b64_Y2NhcmVudl82YjEwMDRkZjI3OTQ4MTkxYTYyY2IyZGUyYTdlYWFlMQ). Local 04 at ../local04 main 2842fbe3 read only, no pycache. Use runtime/venv/Scripts/python.exe -B -X utf8. Explicit paths and escalated permissions for Windows writes, git commits and tests. UTF8 LF. Keep unrelated untracked story-task-recovery-plan.md.

**Never:** No production changes, real H1, model dispatch, credentials, external services, publishing, changes to sibling repo or scoring leakage. No additional required metadata, retrieval on first extraction, or automatic adoption. Keep external material out of execution instructions and evidence.

## I/O & Edge-Case Matrix
|ID|Scenario|Input / State|Expected Output / Behavior|Error Handling|
|---|---|---|---|---|
|CAP-12|v1 query/open|fixed snapshot, historical visual|preserve exact status and version|missing, retired, damaged, unavailable, no fallback|
|CAP-12|author/evaluation|query/open/batch ≤32|pinned CLI, UTF8 JSON, IDs, order and partial failures|mode, digest, filter, malformed, timeout, cancel fail closed|
|CAP-13|contrast|inventory full, block timing, multiple actions|compare effects vs original, flag omissions/errors only with quote, ask if ambiguous|zero or innovative remains valid|
|CAP-14|creator|verified selected fact or visual|candidate, reason, difference, source, version, suggestion and question|late or invalid identity discarded, safe text|
|INV-9|act|accept, refuse, defer, interrupt|editable draft or interview by existing explicit action|no writes, replay or silent revision|
|CAP-15|A/B|ten then hundred|same answer, freeze then score|no cross-sample access; stop wrong isolation; resume matching only|

</intent-contract>

## Code Map
- ../local04/docs/workflows/local-01-kb-contract.md, kb/gdd/README.md and contracts, ADR-0039. Real author.zip in ../local04/logs/kb/gdd-v1/bundles, receipt in kb/gdd/frozen. v1 kb/tool/local_kb.py. No import or reimplementation of Local 04. Trusted local opt-in path only, child argv and sanitized env, verify receipts, ZIP and reader, bounded IO. No web-controlled paths or evaluation mode.
- workbench/mechanic_grill.py:offer validates existing detail, execution.py, execution_runtime.py, execution_cli.py route parity. Preserve observer limits. workbench-ui/src/live/InspectionEdit, PrototypeCheck, ArtifactCatalog and workspace-request.js. Rebuild tracked assets. Follow existing UX and Edge harness in workbench/tests.
- logs/local01/mechanics-evaluation/a2z100-sol-high, blind_once.py (do not dispatch), d6a0255 historical prompt, 74343b5 dataset. Validate all hashes and .sent, use original answer only. Current mechanics.project and fragments, not grade_blind reference projections. Never load keys.

## Tasks & Acceptance
- [x] E12-REQ-01, OKR-7. When v1 opens a pinned item, workbench/kb*.py shall return its exact revision or missing status.
- [x] E12-REQ-02, INV-8. When any batch identity differs, the offline adapter shall reject it.
- [x] E13-REQ-01, INV-7. When the source lacks an effect, workbench/kb*.py shall present only a question or suggestion.
- [x] E13-REQ-02, OKR-7. When the same verified fact is requested, execution_cli.py and the web handler shall return equivalent evidence.
- [x] E14-REQ-01, INV-9. When the creator accepts a suggestion in InspectionEdit, the editor shall keep it unsaved.
- [x] E14-REQ-02, OKR-7. When offline, workbench/tests/*edge* shall verify historical export uses the original snapshot.
- [x] E15-REQ-01, INV-8. When the pinned view fails isolation, the scripts/ comparison shall stop before scoring.
- [x] E15-REQ-02, OKR-8. When runs finish, the docs/ report shall reconcile both arms against all 100 inputs.

Implement E12.1–2 readers, E13.1–2 review + routes, E14.1–2 web + T09, E15.1–2 isolated comparison + run. For efficiency use bounded subtasks in parallel for individual components (readers, React/Edge, evaluation harness) with agreed interfaces. Implement service, CLI and integration yourself. Keep each write set distinct. Each independently verifiable unit needs targeted tests, review and local commit before starting its next unit. Serialize staging (git add explicit files only, git diff --cached --check, git -c user.name=Codex -c user.email=codex@local.invalid commit). Provide short progress at milestones. Parent owns BMAD files, final review and closure. Record runnable commands and evidence in docs, keep bulky/private data ignored.

T09 UAC-04/05/19. Verify real Edge synthetic workspace, saved first extraction, originals, query/inspect, interview handoff, edit/cancel/defer, reload/review, visual lookup, no configured KB, CLI parity. Zero references, zero/multiple/unavailable add no gates, missing mechanism evidence still blocks. Test historical offline export from frozen H1 fixture and fixed version missing. No actual signing.

T08 only ../local04/logs/kb/gdd-v1/a2z100/release/evaluation.zip + evaluation.receipt.json (dd54886eef4b75e29a4326d3c78704f388d3d35a44573b2bc9d78d630eba98d0, view da977e8e9a3111fa2617682b61ca1aa077eff2784b20f42beda49573633f057d, filter 030a1f9b803e960edee7378bf4711bf1066a7e12017dd9f05191829db32a7f5b). Exclude 701, retain 2183. Preflight 背包满时不入包 multiple, inventory.reject_full@0.1.0 open, bin_bit zero_hit, input.sort_side@0.1.0 id_missing, sample excluded originals, wrong filter isolation_failed, batch parity. Separate trusted preparation, restricted tested workers (deny file, network and process access after preloading, expose only single GDD and first answer, approved reader/view; -I alone insufficient), independent post-freeze scoring. Test denial and resume. 10 diverse pilot then all 50 small/50 big. 86 historical completed, 14 over-limit expected; record invalid and missing. Report 100 份 A2Z GDD 整源隔离回归测试, per source and size, counts/denominators, candidates vs verified corrections/omissions, innovative errors, noise, questions, costs, time, actual evidence or unknown. Separate targeted card and non-card examples and GameLogicBench applicability. No blind/generalization claims or semantic accuracy from citation coverage.

## Verification
Run focused unit tests for new code, real package preflight + pilot + 100 resume and score, npm.cmd run build in workbench-ui, real Edge tests for changed flow, H1 and export regression. Parent reruns changed units with python -B -X utf8 -m unittest discover -s workbench/tests -p "test_*kb*.py" and checks evidence. Do not run paid calls or official service.

## Implementation Notes
Separate synthetic evidence, actual local calls and unknowns.

## Plan Change Log
2026-12-19 — removed -t . from discover after the namespace tests directory failed to import. Same pattern discovered 42 tests.

2026-12-19 — use full exclusion release, superseding single-game pilot.

## Review Triage Log

### 2026-12-19 — Review pass
- verdicts: 7 findings — high 0, medium 7, low 0, false 0, maybe-false 0
- findings:
  - [medium] [patch] Negation and condition separation. Confirmed clipped “不再” and comma after a condition. Retain modifiers with the action. 52c7e5a.
  - [medium] [patch] Same-line effects crossed subjects. Scope timing and reward destination to related clauses. Tested unrelated poison and block clauses plus prior positive controls. 52c7e5a.
  - [medium] [patch] Adjacent unique excerpts fully covering a rule were flagged. Merge their original spans and retain real gaps. 52c7e5a.
  - [medium] [patch] Invalid search counts accepted for empty results. Compare all or kind-specific rows with the fixed view. 0d3260b.
  - [medium] [patch] read_view.py emits precise native minimal unavailable and reader_error on infrastructure faults. Preserve only these exact forms, rejecting wrong modes and IDs. 0d3260b.
  - [medium] [patch] One previously rejected source prevented independent scoring of the rest. Preserve unavailable denominators only for matching pre-dispatch file absence or hash mismatch. Tested an altered source after a different rejection and damaged scoring keys as hard stops. 8153dcc and e2369a5.
  - [medium] [patch] Two scoring tests required untracked local inputs. Use controlled synthetic inputs for both and retain separate real-data runs. 8153dcc.

## Auto Run Result
Status: built

- Full cross-layer build. No real H1, deployment, change to existing projects, or change to automatic extraction.
- workbench/kb_reader*.py validates both pinned protocols. kb_review.py contrasts citations. kb_service.py binds project reads. artifact_catalog.py, execution_cli.py, operation_access.py, mechanic_grill.py and service.py connect the authenticated consumers.
- workbench-ui/src/live, workbench/web and UI tests implement and exercise an opt-in inspector. workbench/tests/test_kb*.py covers real Edge, transport, evidence, frozen export and failure paths.
- scripts/kb_replay freezes one historical input per pair and scores only after validation. docs/workflows/kb-*.md records operator steps and results.
- BMAD Quick reviewed the change after implementation. Seven medium patches verified, no high, deferred or rejected entries. A follow-up review is recommended for one unverified risk. Additional constructions with multiple clauses in natural language may still need the creator to judge which condition applies to which action.
- Full verification per matrix in review.md. No inference of semantic accuracy or platform-wide test success. Old tests outside this workstream still fail, with an additional Windows file lock during cleanup. The pre-existing recovery draft is outside the reviewed write set.
