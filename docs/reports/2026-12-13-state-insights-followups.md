# Report: state-insights-followups (row 315, rows 268 and 271 folded in)

Merged 14 Dec 2026 (squash of `feature/state-insights-followups`, tag `feature/state-insights-followups-done`).

## What changed
- Backend (row 268): `set_case_types` reads the seed line `FOR UPDATE`, inserts with `ON CONFLICT DO NOTHING`, so the
  Super Administrator's choice wins with a true audit `before`; `insights_facts.run_refresh` places seed lines in a short
  committed transaction before the build; writers lock lines in case-type id order; `set_categories` locks its batch
  first in id order. No new endpoint, field or error code. No migration.
- Frontend (row 271): Compliance click keeps department and Claimed; shared links to a view the viewer may not see open
  their own view with a note and Clear Filters (decided from `GET /insights/scopes`); one chart column in the phone
  layout, two at 1,024 and 1,280 px. Files under `frontend/src/components/insights/`, `frontend/src/lib/insights.ts`,
  `messages.ts`. 24 files in all, including the design note, decisions log and tests.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` (throwaway pgvector container from `infra/postgres`, `ASLMS_TEST_REQUIRE_DB=1`, `APP_ENV=test`): 5421 passed, 3 skipped, 1 h 34 min. The three skips are platform or tooling skips in non-database tests (no POSIX sh, POSIX permissions, Node for the API reference); none is a database test.
- `docker compose build`: succeeded (no `up`; shared stack untouched).
- Screen check (private network, temporary images from the branch): run `20261214-0057`, 256 routes and states, 876 screenshots, 0 findings; 1168 passed, 16 skipped.
- CI on main before merge: success (run 49136915393). Design status `approved`. Decisions-log entry and backlog row present.
- `git status` note: the working tree held three unrelated owner files (`docs/LIMBS_Complete_Overview.docx` modified, `docs/LIMBS_User_Journey_and_Minimum_Features.docx` and `.claude/skills/design-taste-frontend/` untracked), none part of this branch; left untouched.

## Review findings and how closed
Three advisories, none blocking, recorded as follow-up row 316 (equal-timestamp audit ordering in a test, a lock-order test
that does not prove decision 4, the stale-scopes fallback in `InsightsPage.tsx`). One earlier flake noted by the review
(`test_group_create_update_audited`, same cause) passed in this run.

## Deviations
None beyond those in the design note.

## Follow-up rows
316 `state-insights-followups-advisories`. Rows 268 and 271 set to done.

## Deploy
Deploys with row 298 (migration 0047) in one downtime after this merge; not deployed by this step.

## Load status
Not read: the integrator did not touch the shared stack.
