# Manual case re-check (row 296, round 4 of 6 of manual case entry)

Merged into `main` as 39bfa28 (squash of `feature/manual-case-recheck`, tag `feature/manual-case-recheck-done`), 11 Dec 2026.

## What changed
- 54 files, no migration. Re-check ladder for manual entries (daily for 30 days counted by IST day, then weekly), `services/entry_recheck.py`; link candidates from the re-check and the pipeline; the pool and engine hold-back of a court row with an open candidate; This Is Our Case (adopt or reverse merge in `case_dedupe.py`; no link without it); the 07:30 IST Enter What Happened reminder (`hearing_reminders.py`); District Court routing of dossier, order PDF, status batch and the rolling refresh; Fetch From Court by court family; status batches read per court family on data-health and in the report; Claim offered only from the pool.
- `aslms case-entries`, `CASE_ENTRY_*` settings, API reference entries, frontend schema types and one case-page line (`CaseFrame.tsx`).

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, database `aslms_test`, `ASLMS_TEST_REQUIRE_DB=1`): 5355 passed, 3 skipped, 1:31:52. The 3 skips are environment ones (no POSIX sh for the proxy test, Node missing for the API reference test, a hand-saved envelope), not database tests.
- `docker compose build`: succeeded.
- Screen check on a private network (`tmpmcr-*` images from the branch, runbook section 16): 1024 passed, 16 skipped by design, findings.json empty.
- CI on `main`: `gh run list` head of `origin/main` (3bc7e0e): success (run 48524564897).
- Design note `manual-case-entry` status approved; decisions-log entry and backlog rows 296, 309, 310 present.
- Note: `git status` held only the owner's unrelated `docs/LIMBS_*` files and `.claude/skills/design-taste-frontend/`; nothing of the feature was uncommitted.

## Push
Local `main` was behind `origin/main` by two commits (5252f21, 3bc7e0e: the CI limit and the job-repair fix, made outside this cycle). A merge on the old `main` is not a fast-forward of the remote, so the push is refused or skipped and left to the owner (no pull, no rebase, no force).

## Review findings and how they were closed
Blocking findings (all closed in commits 8a9bed7, b76e1b3, 4d9e861, 89b9246, d5851a2 before the merge):
- A manual case could take a court CNR through Fetch From Court with no This Is Our Case: no link without it.
- An Edit Entry change superseded a candidate for ever: superseded candidates are proposed again; only rejected CNRs are barred.
- Fetch From Court went to the High Court client for a District Court CNR: routed by court family.
- The daily ladder ran every other day: due by IST day.
- A `dc:` status-batch ref broke the data-health reading and the report: read per court family.

Advisories left open (none blocks the merge; held here because row 309 asks for the reviewers' list to be copied in):
1. A queued re-check still runs after This Is Our Case (the entry stays manual until the dossier applies), makes a court call and re-arms the ladder; Edit Entry of a search key in that state also resets it.
2. `confirm` looks up the court row by CNR before any lock; a concurrent insert (unique `cases.cnr`) or `MergeStale` answers 500, not a retryable 409.
3. Reverse merge leaves the court row's `orders` rows (the dossier then refetches every order PDF) and its `case_chain_links` (another department's chain link points to a merged row).
4. The `case_entry.corrected` audit row does not name the superseded candidate, and raising it again overwrites `decided_at` and `remark`; `case_entry_matches.napix_response_id` is never set for a re-check candidate.
5. The `entry_match` alert goes to every custody holder, while the candidate list and confirm need `cases.enter` in the holding membership.
6. `DC_ROW_SQL` compares `dce.id::text = fetch_queue.ref` (no primary-key index use).
7. Pipeline candidates are raised and the court row held back even when the manual case is Closed or disposed.
8. `_strongest` can map a held-back court row to the very case being corrected (409 `already_held` naming itself).
9. Fetch From Court is hidden on a confirmed manual case whose dossier failed (`CaseFrame.tsx`).
10. Claim still shows for a held-back row on the Super Administrator's case page and for a row carrying a department's suggestion (case claim, Cause List, discovery); the `in_pool` switches in cause list, dashboard and search have no tests.
11. No test runs a District Court `order_pdf` ref through `QueueRunner`.
12. `aslms case-entries status` prints `waiting_recheck` and `due_now` by different rules.

## Deviations
None beyond those recorded in the design note's round 4 section.

## Follow-up rows
Rows 309 (these advisories) and 310 (CI backend split) were added on the branch; no new row was needed.

## Load status
`aslms queue-status` (it finished after the report's first draft): order_pdf done 347,302, pending 60,850, skipped 14; status_batch done 6,541, failed 1, skipped 10; masters done 1.

## Branch
`git branch -d` refused (a squash merge leaves the branch unmerged in git's eyes); the branch `feature/manual-case-recheck` is kept, the tag marks the merge.

## Deploy
Rebuild and restart only; no migration (runbook section 30).
