# Cycle report: row 177 `case-update-from-court` (merged 25 Dec 2026)

Merged as one squash commit on `main` (fb0afb3), tag `feature/case-update-from-court-done`. Design
`docs/design/case-update-from-court.md` (approved 26 Oct 2026, decisions 50 to 56 of `data-collection-redesign`). No migration.
The build was interrupted at a shutdown on 24 Dec and saved as a work-in-progress commit (bd70139) on the branch; it was
finished from there. The squash holds all of it.

## What changed

- **Update From the Court** on the case rail, the claim modal and the Case Inbox side panel, and **Fetch Order** beside each
  missing order, behind the new function `cases.update_from_court` (Super Administrator by default, grantable; 64 functions).
- The one-case engine (`services/collect.py`) queues the case at top priority and reports live progress on
  `GET /cases/{ref}/court-update`; a stored PDF is never fetched again; every request writes an audit row
  (`case.update_from_court_requested`, `case.order_fetch_requested`); a manual entry answers 409.
- Backend: `services/collect.py`, router, schemas, API reference entries, seed (function), portal texts. Frontend:
  `components/case/CourtUpdate.tsx` and its test, `messages.ts`, `labelRules.ts`, four new uicheck states.
- 48 files changed (about 4,000 lines added). No table, no migration.

## Gates

| Gate | Result |
|---|---|
| `ruff check .` | All checks passed |
| `pytest -q` | 6028 passed, 3 skipped, 1:52:12 (all green, one run) |
| `docker compose build` | succeeded (no service recreated) |
| screen check (private network, temporary `web` and `uicheck` images from the branch) | run `20261225-1125`: 326 routes and states, 1148 screenshots, 0 findings, 1444 passed, 20 skipped; container, network and images removed |
| design note status | `approved` |
| decisions log entry and backlog row | present (row 177) |
| `git status` | clean apart from the owner's three files |
| other feature's commits on the branch | none (only the WIP commit and row 177's commits) |
| CI on `main` | CI status unknown: `gh` is installed but not signed in (`gh auth status` fails) |

## Review findings (five advisories, none blocking; moved to row 335)

1. `CourtUpdate.tsx`: the toast "Case updated from the court." shows whatever the final state; the server's `_finished`
   treats `waiting_retry` as finished.
2. Fetch Order's toast follows the whole request it watches, not this order's PDF.
3. `refetchInterval` polls every 2 s when the progress read errors.
4. The audit field is `refs`, decision 53 says `request_refs`; not recorded as a deviation.
5. `_case_requests` reads the newest 5 requests of the last hour, so an older open update can be missed by the
   already-running check (nothing is queued twice).

## Deviations

None added by the integrator. The design note's "Deviations, round 4" lists the developer's.

## Follow-up rows

- Row 335 `update-from-court-advisories` (the five advisories).
- Row 334 `update-from-court-guides` (already added by the scribe).

## Deploy

Not deployed. Rebuild and recreate `api worker worker2 scheduler web` with `--no-deps --force-recreate` and the court-data
switch on (seed for the new function: `init`). The owner's live checks of the buttons follow the design note's Verification.

## Load status (`aslms queue-status`, 25 Dec 2026)

dossier: 82,088 done, 6,064 pending, 36 skipped; order_pdf: 409,062 done, 5,398 pending, 33 skipped; status_batch: 8,391
done, 1 failed, 11 skipped; causelist_day 433 done, 292 skipped; causelist_recheck 19 done, 43 skipped; masters 246 done.

## Push

See the final answer: `main` and the tag are pushed after this report's commit when the remote accepts a fast-forward.
