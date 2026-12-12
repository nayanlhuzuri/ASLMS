# Manual case entry portal (row 297, round 5 of 6 of manual case entry)

Squash of `feature/manual-case-entry-portal` into `main` on 12 Dec 2026 (tag `feature/manual-case-entry-portal-done`).

## What changed
- Frontend: Enter a Case (Case Inbox and Search) with the court record check and match comparison, the Manual Entry
  badge, Edit Entry and its history, Update After Hearing (with the court order tick the person makes), the case
  chain panel and Link Another Stage, Upload a Court Order, Courts and Forums (Administration) with case types, the
  Dashboard items Enter What Happened and No Next Date. New files under `frontend/src/components/entry/`,
  `lib/caseEntry.ts`, `lib/messages.ts` additions, hooks and types.
- Backend (read-only additions, no behaviour change): the Dashboard's two attention items (`hearing_update_due`,
  `manual_no_next_date`) and `GET /case-entries/subject-groups`; API reference entries.
- No migration, no table. Owner decision 12 Dec: the reports' Court and Forum filter moved to row 311.
- Sheet screens (Enter From a Sheet) wait for row 298.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`,
  `APP_ENV=test`): 5366 passed, 3 skipped (Node.js docs tooling, POSIX sh: none of them database tests), 1 h 35 min.
- `docker compose build`: succeeded.
- Screen check on a private network against a `web` image built from the branch (run `20261212-1215`): 245 routes and
  states, 832 screenshots, 0 findings, 1124 passed, 16 skipped.
- CI on `main`: `gh run list` head of `origin/main` (bac55a2): success.
- Note: `git status` showed three unrelated owner files outside the branch (`docs/LIMBS_Complete_Overview.docx` modified,
  `docs/LIMBS_User_Journey_and_Minimum_Features.docx` and `.claude/skills/design-taste-frontend/` untracked); they are
  not in the merge and were left alone.

## Push
Not pushed. `origin/main` holds one commit that local `main` does not (bac55a2, "Postgres image: pgvector build from
PGDG's signed archive"), so a push would not be a fast-forward. Rules forbid pull-and-merge, rebase and force: the
owner brings `main` in step and pushes. No CI run for this merge yet.

## Review findings and how each was closed
- Blocking: the Update After Hearing order upload always sent `court_order_confirmed=true` with no tick. Closed in
  commit 973bba4 before the merge: the order draft carries the person's own "This is the court's order as issued" tick,
  a new file clears it, it is required, and the vitest asserts it.
- Advisories left open and recorded as row 312: `hearingProblems` weaker than the server (disposal nature, purpose
  with a next date, next date after hearing date); the order section shown without `documents.upload` and dated today
  when the hearing date is cleared; Edit Entry reading only active courts (reported twice); the department choice not
  drawn on an `office_required` answer with candidates.

## Deviations
None from the gates. The design note's round 5 deviations (owner decision of 12 Dec) are recorded in
`docs/design/manual-case-entry.md`.

## Follow-up rows
312 `manual-case-entry-portal-followups`. Row 311 (reports Court and Forum filter) was added by the branch.

## Load status
`aslms queue-status` printed nothing from the host in this run (the Compose stack was left untouched).
