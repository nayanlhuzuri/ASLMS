# Report: precedent-notes-portal (row 285, round 2 of row 253)

Merged 18 Dec 2026 as the squash commit on `main` (tag `feature/precedent-notes-portal-done`). Design `docs/design/precedent-notes-portal.md` (approved).

## What changed
- Frontend: the Write a Precedent Note dialog on All Court Orders (issue, Search Filters, Cases At Most), the Precedent Notes list card, the note page (versions, Write Again, court-record view), the Precedent Notes section on Data Collection, `lib/research.ts` and routes.
- Backend: one read-only field, the precedent note view carries the version's id (`services/precedent_notes.py`, `api/schemas.py`, API reference entries regenerated: `docs/api/openapi.json`, HTML and Word copies).
- No table, column, reference code or migration. No new endpoint.
- Tests: component tests, one DB test file extended, 20 new uicheck states and fixtures.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q`: 5503 passed, 3 skipped in 2:14:43 (no failure).
- `docker compose build`: succeeded.
- Screen check on a private network (`tmpint285-*` images, network and containers, all removed): 297 routes and states, 1040 screenshots, 0 findings; frontend suite 1332 passed.
- CI on `main` before the merge: success (run 50003030276, row 284 deploy).
- Merge: a conflict in `docs/claude_ASLMS_design_decisions.md` (both sides appended at the end: the row 284 deploy record and this row's entry) was resolved by keeping both, in order.

## Review findings (all advisory, none blocking) and closure
Four advisories, parked as row 322 `precedent-notes-portal-advisories`: the Write dialog unmounting on `precedent_off`, the ready toast for failed or no_match versions, the newer version's read that stops polling after one failed read, and act labels missing from the note page's filter chips.

## Deviations
None beyond the design's own. Follow-up row 321 (owner's browser check, wording changes with row 318, guides in row 317) stands.

## Push and CI
See the integrator's final answer; deploy (rebuild of `api` and `web` with the court-data switch on every `up`; `PRECEDENT_NOTES_ENABLED` stays false) is the owner's step.

## Load status
`aslms queue-status` did not answer within 120 s (the database was busy after the full test run); not read.

Follow-up rows added: 322.
