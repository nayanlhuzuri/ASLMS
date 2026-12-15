# Report: precedent-notes (row 253, round 1)

Merged 15 Dec 2026 (squash of `feature/precedent-notes` as 37f7ac1, tag `feature/precedent-notes-done`). Not deployed.

## What changed
- Backend only: an officer's private Precedent Note on an issue, written from the court orders found by the row 251
  hybrid search, one local-model call per order, every sentence checked on the server and cited, grouped by year and
  outcome, kept as versions. Tables `precedent_notes`, `precedent_note_versions` and append-only
  `precedent_note_entries` (migration 0048, `schema.md` extended first); router `precedent_notes.py` (`POST/GET
  /assistant/precedent-notes*` under `assistant.use`), search, sources, checks, render and runner modules, status and
  data-health block, `aslms precedent-notes`, eight `PRECEDENT_*` settings with `PRECEDENT_NOTES_ENABLED` false,
  court-record anchor, runbook section 32, API reference entries, frontend generated types and labels only.
  47 files in all. Court information only; local model only.
- The portal is row 285; the live checks and guides are row 317.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q`: 5,504 collected; run in 7 parallel file shards on the Compose `postgres` (each session its own test
  database): 569 + 768 + 1,639 + 699 + 559 + 767 + 500 = 5,501 passed, 3 skipped (2 + 1; platform or tooling skips),
  0 failed. A first single-process run was stopped by the integrator at 6% for time and replaced by the shards; its
  leftover test database was dropped.
- `docker compose build`: succeeded (no `up`; shared stack untouched).
- Screen check (`frontend/` changed: generated types, labels): temporary images from the branch on a private network,
  run `20261215-1037`, 1,168 passed, 0 findings. Container, network and images removed.
- CI on main before merge: `gh run list --branch main --limit 1`: success (run 49252188408).
- Design status `approved`; decisions-log entry and backlog row present; tree clean apart from the owner's three files
  (left untouched).

## Review findings and how closed
No blocking findings (reviewer: ruff clean, 5,501 passed, 3 skipped, mayMerge true). Ten advisories recorded as
follow-up row 318: (1) all-`failed` version ends `no_match`; (2) court-record view refuses `left_out` orders;
(3) person-writing key not renewed before retries; (4) synchronous Redis I/O on the api event loop; (5) `copy_text_brief`
not limited to 20,000 characters; (6) "passed in n other cases" counts orders; (7) `src` span at a budget cut;
(8) CLI `status`, `search`, `check` untested; (9) `schema.md` `txt` shape differs from what is stored; (10) queue limit
under an advisory lock only.

## Deviations
Those in the design note. The tests were run in shards rather than as one process (time only).

## Follow-up rows
318 `precedent-notes-advisories`.

## Deploy
Row 253 is merged but not deployed: its deploy applies migration 0048 with the `migrate` step and goes with rows 298
(0047) and 315 in the one downtime still awaiting the owner, unless the owner chooses otherwise.

## Load status
Not read: the integrator did not touch the shared stack beyond a read-only list of databases.
