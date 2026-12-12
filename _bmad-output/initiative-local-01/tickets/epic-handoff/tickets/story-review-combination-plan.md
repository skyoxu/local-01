---
title: 'E05.1 当前组合与待审资格'
type: feature
story_ticket: '1'
created: '2026-12-10'
status: built
baseline_revision: 'e7f61232b678a5e932b3464bccc3e517de1294e6'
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
  - '_bmad-output/initiative-local-01/tickets/epic-handoff/tickets/story-review-package-plan.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Traces:** E05-REQ-01 E05-REQ-02 E05-REQ-03 E05-REQ-04 OKR-1 OKR-3 INV-1 INV-2 INV-5 INV-8 INV-9

**Problem:** The review entry displays the current GDD and rule evidence. It cannot show the selected mechanics, pillar decisions, and visual and interaction evidence needed to evaluate readiness.

**Approach:** Extend the same authenticated CLI review observation so the creator can choose exact current evidence from the selected GDD. Report the complete chosen design combination and specific material and evidence blockers. Handle review differences, return and deferral, and the Edge entry in subsequent E05.1 subsections.

## Boundaries & Constraints

**Always:** INV-1 expose only scoped and verified evidence from the observed source and project. INV-2 report readiness for creator review only. INV-5 G1 must be applicable and pass. Other layers must pass if applicable or have current verified exclusion and a reason. INV-8 this subsection is read-only. INV-9 preserve source and result IDs plus exact original hashes.

**Never:** Guess the active result when more than one is available, combine different GDDs or projects, require an upstream library or a single main mechanic, substitute narrative/research choices for evidence, run a real model, sign H1, change C2 or its stash, change upstream or the Local 01 v8 acceptance scope.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E05-REQ-01 / INV-1 | Inspect a full composition | Current exact GDD, explicitly chosen extraction, one or more distinct mechanics, and pillar evaluation | CLI names selected mechanisms, scope and facts with their sources, selected pillar results and creator decisions, visual and interaction feedback from GDD or an explicitly selected native UX pair | Reject foreign, late, obsolete or duplicate selection keys |
| E05-REQ-02 / INV-5 | Current evidence | G1 and applicable G2–G4 pass or justified exclusions | Eligible if all material and pillar conditions are met | Ready stays false for stale, unverified, missing or unresolved evidence. Identify the applicable layer or item |
| E05-REQ-02 / INV-2 | Incomplete review | No extraction/selected mechanics, no pillar decisions, no cited visual or interaction feedback, or a core insufficiency | Enumerate concrete blockers. A branch with rule checks green alone remains ineligible | Never create a decision, implicit selection, or dispatch |
| E05-REQ-01 / INV-8 | Reopen composition | Same exact saved source evidence and creator's binding | Same composition and readiness result, reuses creator dispositions | No project modifications and no H1 operation |

</intent-contract>

## Code Map

- workbench/handoff_review.py, execution_cli.py — extend the existing CLI report without breaking the earlier source-only read. Optional exact result selectors and repeatable mechanic IDs; use current project/read transaction.
- workbench/handoff_evidence.py — add concise scoped query helpers; avoid copying verification logic. Call mechanics_state.history against the chosen source revision (including carried exact provenance). Exclude non-authoritative, historical and missing-source results. Keep only selected mechanisms, their verified fact citations, pending facts and scope. Interpretation where the evidence has no narrower scope is the selected GDD/source scope; display it explicitly.
- workbench/pillars_decisions.py, pillars_state.py — exact current SPINE source and evidence contract, use latest receipt per finding (without losing history of choices). A missing disposition, unspecified decision or insufficient substantive source stays blocked. Treat documented intentional tensions per the existing receipt rather than requiring adoption.
- workbench/design_portfolio.py — reuse source-cited visual and interaction/feedback evidence. Allow GDD material itself; only selected verified native UX pairs supplement it. Keep any selected original references.
- Keep candidate listing stable and explicit. Also handle new projects that have no execution tables without initialization.

## Tasks & Acceptance

