# General requests, portal screens (row 288, round 2 of row 287) - integrator report, 4 Dec 2026

Branch `feature/general-requests-portal` (head 7c8b45c), squash-merged into `main` as 6cb18ab, tag `feature/general-requests-portal-done`.

## What changed
- Frontend only: no migration, no API change, no table. 37 files (29 under `frontend/src`, 4 under `frontend/e2e`, docs).
- My Requests (`/requests`), Raise a Request dialog, the request page (`/requests/[ref]`) with the full track and the actions the server offers, Administration, General Requests (`/admin/requests`) with tabs, search, counts and ageing.
- Sidebar entry and count, dashboard line, alert links, the Head of Department's read-only view, Open New User Form from a New User request; `SettingsLayout` items take an optional `count`.
- Screen check fixtures and states; `requests.test.ts` and `requests.test.tsx` (dialogs for send back, take, reopen, withdraw included).

## Gates
- CI on main: `completed success` (run 47068849146, head 0d8a397, also `origin/main`).
- `git log main..feature/general-requests-portal`: six commits, all of this feature.
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own `infra/postgres` image on port 7433, `ASLMS_TEST_REQUIRE_DB=1`, `APP_ENV=test`: **4990 passed, 3 skipped, 396 warnings in 5562 s (1:32:42)**; the 3 skips are not database tests. Container and image removed.
- `docker compose build`: succeeded.
- Screen check (private network, temporary images, removed afterwards): run `20261204-1353`, 218 routes and states, 724 screenshots, 0 findings; 1016 passed, 16 skipped.
- Design note status `approved`; decisions-log entry and backlog row present. `git status` on the branch showed only the untracked `.claude/skills/design-taste-frontend/` (not part of the feature, left alone).

## Review findings
Four advisories, none a blocker, carried to backlog row 292: (1) the queue filter form does not re-seed from the address; (2) Open New User Form puts e-mail, mobile and name in the URL (proxy log, history); (3) the client refuses a 1 to 2 character optional remark that the server accepts; (4) no tests for the New User prefill and the SettingsLayout `count`.

## Deviations
None beyond the design note's Deviations 16 to 25.

## Deploy
Deploys with row 287: migration 0043 with the `migrate` step, then `init`, then rebuild of `api` and `web` (late-night window, owner present). Not deployed by this cycle.

## Load status
`aslms queue-status` (dev database, 4 Dec 2026): order_pdf pending 67,636; status_batch done 5,013, failed 1, pending 610, skipped 10 (other lanes in the command's full table).
