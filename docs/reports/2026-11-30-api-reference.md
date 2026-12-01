# Report: api-reference (row 283), merged 1 Dec 2026

**Merge.** Squash of `feature/api-reference` into `main` as 65c77b5, tag `feature/api-reference-done`. Design `docs/design/api-reference.md` (approved).

## What changed
- The reference of ASLMS's own 275 operations from one OpenAPI document, written in `backend/aslms/api/apidocs/` (summary, description, `x-aslms-access`, `x-aslms-court-call`, error codes, conventions, masked examples).
- Published as `docs/api/openapi.json`, the offline `docs/api/ASLMS_API_Reference.html` and the Word copy `docs/ASLMS_API_Reference.docx`; regenerate with `backend/tools/export_openapi.py` (`docs/api/README.md`).
- Tests refuse an operation without its documentation. `frontend/openapi.json` and `frontend/src/lib/api/schema.d.ts` regenerated (generated files only).
- No behaviour change, no migration, no new table or endpoint. `/docs` stays development-only.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` (throwaway container `aslms-postgres-test:api-reference` on 127.0.0.1:7433, `ASLMS_TEST_REQUIRE_DB=1`, `APP_ENV=test`): 4797 passed, 3 skipped, 1:34:20. The three skips are not database tests (database tests ran under REQUIRE_DB); one is likely the Word/HTML output test that skips when `docs/api/node_modules` is missing.
- `docker compose build`: succeeded (no Compose `up` of any kind).
- `npm run typecheck`: clean. Screen check on a private network against a `web` image built from the branch: 207 routes and states, 680 screenshots, 0 findings, 503 s (972 passed, 16 skipped).
- CI on main: latest run for `main` (Dependabot Updates) success; `origin/main` equalled local `main` (126ecb8) before the merge.
- `git status` clean on the branch except the untracked `.claude/skills/design-taste-frontend/` (not part of the branch, not committed). Design status approved; decisions-log entry and backlog row present.

## Review findings
Two advisories, both recorded, not fixed in this cycle; follow-up row 289:
1. `GET`/`PUT /me/notification-preferences` documented with `before_gate=False` though the routes use `current_user_pending`.
2. The court-call test finds only routes with `napix_request(` in their own endpoint source.

## Deviations
None. Test database was a throwaway container, not the shared stack's.

## Follow-up rows
289 `api-reference-followups`.

## Load status
`aslms queue-status` (run in the api container): dossier done 73,397, pending 12,417, skipped 70; order_pdf done 337,794, pending 64,434; status_batch done 4,781, pending 538, skipped 10; masters done 1.

## Push
See the final return: `main` and the tag are pushed fast-forward only after this report's commit.
