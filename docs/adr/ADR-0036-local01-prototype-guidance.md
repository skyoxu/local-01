# ADR-0036 Local 01 prototype guidance

Status: Accepted for Local 01 on 2026-12-16 following the creator's workflow decisions.

## Context

Independent creators need an explicit way to bring a text draft into a brief and to see the creative purpose of a verified prototype without another delivery gate.

## Decision

- The main composer accepts the existing TXT format. An explicit original draft action uses a repository-owned instruction file through the already scoped chat adapter. The creator can designate that completed reply as the first brief input in its owning thread. Keep the original, its analysis and the reviewed brief distinguishable. No installed GDS file, global skill or executor permission changes.
- Before the existing brief review, include the seed, player action, system feedback, tradeoff, two to four alternative decisions with tests, one loop and five scope answers in the same preview. The exact preview remains the only adoption target.
- A current G1 pass enables three advisory answers about experience, repeatable decisions and minimum mechanisms. G2–G4, handoff, H1 and export semantics remain unchanged. These answers cannot become verification evidence.
- A new browser check, including a browser save, schedules one isolated OpenCode analysis after G1 passes. A deliberate refresh of an existing eligible receipt requests fresh answers without appending to or mutating check history. Reads, navigation, page reloads, CLI checks and operation replays do not request analysis.
- Bind each analysis to the workspace, project, source revision and receipt. Apply ADR-0031 and ADR-0035 before dispatch, and recheck current evidence at publication. Only show the last verified output for the same receipt during a refresh or failure. Never transfer an answer to a different receipt.

## Consequences

A deliberate eligible refresh consumes model capacity. An unavailable provider or unsupported answer must not prevent editing or turn a local check into a failure. Existing receipts can acquire answers on the next deliberate refresh. Older approved brief content remains immutable.
