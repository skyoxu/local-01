---
title: "E03.1 从中文 GDD 提取有出处的规则"
type: feature
ticket: 1
created: 2026-12-10
status: built
baseline_revision: 8b1241299f62eee9d8e6f6d5126fbdf535079588
route: full
route_source: pinned
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 5
followup_review_recommended: false
context: ["AGENTS.md", "docs/agents/12-execution-rules.md", "docs/adr/ADR-0011-windows-only-platform-and-ci.md", "docs/adr/ADR-0031-security-profile-host-safe-default.md", "_bmad-output/initiative-local-01/arch-spine-local-01/arch-spine-local-01.md", "_bmad-output/initiative-local-01/acceptance-contract.md"]
warnings: [oversized]
deferred:
  - summary: >-
      Positive OpenCode native measurement is not yet available.
    evidence: |-
      Authorized OpenCode provider returned HTTP 429. Only a real native response establishes success.
    location: >-
      OKR-1 alternate executor
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Traces:** E03-REQ-01, E03-REQ-02, E03-REQ-03, E03-REQ-04, INV-1, INV-5, OKR-1, OKR-3.

**Problem:** The Windows workbench accepts a GDD and runs selected executors. The creator needs a mechanism form with reviewable original wording and needs unchanged evidence to survive local GDD edits.

**Approach:** Add the explicit X-stage action for the initial or revised GDD using the sole selected executor, a schema illustrated with Chinese examples and service-side exact alignment. Retain original extraction history and reconcile affected facts and dependencies on an accepted edit.

## Boundaries & Constraints

**Always:** INV-1 binds browser, CLI, worker, result, and revision to the same project, workspace and selected immutable source. INV-5 allows only currently supported evidence to qualify. Keep executor and operation ownership, current recovery semantics, limited capabilities and the seven GDS identities. Use original decoded text and record offset units as Unicode code points.

**Never:** No new GDS skill, tool privileges, automatic approval, model switching, hidden paid configuration, fabricated facts, H1 signing or Local 02 work. E03.2 owns pillar critique and E03.3 owns G1–G4, DBT, RT and LED.

## I/O & Edge-Case Matrix

| ID | Scenario | Input / State | Expected Output / Behavior | Error Handling |
| --- | --- | --- | --- | --- |
| E03-REQ-01 | Official A2Z start row | Recovered or imported exact safe_dial text and creator focus M1 | M1 retains its row ID, trigger, conditions and initialization effect. A citation opens the correct original line, paragraph or row, offsets, short quote and revision | Reject invalid, foreign, ambiguous or invented citations |
| E03-REQ-02 | Chinese cross-paragraph loot | One TXT with separate trigger, cap, feedback and synonym referencing the same cap | One acquisition mechanism and one canonical capacity reference, with individual verified source facts and scope where known | Preserve truly independent player operations |
| E03-REQ-03 | Unresolved overflow or exceptions | GDD gives no destiny of the extra items | Identify pending choice without filling in a value. Separate explicit, inferred and creator-discarded entries | Unsupported output never becomes a verified original fact |
| E03-REQ-04 | Accepted title change followed by cap change | Same text except title and then one cap | Remap confirmed unchanged facts and offsets; mark changed facts and their direct or transitive dependencies for review; keep the old result | Competing edit, repeated request and stale worker cannot replace valid current evidence |
| INV-1 | Another project or GDD with the same revision | Unrelated selected ID or abandoned asynchronous request | Route denies foreign ID and projection binds the selected source identity | Preserve prior receipts |
| INV-5 | Lost or malformed result | Native evidence unconfirmed or structured output invalid | Show unavailable, paused or invalid with durable diagnostics; current claims remain justified independently | No silent retry or executor fallback |

</intent-contract>

## Code Map

