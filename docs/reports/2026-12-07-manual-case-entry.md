# Manual case entry (row 295, round 3 of manual case entry)

Merged 9 Dec 2026 as 60f6432 (squash of `feature/manual-case-entry`), tag `feature/manual-case-entry-done`.

## What changed
- Migration 0046: case entry tables with versions, lookups and matches, `case_chain_links`, `orders.source`; function `cases.enter`; reference rows.
- Lookup local first, then by court family (District Court lookups held until round 4); save-and-claim (`via_entry`), the duplicate stop and Ask the Holding Department (keyed on the asker's own `held_elsewhere` lookup).
- Edit Entry with history, Update After Hearing, the next-hearing projection (re-projects only when the date changes or the status changes; archived uploaded orders ignored).
- Uploaded court orders read by the order parser, reaching the Case Assistant and SourceTrace queue, cited "Uploaded by"; order-check list tolerates orders without a number.
- Manual cases take no first fetch and no data gap; Edit Entry works after a hearing date has passed.
- The case chain and its suggestions; the Insights entry group (reader version 3).
- Frontend: regenerated `openapi.json` and `schema.d.ts`, labels and enum codes only; no screens (round 5, row 297).

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, removed afterwards): 5317 passed, 3 skipped, 2:27:07. The skips are non-database (POSIX shell, POSIX permissions); no database test skipped.
- `docker compose build`: succeeded.
- Screen check on a private network against a `web` image built from the branch (`tmpmce-*`, all removed): 1024 passed, 16 skipped, findings.json empty.
- CI on main: last run `success` (Secret scan, 7 Dec 2026). `git status` clean for tracked files on the branch; design note status `approved`; decisions-log entry and backlog row 295 present.

## Push
See the integrator's return: pushed after the backlog commit; the CI run address is returned with it.

## Review findings and how they were closed
Three review rounds plus a re-review of the extra fix round (7 to 9 Dec 2026). Closed in code and tests:
- Sunday first-fetch sweep, Data Gaps and the load report no longer pick up manual cases (34820e7).
- Edit Entry after a passed next hearing; archived uploaded orders end their readings; the projection removes a cleared or disposed date; a later manual date wins over a passed order date; Edit Entry re-projects only on a change (34820e7, e202fa2, 6c47ff5, 357037c).
- Uploaded orders in the Case Assistant corpora and SourceTrace queue with "Uploaded by"; `GapOrderCheckOut.order_no` optional (1f2459f).
- Ask the Holding Department keyed on the asker's lookup, not a case id (5982e26).
- District Court lookups held until round 4 (e202fa2): the District Court order, rolling refresh and status routing is row 296; deploy rounds 3 and 4 with that in mind.

## Deviations
Recorded in the design note's round 3 sections (`docs/design/manual-case-entry.md`).

## Follow-ups
Row 306 `manual-case-entry-followups` holds the advisories left open (court change and the re-check ladder, a re-entered earlier manual date answering 409, search showing typed parties of a case the viewer cannot open (owner decision), reports' provisional count, `origin` search, chain suggestions cost, typed-CNR collision answer, `aslms case-entries status`, others). No new row added.

## Load status
`aslms queue-status` (9 Dec 2026): order_pdf done 346,165, pending 61,157, skipped 10; status_batch done 6,235, failed 1, skipped 10; masters done 1 (other lanes cut from the tail of the output).

The feature branch was kept: `git branch -d` refuses a squash-merged branch.
