# Report: show-business-new-hearings (row 221)

Merged 27 Dec 2026 as one squash commit on `main`, tag `feature/show-business-new-hearings-done`. Not deployed.

## What changed
- Migration 0051: one table of Show Business checks per hearing, event type `hearing_business_recorded`.
- Ladder of asks at 1, 3, 7 and 14 days after a hearing, then `not_given` ("Not Recorded by the Court"); 21:30 IST job under `HEARING_BUSINESS_DAILY_MAX`; worker handler; High Court and District Court cases already held (District Court allowance).
- Hearings tab Business column, timeline entry (no alert), Case Assistant and meaning-search case sheet read the court's text (court rows only).
- Automatic Collection shows the 21:30 counts; `aslms hearing-business`; runbook section 36; switch off until `HEARING_BUSINESS_FROM` is set.

## Gates
- ruff: all checks passed.
- pytest: 6,245 passed, 3 skipped (1 h 47 min).
- docker compose build: succeeded.
- Screen check (private network, web built from the branch): 1,484 passed.
- CI on main: unknown (gh not signed in, GitHub unreachable).
- Tree clean apart from the owner's three files; design status approved; decisions-log entry and backlog row present.

## Review findings
- Blocking: manual rows' business text reaching the case sheet and Case Details: closed in 1521226 (court rows only). Missing 21:30 counts on Automatic Collection: closed in 8b5c396. Missing documents: closed in b2206e0 (decisions log, runbook 36, workflows).
- Advisories left open: row 345 (sort_order 49 versus 490, checks never closed, unmapped status codes, orphan row adoption, `short_order_text` of manual rows, one test, Software Documentation).

## Deviations
Recorded in the design note. Verification (owner, live) not yet done.

## Follow-ups
Row 345.

## Load status
Not run (database tests only; no deploy).