- `workbench/gds_sources.py` `select_design_input` returns scoped immutable originals, including the generated primary `gdd.md` first. Use the selected GDD only; no inherited raw transcripts, companions or arbitrary files.
- `workbench/execution.py` `ExecutionIntent`, `ExecutionStore.register`, `_owned_attempt`, `complete` preserve idempotency and native ownership. Use a separate role and persisted source reference with no new public parent-delegation capability. Keep existing generic and GDS shapes readable. Place feature-specific code in new modules to stay within file size rules.
- `workbench/execution_runtime.py` `NativeTask` and `_execute` load the selected source, select its strict schema and use the recorded adapter once. Both receive the bounded JSON prompt. Only Codex applies the output schema natively. Use `design_projection.py` for the existing exact citation pattern.
- `workbench/projects.py` `submit_intake` and `workbench/intake.py` `store_source` expose the accepted revision transition inside the project transaction. `gds_sources.py` distinguishes input identities even at the same revision. Keep source history and reconcile exactly the corresponding accepted GDD lineage.
- `workbench/service.py` uses `EXECUTION_ROUTES` and existing local auth; `execution_cli.py` and `web/{index.html,execution.js,execution-history.js,gds.js}` implement native entry, source selection, history and safe text rendering. Use an isolated JS module or concise hooks, preserving same-project request guards.

## Tasks & Acceptance

**Execution:**

- [x] Slice A. Add scoped extraction and evidence projection in `workbench/mechanics.py` and related execution/native hooks. Expose `local01-extract-mechanics` in the standard CLI and a GDD-specific browser action using the existing authenticated service. Accept only an exact current selection. Provide source navigation and show verification state. Add targeted regression coverage in `workbench/tests/test_mechanics.py`. Verify at actual Windows CLI and Edge, then commit the independently verified slice before beginning B.
- [x] Slice B. Implement title-only preservation, dependent invalidation and history in a feature module via `workbench/projects.py` and `workbench/execution.py`, with the workbench and CLI reading effective status and historical evidence from the same service. Use current text spans to rebase, keep changed/ambiguous evidence out, and prevent crash/race publication under a different source. Verify current UI plus revision and concurrency regressions, then commit locally before the next Story.

**Acceptance Criteria:**

- E03-REQ-01, OKR-1: WHEN the creator triggers extraction on the first formed or changed GDD, the normal workbench or CLI shall dispatch only the already recorded project executor and return individually sourced trigger, conditions, results and constraints.
- E03-REQ-02: WHEN separate sections describe one operation and refer to the same documented quantity, the workbench shall show one mechanism with one quantity identity and cite the separate statements.
- E03-REQ-03: IF the document leaves a consequential rule detail unresolved, THEN the workbench shall display the unfilled decision separately from sourced facts and retain any creator discard with its origin.
- E03-REQ-04, INV-5, OKR-3: WHEN a new GDD is accepted, the workbench shall revalidate unchanged anchors and only require re-extraction or revisit for affected facts and dependent evidence, with historical locations and new/edit/withdrawal visible.
- INV-1: IF the selected document, exact operation or confirmed native task no longer belongs to the intended scope, THEN the service shall reject a foreign write or report the original result as historical.

## Implementation Notes

- Slice A: 299d443048bc700c5664c93c9ab9fc2d4e671498, source-bound extraction.
- Slice B: 05649f2c1e68674563e7986051453d7698d0a207, revision reconciliation.
- Windows test command executed 90 cases, exit 0, and all modified JavaScript passed syntax checks. Native Codex plus the Windows Edge workbench provide independently inspectable receipts in logs/local01/verification/story-mechanics-native-0B7nVf/. OpenCode remains pending under the existing provider limit.

- Audit repair candidates: 62d1241 (row and quantities), 5b77998 (source lineage), 95e294e (targeted revision review), and 58cefdc (exact history and dispositions). Real receipts are in logs/local01/verification/story-mechanics-native-rF9xPS/.

- Second audit repairs: d91f2fc (source authority), 99a91bd (authoritative successor), e51c354 (connected changes and withdrawals), c355c18 (independent row roles and overlapping evidence). Current native receipts are recorded in the main review log upon finalization.

- Behavioral repairs: 00a1c9e (focused row and duplicates), abb4bb0 (partial withdrawals and connected scope) and a83ee9c (correlated replay and bounded context).

- Scoped coverage repairs: 48c9655 (row syntax and table lineage), a1b9d5f (accepted coverage and pending spans), 5f15138 (test size). All 119 cases passed on Windows.

- Final scoped corrections: adc5e44 (combined row and prose edits and captions), 5ef3061 (rule operators and mode scopes), 09d023d (historical pending source). Author Windows run passed 123 tests.

## Plan Change Log

### 2026-12-10 — First audit repairs

Preserve original receipts, exact Codex and Edge evidence, existing ownership, strict current-vs-historical separation and the two verified local commits. Re-derive affected paths by forward patches so those verified slices remain in Git history. Resolve all verified findings above. Keep each independently verifiable repair as a separate local commit, after whichever real or targeted tests prove that slice.

