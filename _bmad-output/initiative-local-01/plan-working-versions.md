---
title: Thread-bound working versions
type: feature
ticket: ''
created: '2026-12-24'
status: built
baseline_revision: '6199d6415411d0c8f83a1f9ff2511cd604c1411a'
route: full
route_source: auto
risk: high
review: quick
review_source: pinned
lenses_ran: [quick]
review_loop_iteration: 0
context: [_bmad-output/initiative-editions/initiative-editions.md, _bmad-output/initiative-editions/tickets/plan.md, docs/adr/ADR-0055-local01-editions.md]
---

<frozen-after-approval>

## Intent

**Traces:** FR1–4, CAP-V1–4
Keep one editable edition per main conversation. Make the owner visible and eliminate cross-version picking. Prove it with two conversations, independent edits and real Edge reloads.

## Boundaries & Constraints

**Always:** Retain verified originals and signed snapshots, explicit creator action, current project and operator checks. Keep conversation identity across refresh and child work. Separate source content, revision identity and derived evidence.

**Never:** Copy execution state, approvals, inherited revisions or chat during ordinary copying. Do not change production state or dispatch paid calls for tests.

## I/O & Edge-Case Matrix
| ID | Input | Expected |
|---|---|---|
| FR1 | Another thread has ready materials | Only owned current materials and checks are active. Research remains accessible. |
| FR2 | Blank or selected source in this project | Create once, allow naming, retain increasing number, copy independent Brief and GDD where present. Reject changed sources. |
| FR2 | Message fork | Carry only demonstrably available documents at anchor, warn on uncertainty. |
| FR3 | Brief after GDD | Refuse edits and restores. |
| FR3 | Save or restore GDD | Explicit invalidation warning, refresh workflow, suggestions and eligibility. Preserve ten prior saves. |
| FR4 | Wrong target, observer, stale tab | No write. Signed history remains readable. |

</frozen-after-approval>

## Code Map
- workbench/project_chat_activity.py register_task needs a first turn for pre-created project_chat_thread records. navigation.py exposes sequence.
- workbench/artifact_revisions.py append_revision and artifact_catalog.py query already replay immutable artifacts. Reuse these and scope source binding in delivery_tree.py and design_drafts.py.
- workbench/guide_inputs.py choices and delivery_selection.py active currently resolve project-wide. Ensure same owner reaches review, guide dispatch and preflight consumers.
- workbench-ui/src/live/Navigation.tsx, Studio.tsx, ArtifactCatalog.tsx and Delivery.tsx own version entry, editor and delivery. workbench/web/workspace.js bridges the existing browser transport.

## Tasks & Acceptance
- [x] E1 S1 workbench/working_versions.py and chat registration. Create, copy and support the first send.
- [x] E1 S2 workbench/artifact_revisions.py. Guard writes, append rollback, validate history in workbench/tests/test_working_versions.py.
- [x] E2 S1 workbench/guide_inputs.py and delivery_selection.py. Isolate guide and delivery with server-side consumption checks.
- [x] E2 S2 workbench-ui/src/live/Navigation.tsx and Studio.tsx. Create modal and summary editor.
- [x] E2 S3 workbench-ui/src/live/Delivery.tsx and web consumers. Remove alternate selectors, synchronize state and build.
- [x] E3 S1 workbench/tests/working_versions_edge.py. Verify interactive behavior and review applicable results.

**Acceptance Criteria**
- When a copied thread opens it shall show independent originals and no previous verification.
- When an earlier save is restored it shall create a new head without modifying its source.
- When a GDD edit completes the workflow shall recommend rechecking and retire prior evidence.
- When a user switches back the application shall restore the original edition.

## Implementation Notes
Windows target ccarenv_b64_Y2NhcmVudl82YjEwMDRkZjI3OTQ4MTkxYTYyY2IyZGUyYTdlYWFlMQ via environment_management.attach strict_match=true. Repository C:/kaifa/local01. Use runtime/venv/Scripts/python.exe -B -X utf8. Local commits git -c user.name=Codex -c user.email=codex@local.invalid commit --only on verified files per AGENTS. Preserve unrelated recovery plan. The BMAD build handoff explicitly permits bounded subagents for Studio and guide/delivery implementation if available. Keep frontend bundle generation centralized.

