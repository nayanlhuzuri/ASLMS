# Case entry import (row 298, round 6 of 6 of manual case entry)

Squash of `feature/case-entry-import` into `main` (tag `feature/case-entry-import-done`), run on 12 to 13 Dec 2026.

## What changed
- Backend: `services/case_import.py`, `api/routers/case_imports.py` (`GET/POST /case-entries/imports*`, template
  download), queue kind `entry_lookup` (lane `request`, priority 40), function `cases.enter_bulk`, the 03:50 IST
  `case-imports-abandon` job, `aslms case-entries import`, settings `CASE_IMPORT_*`, API reference entries.
- Tables (migration 0047): `case_entry_imports`, `case_entry_import_rows`, foreign key `case_entries.import_row_id`.
- Frontend: Enter From a Sheet (`/case-entries/imports`) and the sheet page; six new screen-check states.
- Docs: runbook section 31, schema.md, design note round 6, decisions log.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`,
  `APP_ENV=test`): 5409 passed, 3 skipped (Node.js docs tooling, POSIX sh, one hand-saved envelope: none database
  tests), 1 h 41 min. Container removed.
- `docker compose build`: succeeded.
- Screen check on a private network against a `web` image built from the branch (run `20261212-2250`): 253 routes and
  states, 864 screenshots, 0 findings, 1156 passed, 16 skipped. Network, container and images removed.
- CI on `main` (head of `origin/main`, 9dc86f5): success.
- Design note status `approved`; decisions-log entry and backlog row present.
- Note: `git status` showed three unrelated owner files outside the branch (`docs/LIMBS_Complete_Overview.docx`
  modified, `docs/LIMBS_User_Journey_and_Minimum_Features.docx` and `.claude/skills/design-taste-frontend/`
  untracked); they are not in the merge and were left alone.

## Review findings
- Blocking (reused not-found search with no lookup, several court records sharing a number, re-queue of a row looked up
  again): closed by commits ded2bed and 49d09c9 (reused searches, several court records, `requeue=True`, a row's own
  found lookup kept); the full suite passes with them.
- Advisories: not shown closed by those commits; recorded as follow-up row 313.

## Push
`origin/main` was at the same commit as local `main` before the merge, so the push is a fast-forward. The push result
is in the integrator's return values.

## Deviations
None beyond the review advisories above.

## Follow-up rows added
- 313 `case-entry-import-followups`.

## Load status
Not recorded: queue-status needs the dev database, which this run does not touch (the shared stack was left alone).
