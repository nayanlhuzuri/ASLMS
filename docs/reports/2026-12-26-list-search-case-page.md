# list-search-case-page (row 181, round 4 of 4) - report, 26 Dec 2026

Merged to `main` as 3ee7ea7 (squash of 4 branch commits), tag `feature/list-search-case-page-done`.

## What changed
- Search (`q`) and order (`sort`, `dir`, 400 `bad_sort`) on the case page's tabs: hearings, listings, orders, documents,
  notes, remarks and movement (custody), applied on the server after visibility. Services touched include `notes.py`;
  backend tests in `backend/tests/db/test_case_tab_q.py`.
- Frontend: `TabSearch` control on every tab, the kit's updating state kept, messages and label rules, regenerated
  `schema.d.ts`; `caseTabSearch.test.tsx`; uicheck fixtures and three `case-tab-search` states.
- API reference regenerated (`docs/api/openapi.json`, HTML, Word). No migration, no table or column change.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q`: 6191 passed, 3 skipped (1:50:40).
- `docker compose build`: succeeded.
- Screen check (private network, temporary images, `web` built from the branch): run 20261226-0525, 336 routes and
  states, 1188 screenshots, 0 findings (751 s); frontend suite inside the check 1484 passed, 20 skipped.
- Tree clean apart from the owner's three files; design status `approved`; decisions-log entry and backlog row present.
- CI on `main` before the merge: success (run 51857660442).

## Review findings
- Advisory: several columns and dates of `q` not exercised in tests (documents' upload date, notes' written date, custody
  legs, timeline event date). Not fixed in this cycle; follow-up row 342 point 1.
- Advisory: API reference lists `bad_sort` for the timeline, which takes no `sort`. Not fixed; follow-up row 342 point 2.

## Deviations
None beyond the design note's own deviations list.

## Follow-ups
Row 341 (uicheck of the three states was run here with 0 findings; owner's browser check and the Sort By room remain)
and new row 342.

## Push
See the integrator's return: GitHub was unreachable from this machine at the time of the run (fetch failed after
21 s), so the push is left for the owner if it was refused.

## Load status
`aslms queue-status` was requested; output not available within the run's time budget.