Suggested interface for consumers. Existing artifacts/list adds versions array with thread_id, title, sequence, brief and gdd IDs or null, brief_history and gdd_history arrays of ten prior IDs newest first. Existing artifacts/revise action create has operation_id, title, source null or {thread_id,brief,gdd}, returns thread_id. Actions edit/restore have thread_id, version_id, filename, sha256 and markdown or restore_id. Use the existing authenticated name and project_id. No fallback to foreign documents. Reuse existing artifact_revisions.append_revision without scheduling automatic verification on copy. Check downstream lineage dependencies, write checks and delivery consumers.

- E1 S1 9a02cb6f23fd6f86e2d406ad6c8b9939ddb35414 Numbered conversation creation, atomic copies, branch boundary and first send.

- E1 S2 f96e5991cba4fe3b38de1e2267dd6a6b395b1299 Scoped edits, stale-save rejection, lock and bounded restore. Explicitly request recheck after editing.

- E2 S1 e235fa77e00ab4614642da661c4638c50c6d114f Thread-aware guide, review, referral and evidence scope. Legacy compatibility recheck pending.

- E2 S2 11aafe7ca791a4042ffeaf6dd74bf4ca8d61d797 Studio version picker and editor. Secondary thread reopening, continuation, replay and foreign-turn rejection rechecked.

- E2 S3 1d63a206457ae57bc29cd56abf0548cccf22c26b Bound review, evidence, workflow indicators and recommendation actions. Rebuilt Studio.

- E3 S1 e6adecf457647d376ccc0b782ea248d029315ab9 Real paired Edge 158.0.4370.45 ran against a disposable workspace. Observer writes refused.

## Plan Change Log

- Review follow-up, same FR1–4. Exercise a note followed by a sibling save, compare original heads at acceptance and late publication, and revalidate interview stage material. Retain original edition numbering, detached copies, existing text limits, explicit rechecks and frozen receipts.

## Review Triage Log

| BMAD Quick | 结论 | 证据与处置 |
| --- | --- | --- |
| FR1 跨线程修订号 | high，修复 | 在 e6adecf 以 A 发布、保存项目笔记、复制 B 的顺序复现 A 的 guide 空列表和 historical。核验与流程应按该稿自身来源和修订号核对。 |
| FR3/4 生成中修改 | high，修复 | guide_inputs 只核实已选简报，gds_publications 只比对冻结原件；两者之间同会话手改不增加项目修订号。需要在派工及发布时校验接收的工作稿，保留迟到回执但不得替代新稿。 |
| FR1/4 访谈旧稿 | medium，修复 | project-chat-grill 仅传项目，服务接受未绑定的阶段任务。修订可沿用 task_id，必须核对会话和实际材料标识，避免从旧页发起模型任务。 |

Repair checks at 4ebc810
- FR1 b3fddf7 / f17d365. Regression test and actual Edge reopened the original after a note and a detached copy, including verified mechanism state. See a0422d6.
- FR3/4 4ebc810. Confirmed replacement requests and initial model-routed generation both retain the accepted working heads. Five generation tests, including late publication and successful unchanged generation.
- FR1/4 003d4c4 / 138bd73. Stage send and continuation include the owner. Exact eligible publication checked on the server. Old or missing ownership rejected while standalone history remains available.
- f74a51e. The old catalog test expected direct mutation of GDD. Verified read-only display and download for both working files, retained editable non-working artifact coverage.

- 06a8862. Finish concurrent check reads before a GDD save, suppress reads for retired heads, and allow the current source again after a failed write. Both paired Edge suites passed. See [verification](../initiative-editions/verification.md).

## Design Notes
Consolidate a single owner lookup over validated catalog rows, preserve existing project transactions and avoid projection by title. Support unassigned historical records for reading without inventing ownership.

## Verification
- python -B -m unittest workbench.tests.test_working_versions
- npm.cmd --prefix workbench-ui run build
- python -B -m workbench.tests.working_versions_edge
- python -B -m workbench.tests.working_versions_edge --note