**Repair 1.** In `workbench/mechanics.py`, use known Markdown row cell roles for the focused rule, keep headers as context and require the applicable field be supported by a substantive citation inside the selected original row. Reject identical rule spans across duplicate mechanisms and conflicting canonical IDs that claim the same authority. Strengthen targeted and real CLI/Edge assertions, including all four M1 clauses and a fourth separate Chinese synonym paragraph. A short focused M1 call may be used against the whole exact source with no expected excerpt in the prompt.

**Repair 2.** In `workbench/mechanics_revisions.py` and its callers, bind lineage explicitly at accepted GDD edits. Allow a current selected immutable source ID to be named from the standard CLI and workbench import/edit operation. Without it use only an unambiguous accepted TXT or recovered source. Avoid promoting generated evidence implicitly. Include the source identity in the idempotency and stale checks; retain all earlier captures. Remap unchanged complete paragraph or row anchors with revised offsets and original-scope history. Keyword equality alone does not validate a semantically changed cited paragraph. Record affected/new/withdrawn text anchors, affected dependents and current evidence. Implement a targeted invocation that takes changed/review-required source sections and inherited record context, preserves verified independent facts, and checks the exact terminal project/source identity before projecting that result; explicit focused row and first GDD extraction still work. Validate inserted scope and resolved unknown, nonselected generated draft, explicit generated edit, only-title preservation, changed cap and a late result. Inspect mutation tests before setting gates.

**Repair 3.** In `workbench/execution.py`, `execution_cli.py`, `mechanics_state.py`, and web history modules, expose an actually stored intermediate source/revision projection by exact historical selector and refresh already-visible results after a creator disposition across clients. Provide compatible default latest and original views, preserve bounded responses, use current verification rules for future evidence consumers. Emit no repeated event on successful idempotent retry. Test authorization, lagging/wrong project events and revision consistency.

Do not exercise creator H1, change account configuration, treat deterministic fixtures as native output or treat the prior OpenCode 429 as a model success. When tool permissions block an action record the actual diagnostic and continue unaffected work. Capture evidence under `logs/local01/verification` and return exact file paths.


### 2026-12-10 — Second audit repairs

Preserve proven lanes, committed history, previous evidence and exact scope. Keep modifier changes narrow and independently test/commit them before starting next. First address source authority and browser observed revision. Then address inherited dispositions and unresolved cross-paragraph/withdrawn material, preserving no blind retries or model fallback. Finally, close concrete row field and duplicate spans checks. Implement the smallest valid protections, including repeatable tests and actual workbench evidence when the previous fixture did not observe the branch. The unchanged GDD rule and title-only rule remain independent from an unrelated edit. New incompatible material must not silently leave affected records green. Broad language-wide semantic judgments remain candidates, with reviewable original excerpts and honest limitations.

For disposition, existing creator records remain authoritative and human-authored. Preserve per-snapshot historical state and ensure a currently effective targeted child cannot contradict a current creator action on the same inherited fact. Bind authority publication/checks transactionally. In the targeted path, verify coverage of pending changed material and support a checked withdrawal when a source anchor was actually removed, while keeping unsupported or ambiguous text pending. Use documented source/section structure, explicit parameter links/aliases and overlapping citations to narrow affected statements. Do not manufacture numerical decisions.


### 2026-12-10 — Behavioral boundary repair

Preserve verified lineages and local receipts. Implement the repair findings below as three independently validated changes: focused-row scope and classification plus duplicate spans; changed evidence, connected coverage and partial withdrawal; exact lost-receipt replay and bounded evidence context. Verification must exercise explicit negative cases, then each repair is committed locally before the next one. Reuse standard replay/receipt logic and existing host restrictions. Do not broaden the scope of unrelated sources or fixtures. Record native receipt and consumer proof distinctly from deterministic rejection tests.


### 2026-12-10 — Scoped coverage repair

Re-derive only the paths specified by the latest eight Quick findings and the precise external quantity case. Preserve all prior verified commits. Keep row syntax and focus lineage as a separately tested local slice, then pending span/scope commitments as a separate tested slice, then isolated test-file size correction if needed. Preserve citation semantics and show actual remaining pending evidence. No broad classifier rewrite or speculative new surfaces.


### 2026-12-10 — Final scoped corrections

