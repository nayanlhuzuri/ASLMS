# Report: summaries-no-court-wait (rows 326 and 327)

Date: 19 Dec 2026. Branch `feature/summaries-no-court-wait`, squash-merged into `main` as 4e8d3a0, tag `feature/summaries-no-court-wait-done`.

## What changed
- The `ai-writer` and `aslms summaries write` no longer wait for the court queue (`model_gate.court_idle` and `COURT_BUSY_SQL` gate removed), for a person's request and for background writing. Kept: a person's Case Assistant question first, one subject at a time, a summary rewritten when its case changes, and the per-case wait for the case's own new orders' text for background writing.
- Row 327 folded in: each summary sentence is an object with text and a required source list, the server places the [Sn] marks, the case summary's about part cites Case Details, prompt version 2 so the withheld rows are rewritten. The check is not relaxed: an uncited sentence is still removed.
- Files: `services/ai_writer.py`, `summary_queue.py`, `summary_sources.py`, `summaries.py`, `answer_checks.py`, `assistant_ollama.py`, `model_gate.py`, `precedent_runner.py`, `cli/ai_writer.py`, `cli/summaries.py`, `core/config.py`, `api/apidocs/ops_cases.py`, `.env.example`, tests, the API reference (json, HTML, Word), frontend `openapi.json`, `schema.d.ts`, `messages.ts` and two frontend tests, design note, decisions log, schema clause, runbook section 33, `CLAUDE.md`.
- No migration, no new table or endpoint.

## Gates
- CI on main (head b9c52d0): success, run 50471164059.
- `ruff check .`: all checks passed.
- `pytest -q`: 5876 passed, 3 skipped in 1:32:40.
- `docker compose build`: succeeded.
- Screen check (private network, `web` image built from the branch): 1340 passed.
- Design note status `approved`; decisions-log entry and backlog rows present; tree clean apart from the owner's three files.

## Review findings and closure
Four advisories, none blocking, all recorded as follow-up row 329: the 20-candidate window of `pick` stalling behind waiting cases; `not_read_yet` never replaced; malformed inline marks in `place_markers`; `aslms summaries write` audited as `source_changed`; plus the stale `next_subjects` docstring.

## Deviations
None.

## Load status
`aslms queue-status` (after the merge): dossier 84,200 done and 3,496 pending, order_pdf 382,163 done, causelist_day 431 done; the court queue is working normally.

## Next for the owner
After deploy (rebuild `ai-writer`, `api`): `aslms summaries write --case <ref>` for the 8 withheld version-1 summaries (design Verification 4) and watch Verification 5 during the nightly refresh; row 329 point 1 may affect it.

## Push
See the integrator's return values: `main` and the tag pushed with the two permitted forms; CI run address given there.
