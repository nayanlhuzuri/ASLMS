# list-search-case-lists (row 179): Sort By on the case lists

Merged 25 Dec 2026 as 2ded411 (squash of `feature/list-search-case-lists`), tag `feature/list-search-case-lists-done`. Round 2 of 4 of row 175's design.

## What changed
- Backend: allow-listed `sort` and `dir` (400 `bad_sort`, stable id tie-breaker, case numbers by type, number, year) on the case lists (inbox, custody, files, department cases, court-order search); Search sorts a hidden case by the next hearing it shows, not the raw date. No migration, no new endpoint.
- Portal: sortable headers, phone Sort By select, order line under the toolbar (`ListOrder.tsx`, `useListState.ts`).
- Tests: `backend/tests/db/test_case_list_sort.py` (endpoint x key x direction in pages), portal suite additions.

## Gates
- ruff check: all checks passed.
- pytest -q (one run, backend): 6076 passed, 3 skipped, 1:39:29. DB up.
- docker compose build: succeeded.
- Screen check (private network, web and uicheck images from the branch, run 20261225-1828): 329 routes and states, 1160 screenshots, 0 findings. Temporary containers, network and images removed; the shared stack was not touched.
- CI on main before the merge: success (run 51759237812). Design status approved; clean tree (owner files only).

## Review findings
1. Blocking: `/cases/search` `next_hearing` sort leaked a hidden department date through row position. Closed in f4f6eec: the key blanks a hand-entered or confirmed date the caller cannot see, with a test using `visible_only=false`.
2. Advisories (untested keys and views; the order line's "Best Match First" for CNR and case-number queries): moved to row 337.

## Deviations
None beyond those recorded in the design note. Guides catch-up is row 336.

## Load status
`aslms queue-status` did not answer within 120 s at merge time (court work was running); not recorded.