Preserve all prior original-source authority, bounded contexts and verified local commits. Address the five confirmed findings in the last Quick review with minimal existing patterns. Validate and commit exact focused row plus connected material/caption identity, then operator coverage plus distinct plain TXT scope, then historical display. Keep code file size within project rule. Record real terminals and isolated fixture status. No change to GDS, OpenCode or H1 authority.

## Review Triage Log

### 2026-12-10 — Review pass
- verdicts: 7 findings — high 4, medium 2, low 0, false 0, maybe-false 1
- findings:
  - `[high]` `[bad_plan]` Unaccepted generated material can supply a successor without explicit lineage. The max-revision selector and predecessor fallback make this reachable. Bind edits to an exact selected immutable GDD, with accepted-only implicit fallback.
  - `[high]` `[bad_plan]` The selected A2Z row can validate using only the table header. Verify substantive target-row evidence by antecedent/effect and enforce the actual fixture's four positive clauses.
  - `[high]` `[bad_plan]` Duplicate spans and authority across model keys can yield two mechanisms and two quantities. Add deterministic duplicate authority checks and verify one actual cross-paragraph group, including absence of a duplicate.
  - `[high]` `[bad_plan]` An unchanged line can acquire a conflicting neighboring scope and an unanswered item can stay current after an answer is added. Use the complete paragraph or table row and a bounded targeted revision operation with old verified facts and changed material.
  - `[medium]` `[bad_plan]` Saved intermediate offsets cannot be retrieved. Return a selected intermediate revision through the existing result entry with isolation and an Edge control.
  - `[medium]` `[patch]` A creator disposition changes the persisted state without publishing a task update. Emit one scoped update for a new disposition and cover already-open readers.
  - `[maybe-false]` `[defer]` Codex native evidence does not establish positive OpenCode measurements under the known provider 429. The exact gap is observed; whether it is a defect in this implementation is unverified. A positive authenticated OpenCode provider response would settle it. The weak A2Z checks in the same report are verified and corrected under the target-row finding.

External A stages 6 and 7 on `05649f2c1e68674563e7986051453d7698d0a207` identified three P1 issues shared with the Quick review: table-row evidence, contextual revision checks and selected-source lineage. An independent P2 showed that rebased citations leave `input_scope.line` stale; recompute it or label that scope as immutable original context. Acceptance was partial. Strengthen the native Chinese fixture with a separate fourth paragraph that aliases capacity. The existing authentic receipt demonstrated original M1 four clauses, a three-paragraph extraction, preserved title-only evidence and capacity invalidation, with earlier failed attempts kept.


### 2026-12-10 — Repair review
- verdicts: 7 findings — high 4, medium 3, low 0, false 0, maybe-false 0
- findings:
  - `[high]` `[bad_plan]` Unadopted candidate with a higher base revision still makes accepted GDD evidence historical. Preserve the current accepted source separately from current candidate selections; prove open/submit/history behavior after unrelated chat and candidate completion.
  - `[high]` `[bad_plan]` A completed targeted child and its originally selected parent can keep conflicting current states after a disposition. Native two-client evidence reproduces it in the saved v4 task database. Define an authoritative lineage successor for a confirmed targeted result, keep old parent evidence viewable as historical, and reject stale-write attempts, or share a single effective disposition across both live copies using source provenance and events. Cover the exact successor/older-view race.
  - `[high]` `[bad_plan]` Inserted contradictory scope in a separate paragraph can keep an old authority green and cannot recheck it through a locked merge. On the edited source, account for newly inserted connected facts using original anchor context and bound scoped evidence. Never clear pending lines on an empty/insufficient output. Required initial fixture distinguishes the same scope from separate independent rules.
  - `[medium]` `[bad_plan]` A source with all rule text removed cannot close the targeted change. Preserve history and allow an evidence-grounded withdrawal based on missing complete anchors; do not advertise a model recheck with zero material and no viable action.
  - `[medium]` `[bad_plan]` Overlapping shortened/expanded quotes escape duplicate mechanism matching. Compare same source/field ranges, and normalize identical grounded authority values where meaning is demonstrably equal, without merging genuinely independent actions or scopes.
  - `[high]` `[bad_plan]` Focused M1 can conflate condition with trigger and mark initialization as feedback. Require independent trigger and result role for the actual supported M1 row from original cells, and keep condition/effect distinctions for other applicable rule rows. A2Z data stays verbatim.
  - `[medium]` `[bad_plan]` Polled GDD can become selectable before the project's observed revision is updated, causing edit rejection. Bind form submit to a consistent validated project/current revision and retain scope/operation checks.

