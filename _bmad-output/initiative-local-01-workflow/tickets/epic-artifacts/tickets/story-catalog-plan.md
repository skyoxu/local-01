---
title: "从项目摘要找回同名成果并指定修订"
type: feature
ticket: 1
created: '2026-12-13'
status: done
baseline_revision: '12c83f8761357e2e46c6356c1bd419883145b359'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick, quick]
review_loop_iteration: 1
context: ["_bmad-output/initiative-local-01-workflow/DESIGN.md", "_bmad-output/initiative-local-01-workflow/EXPERIENCE.md", "_bmad-output/initiative-local-01-workflow/acceptance-contract.md", "_bmad-output/initiative-local-01-workflow/arch-spine-workflow/arch-spine-workflow.md", "local01-workflow-requirements.md", "AGENTS.md", "docs/agents/12-execution-rules.md"]
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Traces:** E06-REQ-01, E06-REQ-02, E06-REQ-03, E06-REQ-04, E06-REQ-05, E06-REQ-06, INV-1, INV-8, INV-11, OKR-4, OKR-5

**Problem:** 现有摘要只显示聊天摘录，候选按任务回读。切换会话后无法从同名成果中明确选取修订对象。

**Approach:** 汇集项目内已保存的成果，在正式摘要查看特定原件。修订从指定文件和版本追加，保留旧版。

## Boundaries & Constraints

**Always:** INV-1 project isolation, INV-8 idempotent writes, INV-11 version ownership. Preserve publication, source and scope checks.

**Never:** No raw chat or execution logs as documents. No guessed ancestry, file overwrite, shared credential changes or H1. Leave old-file reconciliation and explicit reuse to 6.2, download to 10.2.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E06-REQ-01, INV-1 | Catalog | Another main thread or fork | All saved versions, status and origin | No cross-project records |
| E06-REQ-02, E06-REQ-06 | Names | Concurrent same-second saves | Timestamped display names, distinct identities, native names intact | Explicit conflicts prompt |
| E06-REQ-03, INV-8, INV-11 | Revision | Named version and replay | One successor and unchanged originals | Rollback incomplete publication and reject changed replay |
| E06-REQ-04 | Ambiguity | Missing name or ambiguous update | Prompt for the intended file and version | Keep input without dispatch |
| E06-REQ-05, OKR-4, OKR-5 | Reopen | Two originals and one edit | Compare three IDs, hashes and state after reopening | Reject unverified content |

</frozen-after-approval>

## Code Map

- `workbench/gds_execution_state.py` and `workbench/gds_sources.py` hold candidate originals and publication proofs. Keep the GDD-only source filters intact.
- `workbench/execution.py` and `workbench/execution_runtime.py` own project dispatch. Reuse project transactions and existing authenticated transport. Preserve ADR-0031, ADR-0034 and ADR-0035.
- `workbench-ui/src/live/Studio.tsx` renders Summary. `workbench/web/workspace.js` exposes studioNavigation. Preserve chat and child controls.

## Tasks & Acceptance

**Execution:**
- [x] `workbench/artifact_catalog.py`, `workbench/tests/test_artifact_catalog.py` and dispatch integration. Test then expose scoped project list and exact read using completed evidence including historical results.
- [x] `workbench/artifact_revisions.py` and service tests. Append named revisions transactionally with digest, ref, duplicate and interrupted-write checks. Keep drafts outside validated GDS and H1 evidence.
- [x] `workbench-ui/src/live/ArtifactCatalog.tsx` and Studio bridge. Surface project results, original text, revision and reload. Protect main and child drafts on ambiguous update. Rebuild desktop assets.
- [x] `workbench/tests/` and isolated Edge. Check matrix through actual UI and compare against backing records after switching, branching and reopening. Verify reversed completion order.

