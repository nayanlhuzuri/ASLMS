# Report: summaries-no-court-wait-followups (row 329)

Date: 21 Dec 2026. Branch `feature/summaries-no-court-wait-followups`, squash-merged into `main` as 793a2af, tag `feature/summaries-no-court-wait-followups-done`. Design `docs/design/summaries-no-court-wait-followups.md`, approved by the owner on 20 Dec 2026.

## What changed
Backend services and tests only, no migration, no new endpoint. 28 files: `ai_writer`, `summary_queue`, `summaries`, `answer_checks`, `answer_check_rules`, `cited_writing`, `model_gate`, `assistant_ollama`; tests in `tests/db/test_summaries.py`, `tests/unit/test_answer_checks.py`, `tests/unit/test_similar_and_summaries.py`; schema clause, runbook section 33, design notes, decisions log, regenerated API reference.
- The queue leaves held cases out, so 20 or more cases waiting for text no longer stall the writer.
- A not-read-yet order is noticed again after a long wait.
- A malformed inline mark is normalised before the checker reads it.
- A rewrite from `aslms summaries write` is audited as `rewrite` or `requested`.
- The server picks, from the sources given, those that hold each sentence's checked facts; first-sentence-only removal still writes a case summary.

## Gates
- `ruff check .`: all checks passed; `ruff format --check .`: 727 files already formatted.
- `pytest -q`, run alone: 5904 passed, 3 skipped in 1:42:56 (output `scratchpad/pytest-row329.txt`).
- `docker compose build` and the uicheck on a private network (1340 passed, 20 skipped): passed in the earlier integrator run. Commit b985649 touched backend code, tests and the design note only, so they stand.
- CI on main before the merge: success (run 50644684804).
- Design status approved; backlog row and decisions-log entry present.

## Earlier failure
The first integrator run had one failure, `tests/db/test_insights_groups.py::test_group_create_update_audited`, which passed in isolation and with `test_summaries.py` (57 passed). That run overlapped a `docker compose build` and the uicheck. Rerun alone, the whole suite passed, including that test. Cause not proven; load is the suspect. Recorded here under the owner's rule that a failing test stops a merge: it did, and the merge ran only after a fully green run.

## Review findings
Two advisories fixed before merge in b985649, each with a test: a bounded `MARKER_LIKE` in `answer_check_rules.py` so `tidy_marks` keeps a bracket's own words, and a savepoint around the counts in `ai_writer._job_row`.

## Deviations and follow-ups
None. No backlog rows added.

## Push and CI
See the final handback for the pushed state and CI run address.