External A candidate `58cefdc48794c291daad6073e68a1c39c74c14ba` additionally confirmed that new changed paragraphs must retain pending review until covered, and unrelated map edits must not reclassify an unrelated overflow decision. Existing selected-source, table-heading and row-line changes had real positive proof. The 97-case Windows run and native three-execution evidence provide partial verification. Isolated harness text is test data, including the explicit overflow answer and the fixture-only reason for the discard.


### 2026-12-10 — Second repair recheck
- verdicts: 8 findings — high 3, medium 3, low 1, false 0, maybe-false 1
- findings:
  - `[high]` `[bad_plan]` Focused rules lose field validation during targeted revision review. The revision scope uses a different shape, and the merge can republish misclassified replacements. Apply the same row-specific proof to the merged current facts at the refreshed row.
  - `[high]` `[bad_plan]` An ambiguous focused identifier unexpectedly dispatches the full GDD. Report the ambiguity and ask for a disambiguating row reference through the already available source/focus input. Do not silently widen the requested task.
  - `[low]` `[bad_plan]` Identical operations or quantity authority can repeat in separate paragraphs under duplicate generated identities. Treat clearly identical cited operation wording or authority within the same scope as a duplicate, keeping separate same-name mechanics where original scope differs.
  - `[medium]` `[bad_plan]` When only the last evidence-bearing anchor for a rule is provably deleted, prior fact can stay pending forever. Close a genuine partial withdrawal in current evidence with history. If another anchor remains or the text was edited and its replacement is unknown, preserve pending review.
  - `[medium]` `[bad_plan]` When one of several anchors changes, independent surviving in-scope anchors may disappear from the reread prompt. Preserve those exact locations for model context and revalidation, without counting the affected fact as current until verified.
  - `[high]` `[bad_plan]` The same start can reach the model twice after a lost browser receipt if an unrelated chat advances revision. Keep the pending request's original ID and revision for an explicit retry with unchanged source and focus; continue checking intentional new requests against current project state.
  - `[medium]` `[bad_plan]` Projected whole-line context is repeated per citation and old snapshots can amplify a small validated payload beyond usable size. Reuse or bound evidence context without losing Unicode exact offsets, source identity or available original text. Test realistically long multiline input with repeated short citations.
  - `[maybe-false]` `[defer]` The alternative OpenCode native measurement remains pending under provider HTTP 429. This does not demonstrate a local product fault or authorize any account change. Existing native Codex observations are scoped to that executor.

External A additionally confirmed a connected-scope coverage hole on `c355c18b1865707352c4a4551eabc5801dade5f7`: putting the new scope into a proposal for an independent map mechanism can currently clear global pending lines while publishing a superseded cap. Require each connected scope citation to be applied to its affected mechanism or quantity before treating the old record and its dependents as reviewed. External review also confirmed a browser P2 in this same surface: when polling already displays a newer observed revision, fresh chat must use that revision as fresh TXT does, while a confirmed retry preserves its original envelope. Retain pending evidence for other scopes. Genuine Codex applied the connected warehouse scope correctly. External review confirmed 104 terminal cases and four verified slices, while requiring these fixes before concluding current implementation review.


### 2026-12-10 — Behavioral repair recheck
- verdicts: 8 findings — high 4, medium 3, low 0, false 0, maybe-false 1
- findings:
  - `[high]` `[bad_plan]` A focused recheck filters out a newly introduced connected limitation outside the row. Preserve and include that bounded pending material; strict role validation still applies only to actual row claims.
  - `[high]` `[bad_plan]` A rejected or withheld fact can incorrectly consume some pending spans. Count covered spans only from persisted accepted facts, conservatively leave all those claims pending when not committed.
  - `[high]` `[bad_plan]` Repeated edits to the same line can discard unresolved text from the first edit. When pending content cannot map exactly, keep the surviving edited anchor pending.
  - `[medium]` `[patch]` Valid Markdown table's optional trailing pipe currently causes its final field to be discarded. Split both styles without changing quote offsets.
  - `[high]` `[bad_plan]` Current focused lookup may silently choose a same-named row in an unrelated table. Require demonstrable table lineage and make a removed row historical; allow exact explicit re-selection for a genuinely different table.
  - `[medium]` `[bad_plan]` Known-good source scopes in plain TXT are not recognized by repeated identical phrase comparison. Use complete paragraph contextual evidence or a Markdown section to distinguish explicitly scoped independent actions. Reject actual duplicate proposals with the same authority.
  - `[medium]` `[patch]` Test module reached 456 lines. Move cohesive regression class(es) into a separate test module within the standing size guidance. Preserve case execution counts and paths.
  - `[maybe-false]` `[defer]` Positive model evidence remains unavailable for OpenCode because the authorized provider returned 429. Native receipt or platform recovery would settle this evidence limit; retain the authentic Codex measurements.

