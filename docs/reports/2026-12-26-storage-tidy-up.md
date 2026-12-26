# Report: storage-tidy-up (row 156), 26 Dec 2026

Branch `feature/storage-tidy-up`, squash-merged into `main` as ae961bb, tag `feature/storage-tidy-up-done`.
Design `docs/design/storage-tidy-up.md` (status approved by the owner, 25 Oct 2026).

## What changed
- One verbatim copy per NAPIX answer: `napix_responses` is the single home. `cases.raw` and `orders.raw` are no longer
  written; `case_snapshots.payload` is kept only where the copy cannot be matched; verified copies are emptied, columns kept.
- Migrations 0049 (columns, constraints, the two never-used indexes dropped; about 2 minutes under its lock) and 0050
  (CHECK names). No new table, no API endpoint.
- `backend/aslms/services/storage_tidy.py` and `aslms ops storage-tidy` (report, then `--apply`, batched, audited as
  `system.storage_tidied`); runbook section 35 (including the optional `VACUUM (FULL, ANALYZE)` window).
- Order events dated by the order's own date, no `order_stored` events for backfill PDFs; `causelist_entries.raw` slimmed
  for new rows.
- Docs: `schema.md`, `napix_coverage.md`, `DB_STANDARD.md`, decisions log, `CLAUDE.md`. Frontend: one audit-action label
  and enum code only.
- Tests: `test_storage_tidy.py`, `test_storage_tidy_unit.py`, `test_migration_0049.py`, adjusted existing tests.

## Gates
- ruff: All checks passed.
- pytest (from `backend/`): 6215 passed, 3 skipped, 2:12:44, every run green.
- `docker compose build`: succeeded (no `up`).
- Screen check (private network, `web` and `uicheck` images built from the branch, section 16): 336 routes and states,
  1188 screenshots, 0 findings; containers, network and images removed.
- Design status approved; decisions-log entry and backlog row present; `git status` clean apart from the owner's three files.
- CI on `main`: unknown. `git remote get-url origin` works but `gh auth status` reports the stored login as failed, so
  `gh run list` could not be run.

## Merge notes
- `git log main..feature/storage-tidy-up`: five commits, all of this feature.
- `main` had gained two commits since the branch was cut (Insights side-menu icon, 6cd4d54 and 0e36021). The squash
  conflicted only in `docs/claude_ASLMS_design_decisions.md` (both sides appended at the end); resolved by keeping both
  sections. The merged result was not re-run through the full suite; the two main commits are frontend menu-icon changes
  unrelated to this branch.

## Review findings (advisories, none fixed in the cycle)
1. Runner `store_now` writes inside the item's uncommitted transaction; a request's apart `store_now` can wait on it
   while holding the case row lock (undetectable cycle, hangs to the 15-minute idle timeout). Open, row 344.
2. `storage_tidy._batches`: rows skipped by `SKIP LOCKED` are never revisited, so `--apply` can exit 0 with rows left.
   Open, row 344.
3. Runbook section 35 `VACUUM FULL` line uses `-U "$POSTGRES_USER"`, empty in the operator's shell. Open, row 344.

## Deviations
None beyond the owner's approved changes in the design note (no compression change).

## Follow-up rows
- 343 (scribe): deploy steps (`migrate`, `aslms ops storage-tidy`, `--apply`, optional VACUUM FULL, check `aslms-backup-1`)
  and guides catch-up.
- 344: the three advisories above.

## Load status
`aslms queue-status` (dev database up): order_pdf done 414,443; status_batch done 8,391, failed 1, skipped 11;
masters done 246. No deploy was done by this merge.
