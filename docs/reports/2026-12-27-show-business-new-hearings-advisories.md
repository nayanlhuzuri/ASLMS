# Row 345 show-business-new-hearings-advisories

Merged 28 Dec 2026 as 33151a7 (squash of feature/show-business-new-hearings-advisories), tag `feature/show-business-new-hearings-advisories-done`.

## What changed
- Case Details and the research case sheet read hearing text only from `dossier` and `show_business` rows, never from officer-typed `manual` rows.
- A hearing-business check that can no longer be asked (case merged or court family lost) is closed Not Recorded once today > hearing date + 14; such checks are left out of the counts.
- Only the real input-refusal codes end a check at once; any other status counts as one empty answer.
- The case is locked in `ask` and a stray `show_business` row beside a dossier row is adopted; an officer's `manual` row is left untouched.
- Test that every migration's reference sort order matches the seed (`tests/db/test_reference_rows_match_seed.py`), an end-to-end test for the research case sheets.
- Guides, runbook, NAPIX notes, schema.md and the decisions log updated. No migration, no screen or API change, no frontend change (20 files).

## Gates
- `ruff check .`: All checks passed.
- `pytest -q`: 6286 passed, 3 skipped (1 h 50 min), postgres service up.
- `docker compose build`: succeeded. Frontend unchanged, so no screen check.
- Design status approved; decisions-log entry and backlog row present; tree clean apart from the owner's three files.
- CI on main: unknown (GitHub API unreachable from this host at 28 Dec 2026).

## Review findings
1. Adopted row keeps the manual purpose and is overwritten by the next full record: not fixed here, backlog row 349.
2. Non-200 HTTP answers (District Court encrypted 400) bypass decision 5 and use the failure ladder: not fixed here, backlog row 350.

## Follow-up rows
349, 350 (plus 347 and 348 added by the scribe).

## Deploy
Rebuild and recreate `api worker worker2 scheduler web ai-writer` with the court-data switch on; no migration, no backup step.

## Load status
See the queue-status output of the integrator's run (not captured: the command ran past its timeout).