External A confirmed previous P1/P2 fixes and identified that the same mechanism may have two distinct quantities. When a changed clause targets a known quantity, do not let a different explicit quantity in the same mechanism satisfy that claim. Add a close counterexample with backpack vs stack capacity. Protect shared/lack of explicit quantity only when scope truly applies. Current verification evidence included original focused correction, partial withdrawal, same-operation replay and 111 running cases. No formal acceptance decision was made.


### 2026-12-10 — Scoped coverage recheck
- verdicts: 6 findings — high 3, medium 2, low 0, false 0, maybe-false 1
- findings:
  - `[high]` `[bad_plan]` Same edit of a focused row and its connected prose drops the prose because already-review-required facts are skipped. Preserve prior evidence only as authority matching context, combine both pending origins, and cover the exact row-plus-prose test.
  - `[high]` `[bad_plan]` A table named by an ordinary caption can change identity without changing heading/header signature. Include stable immediate non-Markdown captions where present, preserve the old table result as historical on a derived different caption, and allow explicit fresh selection.
  - `[high]` `[bad_plan]` Comparison/operator-only change is not counted by alphanumeric filtering. Use one shared meaningful-span predicate that includes rule operators and preserves punctuation that affects rule meaning. Add a capacity comparator regression.
  - `[medium]` `[patch]` Deduplication misses explicitly distinct mode labels in plain TXT. Include supported mode captions in paragraph scope and verify distinct/identical scope examples.
  - `[medium]` `[patch]` Stored historical pending excerpts are hidden by the UI, while read API already returns them. Render them in historical view as historical evidence and keep actions restricted to the current result.
  - `[maybe-false]` `[defer]` OpenCode remains missing a positive native response because the authorized provider returned 429. Codex/Edge outcomes are established. No change to permitted account settings.

External A on `5f151384a7993be944cac044e8f216463214e12f` confirmed the same-mechanism wrong quantity fix, previously withheld and repeated spans, bounded current table evidence, and 119 Windows executions. No further confirmed issue in its scoped prior findings. The remaining Quick items above require separate repair and verification.


### 2026-12-10 — Final scoped recheck
- verdicts: 4 findings — high 2, medium 1, low 0, false 0, maybe-false 1
- findings:
  - `[high]` `[patch]` Across consecutive focused edits, authority matching can lose the prior excerpts before the connected new scope arrives. Preserve prior excerpt text only for already existing impact matching. It must not be presented or counted as current proof. Test the exact two-edit ordering.
  - `[high]` `[patch]` Deleting an essential content word without a replacement does not yield a changed span. Keep the surviving affected line pending when meaningful words were removed, and test a deleted negation.
  - `[medium]` `[patch]` A declarative answer can be shown as an open question. Require terminal question punctuation for generated open details while preserving clearly marked inference and source-backed facts. Include actual malformed response regression.
  - `[maybe-false]` `[defer]` Positive OpenCode terminal receipt remains pending due to existing provider limit. All observed successes are scoped to the native Codex and Edge workbench.

External A candidate `09d023dbf8321541af32b360879b86fbfdad18ba` re-inspected the final scoped corrections, historical selection and authentic evidence with no confirmed defect in those previously raised paths. Stage 7 supports Codex CLI and Edge handoff evidence, with owner H1, OpenCode and Explorer external gates still pending. Root verification executed 123 tests, JavaScript syntax and Git checks successfully.

## Design Notes

