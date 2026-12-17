# Report: similar-and-summaries-portal (row 284, round 2 of row 252)

Merged 17 Dec 2026 (squash of `feature/similar-and-summaries-portal` as 03ce466, tag
`feature/similar-and-summaries-portal-done`). Not deployed.

## What changed
- Frontend only: no table, endpoint, field, setting, job, function or migration. Design
  `docs/design/similar-and-summaries-portal.md` (approved by the owner 15 Dec 2026; deviation 13 records the screen-check
  fixes).
- The case page's AI Summary tab (second tab, labelled as AI, versions history, every state in words) and Similar Cases
  tab (matching passages, Court Record Only for another department's case, passage view); the AI summary block under What
  the Order Says for judgments and final orders; Find Cases Like This and Ask About These Cases (chosen-cases chip) on All
  Court Orders; the AI Summaries section on Data Collection. One backend test pins that a sentence's `ref` is its index in
  the parts' order. uicheck gained seventeen states.
- The merge also carried the earlier decisions-log entry of main (deploy of rows 298, 315 and 253); both sections kept.

## Gates (17 Dec 2026, on the branch head cb0a879)
- `ruff check .`: All checks passed.
- Backend `pytest -q`: 5,499 passed, 6 skipped, 0 failed (42 min). Run in a temporary container from the `aslms-api` image
  on `aslms_default` against the `postgres` service, repo mounted read-only (a host run was about 2.5 times slower).
- Frontend: `tsc --noEmit` clean, `eslint .` clean, vitest 131 files, 3,324 tests passed. With the default worker count
  the run failed on 5-second timeouts of different tests each time (load from the host's other work); the same tree is
  green with `--maxWorkers=3`. Recorded as a slow-host finding, not a code defect.
- `docker compose build`: all images built (this includes the `web` build with `next build`).
- uicheck on a private network with temporary images (`tmp284-*`, removed afterwards): 1,248 passed, 16 skipped, 0
  findings (run folder `20261217-1243`).
- CI on main before the merge: success (run 49505237826).

## Earlier attempts
- 16 Dec 2026: the first merge attempt stopped at the backend tests because the WinNAT exclusion of ports 5433 to 5532 left
  the host's published database port unreachable. The developer then fixed the uicheck targets, four 375 px layout findings
  and wrote deviation 13.
- A second attempt was stopped by the owner's shutdown after its screen check passed; nothing was merged. This run repeated
  every gate.

## Review findings
The four advisories of the review are recorded as follow-up row 320 (none blocking): (1) a 429 shown next to "writing";
(2) Find Cases Like This with no primary action after zero results; (3) the order summary block showing nothing on a 404;
(4) the chosen-cases chip listing a bare year.

## Deploy notes
A rebuild and recreate of `web` only (`--no-deps --force-recreate`, court-data switch on, build ID checked). No migration.
`SUMMARIES_ENABLED` stays off until the owner's step in the design note's Verification 6. The owner's browser check and the
integrator's case-vector check are row 319.

## Load status
Not taken this run (no queue change).