**Iteration 1:**
- [x] `workbench/artifact_catalog.py`, `gds_sources.py`, regression tests. Gate a generated dependency on a verified publication and exact group, including chained sources. Failed proof, malformed JSON and partial rows cannot suppress unrelated items or qualify dependants. Preserve valid late history. Record the new project API contract and existing access constraints beside ADR-0035 without claiming new approval.
- [x] `workbench/project_chat.py`, named-publication helper, composer, `artifact_catalog.py` and tests. A user can explicitly choose a Markdown display filename on the initial design or research request, e.g. a separate filename line or optional control. Keep this label out of public topics. Check conflicts against native, displayed and concurrently requested names before any model work, preserve replay identity, and resolve the chosen label for the original primary file even after checkpoint resumes. Keep originals and sidecars. Update `workbench-ui/README.md` for the exact convention.
- [x] `workbench-ui/src/live/artifacts.ts`, `ArtifactCatalog.tsx`, `workbench/web/` controllers and tests. Recognize missing targets including review examples, keep normal checkpoint feedback available, invalidate on generation and import, and use the freshly verified status. Preserve an unresolved save and its exact scoped operation through close/reopen and reload. Only explicit recovery, no automated mutations, no credentials or work across projects. Rebuild assets.
- [x] `workbench/tests/artifact_catalog_edge.*` and affected tests. Trace origins per version, compare durable task/session/checkpoint/receipt/event identities around reopen, and test conflict before first generation, interrupted receipt after commit and explicit same-ID recovery after reload. Keep existing proof and check zero extra calls. Use the isolated harness, never the live server.

**Independent consumer audit:**
- [x] `workbench/gds_publications.py` and `workbench/tests/test_artifact_legacy.py`. Recover genuine pre-contract fixed-source and narrative receipts for review only. Reject modified bytes and partial modern receipts.
- [x] `workbench/tests/gds_publication_fixture.py` and affected consumers. Pass unchanged test documents through the real GDS draft projection so tests exercise the accepted source contract. Keep every existing consumer expectation.

**Acceptance Criteria:**
- E06-REQ-01 WHEN a task finishes, the summary shall distinguish saved candidates from unrelated conversation activity.
- E06-REQ-03 IF a stale response crosses project selection, THEN Studio shall discard the response.
- E06-REQ-05 WHEN reopened, the verifier shall reconcile displayed version identities with stored originals.

- E06-REQ-06 IF the initial display name is reserved or occupied, THEN the user shall see a conflict before dispatch.
- INV-8 WHEN an unresolved manual save reopens, the original operation shall be recoverable without issuing it automatically.

## Implementation Notes
- ae8988cfdb6c7d98772f61cf094ba44d02b6425a — Added the scoped GDS catalog and exact read from verified originals. Tested 20 catalog, execution and source cases with controlled GDS turns. Includes late results, damaged records, same-second labels and foreign project rejection.
- 26b90c8ab2aa2cf92ea18e79bc85490000c1d87a — Named successor drafts and publication receipts share a project transaction. Verified concurrent replay, interruption, tampered evidence and unchanged GDD sidecars. Implementer ran 42 targeted checks and a 14-test recheck after receipt validation.
- f6ce53288454610ef02b5886cc4b64b57f8ec1c6 — Added Studio Summary list, read, revise and composer prompts with generation and original checks. Implementer passed the desktop build, 15 UI, one desktop asset and 37 controller checks.
- bb1027a0c8627b73ee67ea61db19a06db562fce5 — Paired Edge 158.0.4370.45 in a disposable workspace matched three published records against SQLite after B/A release, thread switches, fork and reload. Controlled native adapters only. Evidence under logs/local01/verification/e06-1-catalog-116c0b3811824d728d82be2d374428cc.json.
- 157abd848fe06cb1b9f337cfa4769e35b45c63ba — Rechecked corrupted and missing source proofs after two RED cases. Independent brief survives and dependent UX is excluded. Controlled seven-workflow plus validation readback still returns 11 originals. API scope recorded in ADR-0035. Implementer reported 50 targeted checks.
- 6a22bb41d93f070faa93cda2f26aa79deeba3722 — Initial optional Markdown label kept separate from design and public research prompts. Scoped reservation, conflict refusal and exact receipt replay. Interactive GDD primary label survives resumption. Implementer reported 39 Python and 34 Node cases.
- 70590e05a0510af6dcfed03cec782a5cd24b09c6 — Restored bound preview feedback, updated target recognition and catalog invalidation, and journaled pending revisions per workspace and project in the current tab until explicit recovery. Build, 18 UI, 41 controller checks and desktop asset check passed for implementer.
- 510a20ed97c82bada7fe744dd49f3951cc4fc9e0 — Edge b5456549924d4523813774e8067a0355. Ten views with origin, checksum and status. One publication on explicit same-ID recovery after a lost reply. Stable task, session, checkpoint, result and event snapshots. No live model calls.
- 434f49d4ddb32011b09c78c3738de883723b5a8c — Verified both early formats against ad1c839 and 59097c9. Eighteen tests plus an isolated readback of eleven originals passed. Early receipts do not become current design inputs.
- 61809074534bf147227b2ab0816343b593d88f51 — Seven previously failing fixtures now parse the actual draft envelope with the original inputs, exact source identity and unchanged document bytes. Seven checks passed and pre-/post-change assertion trees match.