The original Library v8 SHA-256 is `e8f550cb487cbceb5186c1031d76752f662f6614fcab5464db4a5e85eac637e4`. §2.6, §4 and §6.3.1 establish the native entry, method and test. Use LangExtract's example-driven extraction and deterministic alignment method with a Chinese toy example. Mark method adaptation plainly and record actual reused files, pin and license if any code is incorporated. The selected provider remains the installed workbench adapter. A2Z B.2 identifies vocabulary, row facts and validation. [LangExtract example](https://github.com/google/langextract/blob/0c2cd083f42a4ea5a38fdf6b135eca5e405cc271/skills/langextract-usage/examples/relationship_extraction.py) · [LangExtract resolver](https://github.com/google/langextract/blob/0c2cd083f42a4ea5a38fdf6b135eca5e405cc271/langextract/resolver.py) · [A2Z rule extraction](https://arxiv.org/html/2609.39564v1#A2.SS2)

Use original text, stable model-facing block/line IDs and exact short quote validation within the prescribed location. The service calculates offsets and digest. Reuse across revisions only if the complete provenance anchor remains uniquely mapped in that lineage and dependency closure permits it. Scope/links and reason for review should remain visible. If text exceeds supported native input, report the actual bound rather than silently omit source. Use isolated test directories under `logs/local01/verification`, no git worktrees. Local commits contain only each verified slice and reference applicable Story, AD and ADR identifiers. Keep owner H1 and actual E02 OpenCode/Explorer gates pending and separate from this test.

## Verification

**Commands:**

- `python -B -m unittest discover -s workbench/tests -v` with evidence for each matrix row. `node --check` for changed JS and `git diff --check`.
- In an isolated test workspace, use `python -X utf8 -B local01_cli.py --workspace <fixture>` to create/open the project, set its executor to existing Codex, submit exact originals via `import-txt` or recover a verbatim `gdd.md`, invoke the new command, poll `events` and read `parent-result`. Use the test-only selected Codex configuration and previous native verification harness pattern. No host or credential change. Independently check the pinned A2Z file under `logs/local01/tooling/a2z/74343b5fa8522b4167a355bedbe8c004cb7450e2/gdds/small/safe_dial.md`, SHA-256 `6fa64ef2ee61702bd00bdd4dc0203c13a1f169626fb7c1671ad5b5047224d15d`. Observe M1 at line 82 using slice of decoded text, without giving the model the expected quote.
- Open the real Edge workbench using its normal local browser ticket as in `logs/local01/verification/story-intake-edge.cjs`. Import and extract a Chinese TXT with a trigger, upper cap 10, feedback, capacity synonym, pending overflow and an unrelated action. Open a source citation. Apply title-only then cap 12 edits and verify unchanged references, changed status, dependent status and old source history at that entry. Native observations and separate deterministic fixtures must be labeled. Stop test services after gathering evidence.

## Auto Run Result

Status: built

The Windows workbench and CLI dispatch one recorded executor for the selected GDD, display sourced mechanics and unresolved questions, revalidate affected evidence on accepted edits, retain historical excerpts, and apply creator decisions to the authoritative result. Implementation candidate `dc7c0dfd921a8a279301bb17a6a816c9b75b6f46`.

- `workbench/mechanics*.py` and `workbench/execution*.py` bind extraction, exact source positions, affected spans, directed recheck, lineage and replay.
- `workbench/{projects,intake,gds_sources}.py` connect scoped accepted edits. `workbench/web/` exposes editing, dispatch, citations, history and preserved receipts.
- `workbench/tests/test_mechanics*.py` covers ordinary and adverse scoped behavior.
- BMAD Quick independently reported findings, classified in this plan, with verified forward commits. Final three patches `ec6e92e`, `dff6f1f`, `dc7c0df` were checked again by external A. No additional follow-up recommended for these patches.
- 127 Windows tests ran and passed, four browser scripts passed syntax and the baseline diff check passed. A fresh real native Codex CLI checked the four M1 clauses. Real Edge and Codex checked the four-paragraph Chinese sample, exact source location and open overflow question. Separate real Edge and CLI receipts cover historical evidence, associated prose, comparator edits, partial withdrawal and operation replay.
- The authorized OpenCode provider returned 429 in earlier native checks, so positive OpenCode measurement remains pending. Physical Explorer double-click and Retry and creator-owned H1 remain separate.

[Final native receipts](../../../../../logs/local01/verification/story-mechanics-native-BAlDD2/result.json) · [Final Windows regression](../../../../../logs/local01/verification/e03-mechanics-dc7c0df-tests.txt) · [Scoped review log](../../../review-log.md)
