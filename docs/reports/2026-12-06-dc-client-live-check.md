# Report: dc-client-live-check (row 293, round 1 of manual-case-entry)

Date: 6 Dec 2026. Merge commit 80663ae on `main`, tag `feature/dc-client-live-check-done`.

## What changed
- `backend/aslms/integration/napix/dc.py` (new) and `client.py`, `config.py`: the District Court client; the HTTP 400
  encrypted status decoded (628 not found, 6xx input errors); the token mismatch logged and kept; `NAPIX_STATUS` additions.
- `backend/tools/dc_probe.py`: the probe tool; the live check of 6 Dec 2026 (case-type master, case number, filing number,
  one Current Status batch, Overview).
- `docs/specs/samples/dc/`, notes section 10, the DC inventory, coverage addendum section F, design note deviations,
  decisions log, backlog.
- No migration, no table, no endpoint. No application path calls the District Court yet.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own PostgreSQL image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`,
  `APP_ENV=test`): 5157 passed, 3 skipped in 1:35:40. The skips are environmental (no POSIX sh, Node modules and the like),
  none a database test. Container removed afterwards.
- `docker compose build`: succeeded. `frontend/` unchanged: no screen check needed.
- Design note status `approved`; decisions-log entry and backlog row 293 present; `git status` clean (the untracked
  `.claude/skills/design-taste-frontend/` is not part of the branch).
- CI on `main` before the merge: success (run 47604083982).
- Branch held only row 293's five commits.

## Review findings (all advisory) and how each was closed
1. Plain-text `status` in a non-200 body sent to decrypt, dropping the original body (`client.py` `_status_block`):
   not fixed in this branch; carried to row 303 (point 1).
2. Non-200 mapping differs from 200 mapping for 626/627/629: follows the design text; recorded for round 4, row 303 (point 2).
3. `NAPIX_DC_STATUS_BATCH` 250 with the default timeout: not fixed; row 303 (point 3), before round 4's batches.
4. Probe writes an Overview sample contrary to the design deviation line: row 303 (point 4).
5. Overview not moved into the `dc` family: already carried by row 302.

## Deviations
None beyond the design note's Deviations section.

## Push
See the integrator's return: `main` and the tag are pushed fast-forward only after this commit; the CI run address
is given in the return, not here.

## Follow-up rows
Row 303 `dc-client-followups` (points 1 to 4 above). Row 302 already existed.

## Load status
`aslms queue-status` answered late: order_pdf pending 68,383 (done 337,794), status_batch failed 1, skipped 10.