## Plan Change Log

- Supplemental evidence. The seven generated-GDD consumer tests injected incomplete hand-crafted replies. Old source receipts at ad1c839 also lack per-file IDs and used narrative.md until 59097c9. Preserve historical originals without reclassifying them as current or relaxing modern evidence.

- 2026-12-13, iteration 1. Reopen the incomplete paths in items 1–9. Re-derive the missing checks, initial name contract, recovery and proof below. KEEP the independently verified commits, exact original reads, existing publication identity, isolated desktop entry and guard boundaries. Roll back only defective behavior by forward changes on 37cbfe07d44a11d35be15414ce64b544c67315c7. Do not erase earlier checkpoints, remove working features from the shared desktop or change the unrelated recovery draft. Do not modify this plan in the implementation handoff. Validate each independent task and commit immediately on local-01 with exact paths and command-local Git identity Codex / codex@local.invalid if none configured. Report commit and evidence per task. No remote operations or real H1.

## Review Triage Log

| Lens / item | Verdict and route | Checked evidence |
|---|---|---|
| quick 1 | medium / patch | Node reproduced false for “更新 PRD” and “请把简报的目标玩家改成儿童”. Both forms would dispatch instead of keeping the draft. |
| quick 2 | medium / patch | The common submit guard cancels “修改研究报告中的引用” before projectChildCheckpoint. gds_execution_state accepts feedback for a bound preview. |
| quick 3 | medium / bad_plan | Native filenames stay fixed. Only a successor currently accepts a chosen name. The verification row also covers the first save, so specify a per-task display name before dispatch. |
| quick 4 | high / bad_plan | Removed GDD candidate_refs in a disposal fixture. Both UX files still appeared. Scope and byte digest alone do not prove publication. |
| quick 5 | high / bad_plan | A malformed parent payload raises sqlite3.OperationalError in json_each before verification. An independent brief disappeared. See checks/6.1-source-review-37cbfe0. |
| quick 6 | medium / patch | Options change generation without increasing the revision. update() can absorb the import revision before events() compares it. The stale list currently takes precedence over a fresh read. |
| quick 7 | high / bad_plan | Editor unmount loses pending.current. A second save with a new UUID can create two revisions even though same-ID backend replay passes. |
| quick 8 | medium / patch | Edge matches hashes in every view but only checks origin names as an unordered pair and verifies their mapping via the final API. Add UI origin checks per version and compare persisted task identities around reload. Full OKR-4 remains cross-story. |
| quick 9 | medium / bad_plan | DesktopGateway inherits _BROWSER_ROUTES except local logins. ADR-0035 covers normal browser operations but the new artifact read/write contract needs an explicit scope record per AGENTS. No change to any running gateway or grant. |
| quick recheck 1 | medium / patch | gds_evidence_result and close_checkpoint supply a step and counted records. _verify_group only checks version fields. Enforce the existing modern receipt shape and test missing fields. |
| quick recheck 2 | medium / patch | A replacement receives a new task id. Name and thread joins currently stop at the initial child. Follow the existing scoped replacement linkage for the exact originating task. |
| quick recheck 3 | medium / patch | “请把简报改一下” falls through, “更新简报需要哪些信息？” matches and the legacy toggle unmounts the only guard. “调整为儿童” already matches. Preserve bound checkpoint feedback. |
| quick recheck 4 | medium / patch | A research task closed by retry exhaustion cannot be resumed but the reservation is still unique. Vacate the claim only for a provably terminal task without publication, keeping earlier receipts intact. |
| quick recheck 5 | medium / patch | guide.enable persists a choice before the name check on a skipped research project. Keep that choice unchanged on conflict using the existing chat and option validation. |
| quick recheck 6 | high / patch | Bodies over MAX_BODY produce invalid_request before any write. The editor leaves its journal locked. Check size before saving and handle definitive rejection without clearing uncertain writes. |
| quick recheck 7 | medium / patch | saved opens the new record without invalidating the older list request. Its late result may omit the just-added exact version. Invalidate that prior request. |

