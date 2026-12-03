# General requests (row 287, round 1, backend) - integrator report, 3 Dec 2026

Branch `feature/general-requests` (head ad5fa2d), squash-merged into `main` as 2248078, tag `feature/general-requests-done`.

## What changed
- Any signed-in officer raises a general request; it goes to the Department Administrator, who resolves it or forwards it to the Super Administrator with a remark; the Super Administrator resolves it or sends it back with a required remark. A Department Administrator's, State-level officer's or No Office Yet login's request goes straight to the Super Administrator.
- Five tables, `GRQ` numbers, append-only step track, attachments, alerts and e-mail at each step, a 30-day Head of Department alert, audit rows.
- Functions `requests.handle` and `admin.requests`; `GET/POST /requests*` and `GET /admin/requests*`; `aslms general-requests`; the 05:20 IST `general-requests-daily` job; `GENERAL_REQUEST_REOPEN_DAYS`, `GENERAL_REQUEST_HEAD_ALERT_DAYS`.
- Migration 0043. Not applied to the dev database; not deployed (the main session deploys in a late-night window with the owner present; apply with the `migrate` step, then `init`).
- Frontend: only generated contract files and label tables (`openapi.json`, `schema.d.ts`, `enumCodes.json`, `enumLabels.ts`, `messages.ts`); the portal screens are row 288.
- API reference entries in `backend/aslms/api/apidocs/ops_requests.py`.

## Gates
- CI on main: `completed success` (run 46594571647, head 906c0ca, which is also `origin/main`). Main had not moved since the branch was cut; no doc conflicts.
- `git log main..feature/general-requests`: four commits, all of this feature.
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own `infra/postgres` image on port 7433, `ASLMS_TEST_REQUIRE_DB=1`, `APP_ENV=test`: **4990 passed, 3 skipped, 396 warnings in 6522 s (1:48:42)**. The 3 skips are environment ones with no database test among them (Windows POSIX-permission, no POSIX sh, or similar markers in `tests/unit`). The container was removed.
- `docker compose build`: succeeded.
- Screen check (private network, temporary images `tmpgr-*`, removed afterwards): run `20261203-1218`, 207 routes and states, 680 screenshots, 0 findings; 972 passed, 16 skipped.
- Design note status `approved`; decisions-log entry and backlog row present.
- Untracked `.claude/skills/design-taste-frontend/` was in the checkout before the run and is not part of the branch.

## Review findings (advisory, not fixed; follow-up row 291)
1. `routers/general_requests.py` `_uploads` reads every uploaded part into memory before the 5-files cap.
2. `services/general_requests.py` the 20-open-requests limit is an unlocked `count(*)`; two simultaneous requests can both pass.
3. `cli/general_requests.py` `close-resolved` and `head-alerts` run in one transaction with FOR UPDATE locks held to the end.

## Deviations
None by the integrator. The design note records the developer's deviations.

## Push
See the final return: `main` and the tag pushed as fast-forward only when the remote accepts them.

## Load status
`aslms queue-status` answered after about two minutes: order_pdf 337,794 done and 66,540 pending; status_batch 4,893 done, 578 pending, 10 skipped (tail of the table).
