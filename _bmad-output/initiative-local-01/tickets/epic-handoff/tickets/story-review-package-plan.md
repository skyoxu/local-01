---
title: 'E05.1 当前 GDD 与规则证据'
type: feature
story_ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: '0131b729f8f377b1308b032e84cff52a5f76a799'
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
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** The creator cannot inspect the exact draft originals and rule evidence together after reopening. Binary references are listed but are absent from the captured originals used by the rule reader.

**Approach:** This independently checkable E05.1 subsection exposes the exact selected current GDD, related local inventory and the applicable layer evidence for the same observed project transaction through the normal CLI. The rest of the story subsequently binds mechanics, pillars and UX, computes comparison and eligibility, supplies the Edge view, and handles scoped return and deferral.

## Boundaries & Constraints

**Always:** INV-1 bind project and selected source revision, independently of project head. INV-2 require a human choice in the future H1 path. INV-5 distinguish persisted passing evidence from freshly computed previews or old evidence. INV-8 this first subsection reads only. INV-9 capture the original bytes and provenance in one observation for later reuse.

**Never:** E05-REQ-03/04 writes or E05.2 sign/export in this subsection, actor claims, first/latest-source auto-selection when several exist, Local 04 integration, new model requests, C2 modifications, or platform changes.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E05-REQ-01 / INV-1 | Select authority | Exact current source ID and revision | CLI shows correct project and distinct source/head revisions, GDD text and digest and referenced inventory, stable on repeated reads | Reject stale or foreign source without returning its content |
| E05-REQ-01 / INV-9 | Original attachments | Local referenced GDD text and binary attachments | Report text and both digests computed from the captured bytes, no workspace directory walk | Missing references appear as discrepancies in G1 evidence |
| E05-REQ-02 / INV-5 | Current verified layers | Stored receipt and same source, then referenced file changes | Applicable, excluded, pending and stale layers follow the existing evidence reader; stale checks do not count | Without a receipt the preview provides no passing evidence |
| E05-REQ-02 / INV-2 | Incomplete draft | No source selected | Current source choices and pending checks displayed with no H1 write or model call | Explicitly report selection needed |

</intent-contract>

## Code Map

- workbench/gds_sources.py: current_design_inputs and select_design_input. Keep service selection explicit.
- workbench/rule_check_documents.py: inspect_structure already safely captures exact referenced bytes with _capture. Add an opt-in observer on the complete resolved inventory from the same scan, including binary without supplying binary to G2–G4. No second path read.
- workbench/rule_checks.py: reuse the same source/current/lineage paths, sharing a transaction-level view function with the existing reader. Call it without nested transactions. Keep owned report shapes compatible. Live inventory without a receipt must not turn into passing evidence.
- workbench/handoff_review.py: service review read and shared transactional projection for later stages. Keep byte payloads private at this substep. Return selected original text, attached text and binary metadata, hashes and typed receipt fields in review JSON. Report selected current sources and missing evidence. Leave future H1 record unchanged.
- workbench/service.py: normal authenticated route outside execution dispatch. local01_cli.py and workbench/execution_cli.py: normal CLI review command, use project-scope lookup and verified user-facing service client.
- workbench/tests: add targeted tests for attachment capture and exact service/CLI boundary regression using isolated Windows workspace; no external provider.

## Tasks & Acceptance

**Execution:**
- [x] workbench/rule_check_documents.py, workbench/rule_checks.py — observe complete inventory alongside the existing validated evidence view.
- [x] workbench/handoff_review.py, workbench/service.py, workbench/execution_cli.py — present source and layer evidence in the ordinary CLI review entry.
- [x] workbench/tests — verify all matrix cases on isolated local data.

**Acceptance Criteria:**
- E05-REQ-01 / OKR-1: WHEN the creator opens the same source with the Windows CLI again, the report shall reproduce the exact material and separately identify the observed project head.
- E05-REQ-02 / OKR-3: WHEN no current passing check exists, the report shall show unsatisfied rule evidence.
- INV-8 / INV-2: WHEN the review is read or its material is absent, the operation shall produce neither an H1 decision nor an executor dispatch.

## Implementation Notes

Keep the current local-01 branch. The C2 change and recovery plan are safely held at stash 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed and must remain untouched. Leave this slice uncommitted for the coordinating thread to verify and commit. Windows-only requested environment [local Windows workstation], strict attach if needed. Use the existing localhost fixture pattern without launching a GUI. Save focused verification under logs/local01/verification/.

## Plan Change Log

- Use a read-only SQLite observation for `review` so the CLI lookup cannot initialize a recoverable project. The selected GDD, current source choices, project head, attachment inventory and rule evidence come from this observation.

## Review Triage Log

### 2026-12-10 — Review pass

- Verdicts: 2 findings — high 0, medium 2, low 0, false 0, maybe-false 0.
- [medium] [patch] E05-REQ-02 / INV-5. A changed attachment retained passing evidence at the reference level. Rule lineage now compares the resolved attachment digest. The CLI regression confirms a stale changed reference and a separately verified unchanged reference.
- [medium] [patch] E05-REQ-01 / INV-9. The attachment handle allowed concurrent writes during capture. Windows content protection now pins the observed bytes. A held writer produces pending unreadable evidence and succeeds once released.
- Independent stage 6/7 inspection mapped the original candidate to the subsection. It found no defect in that pass and recorded the evidence limits. The repaired candidate has 24 independently executed checks with named output and the candidate hash.


## Verification

- python -B -m unittest workbench.tests.test_handoff_review -v
- python -B -m unittest workbench.tests.test_rule_checks -v
- git diff --check
- Windows verification record `logs/local01/verification/e05.1-gdd-rule-evidence.md`
- Independent root verification: six focused checks passed, including five using the Windows CLI and a local authenticated test service. Git diff check passed.
- The repaired candidate passed 24 affected tests and Git diff check. See `logs/local01/verification/e05.1-gdd-rule-evidence-repair.txt`.

## Auto Run Result

Status: built

The Windows CLI can review the exact selected current GDD, its attachment inventory and applicable rule evidence through the authenticated project service. This result covers the first E05.1 subsection. Remaining E05.1 work includes the design combination, readiness, comparison, creator return and deferral, and the Edge entry. E05.2 and creator H1 are pending.