## Design Notes

Reuse immutable originals and publication receipts for all seven native workflows. Separate display labels from native filenames. Keep one service-side write path for manual revisions. No new model call is needed to verify editing.

## Verification

### Post-review evidence

- E06.1 candidate fe0d83bd9f39dae4b8778923b5a1e9817a5d23e3 supersedes the prior run for all patched behavior. All seven recheck items were fixed with separate local commits and regression cases. No skips. 84 service, 92 dependent consumer, 20 Studio, 45 controller and 1 packaged asset tests passed (242), with a repeatable build.
- The independent implementation and acceptance review used review-delivery-workflow stages 6 and 7. Scoped evidence and the five matrix rows are in logs/local01/workflow-build/checks/6.1-review-fe0d83b.json. Real paired desktop application and SQLite in Edge, with controlled model, native fork, clock, dropped receipt and login status. Verified ten views, exact origins, no additional dispatch and stable task and receipt identities across replay and reload. See logs/local01/verification/e06-1-catalog-3719e83d16c3436190b99fb819d1bd9d.json and logs/local01/workflow-build/checks/6.1-launcher-fe0d83b.
- Scope limits. The .pyw launcher used the normal ticket and an isolated Edge file opener. This does not claim a new Explorer double-click, real generation, a live gateway, migration of test drafts made on interim replacement builds, service deployment, creator H1 or formal export. The pending save journal is per tab. No new grant.
- 713e1b1b3bcd2dfb50901768b34d9be65cba5a00 E06.1 Require complete modern GDS receipt fields before accepting a publication
- be53efbc328eb0c1c9d8d75b772a132a96bd2654 E06.1 Trace explicit GDS replacements to their original display name and thread
- 2d1fff02cc7ad5070df6670912eb45d5ae7f5027 E06.1 Keep file target prompts active on both forms across Studio toggles
- 65a5137154544c97c2df8ea92363d630def4b285 E06.1 Free only exhausted unpublished research names and retain replay receipts
- 0a0476ab2dd9b8c088543e246af10b62318f5dd2 E06.1 Bind named research activation to the validated chat transaction
- bc524c5bc97bb471e0d7dc9a2c3fe5c913986c73 E06.1 Reject excessive UTF-8 revisions before journaling and unlock refused saves
- fe0d83bd9f39dae4b8778923b5a1e9817a5d23e3 E06.1 Retire pre-save catalog reads before opening the acknowledged revision

### Earlier verification

- Reviewed candidate 61809074534bf147227b2ab0816343b593d88f51. Confirmed 71 API, 92 consumer, 1 packaged assets, 18 UI and 42 controller cases with no skips. Rebuilding reproduced the tracked bundles. All evidence is scoped to the local working copy.
- Catalog and names: test_project_scope_exact_read_and_same_second_native_names, test_named_design_is_stable_across_checkpoint_and_scoped_replay and test_in_flight_request_blocks_another_claim_and_manual_name_in_the_same_project. Revisions: test_interrupted_commit_then_concurrent_replay_publishes_once plus test_tampered_parent_draft_or_publication_never_replays_as_valid.
- Missing targets and reopening: paired Edge 158.0.4370.45, logs/local01/verification/e06-1-catalog-fba3a0fb57ca4a7489294f62a5f750fe.json, 10 views. Three exact records, one publication after deliberate reply loss and explicit recovery, unchanged cursor 30 and stable task, session, checkpoint, result and publication fingerprints. Project boundary, initial name conflict and both composer guards exercised. Controlled adapters, no billable generation.
- Additional Windows launcher check at logs/local01/workflow-build/checks/6.1-launcher-6180907. The real Python launcher completed normal one-time pairing. Its desktop file association was directed to isolated Edge. No real user data, owner signature, live gateway or native model verification.

**Commands:**
- `python -B -X utf8 -m unittest workbench.tests.test_artifact_catalog workbench.tests.test_artifact_revisions workbench.tests.test_gds_execution workbench.tests.test_gds_sources`
- `npm --prefix workbench-ui run build` and `npm --prefix workbench-ui test`
- `python -B -X utf8 -m unittest workbench.tests.test_studio_assets`
- `python -B -X utf8 -m workbench.tests.artifact_catalog_edge`
- Use an isolated local workspace in Microsoft Edge. Compare the three IDs and contents across main threads, a branch and another project. Do not operate production data.
