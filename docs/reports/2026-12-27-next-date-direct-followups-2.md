# Report: next-date-direct-followups-2 (row 218)

Merged 27 Dec 2026 as fb57763, tag `feature/next-date-direct-followups-2-done`.

## What changed
- While a correction stands for the latest order, Enter Next Date, Confirm and Reject answer 409 `correction_stands`; a standing correction can be reported and corrected again, or withdrawn.
- Every change of a case's next hearing date writes a `next_hearing_changed` event (old and new date, source, actor, reason). Files: `services/next_dates.py`, `services/next_hearing.py`, `services/alert_rules.py`, `services/case_detail.py`, seed and reference, API docs and published API reference.
- Migration 0052: reference data only (the `next_hearing_changed` event type; no table, column or index).
- Portal: the standing-correction line, Report and Correct on the server's target, plain next-hearing history lines (`CaseNextDate.tsx`, `Dialogs.tsx`, `timeline.ts`, messages).
- The test of `test_refresh_all_commits_each_page` was scoped (advisory 2 of row 218).

## Gates
- `ruff check .`: all checks passed.
- `pytest -q`: 6277 passed, 3 skipped, 474 warnings (2:11:48).
- `docker compose build`: succeeded.
- Screen check (private network `tmpnd2-net`, `web` built from the branch, temporary images removed): run 20261227-1204, 336 routes and states, 1188 screenshots, 0 findings.
- Design status `approved`; decisions-log entry and backlog row present; tree clean apart from the owner's three files.
- CI on main: head of `origin/main` e3da978 was `success` ("Row 221 deployed"); a later recheck could not reach GitHub (network timeout).

## Review findings
1. `render_next_date_reported` says "read from the order of" for a hand-corrected date: open, follow-up row 346.
2. `_change_events` loads each changed case again (one extra SELECT per case): open, follow-up row 346.
3. Decisions log lacked the two changed decisions: closed, the log entry on the branch already records decision 3 (a correction can be reported and corrected) and decision 6 (the reason copied into the event payload, the exception to "no payload carries the note text").

## Deviations
The design note, backlog row and docs said "no migration"; the branch carries reference-data migration 0052. Deploy needs the `migrate` step (after the `pre-migrate` backup), then `init`, then rebuild and recreate `api worker worker2 scheduler web` with the court-data switch on.

## Load status
`aslms queue-status` (27 Dec 2026): status_batch done 8,546, failed 1, skipped 11; worker running.

## Follow-up
Row 346 (advisories 1 and 2).
