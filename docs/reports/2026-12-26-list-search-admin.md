# Report: list-search-admin (row 180), 26 Dec 2026

Search and Sort, round 3 of 4 (design `docs/design/list-search-admin.md`). Squash-merged onto local `main` as
c21059f; tag `feature/list-search-admin-done`. No migration, no seed change.

## What changed
Search (`q`) and allow-listed sort on Administration and the other pages: Users, Designations, Offices, Tickets,
Audit Log, Assistant conversations, the Data Collection lists, System Health Court Calls and the court-search answer
(74 files: routers, services, API reference entries and regenerated reference, kit toolbar use, tests). The fix round
(103b94e to 3425d76) closed the three screen-check places (Court Calls Failed Only on the box line, the Assistant's and
the Precedent Notes columns keeping one track no wider than their column, Tickets' default order marked on Age) and the
reviewer's four advisories: (A) tests, (B) Tickets `defaultSort`, (C) `collect.request_detail` answers `total_all` with
`q` and no item rows, (D) `data_load._review_case_matches` compares the case by primary key.

## Gates (branch head 3425d76)
- `ruff check .`: All checks passed. `ruff format --check .`: 734 files already formatted.
- `pytest -q`: 6,117 collected. A serial run was started and stopped at 5% after 20 minutes (about 5 hours projected;
  its processes were stopped by the integrator) and replaced by 8 parallel file shards, each on its own test database:
  1,406 passed (8 s) + 673 + 671 (2 skipped) + 673 + 672 (1 skipped) + 673 + 673 + 673 = 6,114 passed, 3 skipped,
  0 failed.
- Frontend: `npm run lint` clean; `npm run typecheck` clean; `npx vitest run --maxWorkers=4`: 138 files, 3,591 passed.
- `docker compose build`: succeeded (no `up`; shared stack untouched).
- Screen check: the developer's run `20261226-0301` (scratchpad `uiout180fix`), 1,472 passed, 20 skipped, 0 findings at
  375, 768, 1024 and 1280 px. Checked against the head: the last code commit 8983e9a is 03:00:27, the run started 03:01,
  the head 3425d76 (03:04) changes only the design note; so the run reflects the head and was not repeated.
- CI on main before the merge: `gh run list --branch main --limit 1`: success (run 51801150217).
- Design status `approved`; decisions-log entry, backlog row and process-workflow update present. Conflict in
  `docs/claude_ASLMS_design_decisions.md` (row 179's deploy record vs this row's entry) resolved by keeping both, in order.

## Review findings and closure
The four advisories above, all fixed and tested. Open: the Sort By select's default text is cut at its edge in the
Assistant's narrow column (developer's note), the owner's browser check, both in row 340.

## Deviations
Pytest run as shards for time (as in earlier cycles). Guides not changed (row 338).

## Follow-ups
Row 340 `list-search-admin-followups`; row 339 closed with the screen-check result; round 4 is row 181.

## Load status
`aslms queue-status`: order_pdf 410,777 done and 3,687 pending; dossier 88,142 done and 10 pending; status_batch
8,391 done, 1 failed; causelist_day 433 done.

## Deploy notes
No migration, no `init`. Rebuild and recreate `api worker worker2 scheduler web ai-writer` with `--no-deps
--force-recreate` and the court-data switch on; check the web build ID and that `aslms-backup-1` is up. Not deployed.