**Execution:**
- [x] workbench/handoff_evidence.py — assemble exact current mechanics, pillar and UX evidence and explain blockers.
- [x] workbench/handoff_review.py, workbench/execution_cli.py — expose exact choices and selected review in the supported CLI path.
- [x] workbench/tests — run targeted regressions using isolated fixtures based on validated service evidence, including all matrix cases.

**Acceptance Criteria:**
- E05-REQ-01 / OKR-1: WHEN the creator supplies a valid explicit selection, the Windows CLI shall expose exact current review material with its evidence and dispositions across reopen.
- E05-REQ-02 / OKR-3: WHEN any material, applicable passing checks or pillar handling is missing, the CLI shall list the blocker and withhold review eligibility.
- INV-1, INV-2 and INV-8: WHEN other projects or older results are available, the service shall preserve isolation and return state without confirming or dispatching.

## Implementation Notes

Windows machine env [local Windows workstation], use strict attach if needed. Keep worktree C:/kaifa/local01 and branch local-01. Protect the uncommitted C2 draft and recovery plan stored in 21e7bb2b350eaa4a1a1471022164f9d1a691f5ed. Leave the change uncommitted for coordinating verification and the separate local commit. Record test logs under logs/local01/verification/. Do not start a real native executor.

## Plan Change Log

- The existing `review` entry accepts `--mechanics-result-id`, repeatable `--mechanic-id`, `--pillar-result-id` and optional `--ux-result-id`. Source-only review still lists choices without selecting a result.
- A single project observation reports the selected composition, latest creator receipts and their history, and specific blockers. Eligibility uses the established rule receipt and lineage.

## Review Triage Log

### 2026-12-10 — Review pass

- Verdicts: 6 findings — high 2, medium 4, low 0, false 0, maybe-false 0.
- [medium] [patch] BMAD, current source passages awaiting review were missing from eligibility. Scoped review and pending spans now retain their exact locators and unresolved passages withhold readiness.
- [medium] [patch] BMAD, discarding the only documented outcome could leave a mechanic ready. Lost known outcomes now block while verified constraint-only work remains valid.
- [high] [patch] BMAD, visual and interaction placeholder text could qualify. The qualification predicate now tests actual passages while preserving all excerpts for viewing.
- [medium] [patch] BMAD, source-only CLI calls were incompatible with an older running service. Such calls keep their earlier wire shape and accept an earlier GDD-only response.
- [medium] [patch] External stage 6, placeholders could meet the direction gate. Closed by the same predicate change with original-text and selected UX coverage.
- [high] [patch] External stage 6, an unselected mechanic could supply an unresolved prerequisite without blocking. Bound transitive dependency evidence now accompanies the selection and unresolved prerequisites block.

### 2026-12-10 — Repair recheck

- Verdicts: 1 finding — high 0, medium 1, low 0, false 0, maybe-false 0.
- [medium] [patch] A pending status with a trailing parenthesized note still passed the direction gate. A red/green check documents both Chinese and English annotated placeholders. Concrete direction text with an unresolved subordinate detail still qualifies.


## Verification

- python -B -m unittest workbench.tests.test_handoff_review workbench.tests.test_handoff_combination -v
- git diff --check
- The Windows CLI and affected portfolio, pillar, and rule suites passed 44 checks. The deterministic fixtures used an authenticated loopback service and saved evidence through existing local publication paths. See `logs/local01/verification/e05.1-design-combination.txt`.
- The existing mechanics projection, authority, and revision suites passed 48 checks. See `logs/local01/verification/e05.1-design-combination-mechanics.txt`.
- The final Windows candidate passed 18 focused tests with code diff hash and per-test output in `logs/local01/verification/e05.1-design-combination-final.txt`. Git diff check passed.

## Auto Run Result

Status: built

Current GDD review now includes the explicit mechanisms, SPINE findings and dispositions, visual and interaction evidence and readiness reasons. This subsection covers the service and CLI composition. Review comparison and decision persistence, the Edge entry, export, and creator H1 remain pending.
