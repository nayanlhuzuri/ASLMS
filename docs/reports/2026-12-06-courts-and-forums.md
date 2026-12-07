# Courts and forums (row 294, round 2 of manual case entry)

Merged 7 Dec 2026 as 8fdff52 (squash of `feature/courts-and-forums`), tag `feature/courts-and-forums-done`.

## What changed
- Migration 0045: one `courts` list for every court and forum (`napix_family` hc, dc or none; nullable `est_code`; levels `sc`, `tribunal`, `other`), forum case types in `case_types`, the District Court columns of the coverage addendum (section F, approved 6 Dec 2026), `case_processes`.
- District Court masters sync (districts, court complexes, case types) with `aslms masters sync --dc` and `--dry-run`, High Court case types of GAHC02 to GAHC04, District Court dossier, Current Status and Show Business apply.
- Courts and Forums admin API with function `admin.courts`; `SCI` in the seed; `docs/schema/schema.md` and `docs/DB_STANDARD.md` v1.6; row 302 folded in (`overview/overview` in the `dc` family).
- Frontend: regenerated `openapi.json` and `schema.d.ts`, labels and enum codes only.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector PostgreSQL image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`): 5222 passed, 3 skipped, 1:23:24. The three skips are not database tests (Node.js for the API reference outputs; POSIX sh for the proxy tests).
- `docker compose build`: succeeded.
- Screen check (private network, `web` built from the branch, `docs/operations.md` section 16): 1024 passed, 16 skipped by width, 0 findings (run 20261207-0504). Throwaway containers, network and images removed.
- CI on main before the merge: last run `success` (47661854093).
- `git status` clean apart from the untracked `.claude/skills/design-taste-frontend/` (not part of the branch); design note `approved`; decisions-log entry and backlog row present.

## Review findings
- Blocking (`aslms masters sync` building `NapixRecorder()` without a session factory and not catching per district): closed by commit ee07ce0 (every flush committed apart, failed District Court calls skipped and reported); re-checked in `cli/courts.py` on the branch.
- Eleven advisories left open, collected as backlog row 305.

## Deviations
- Load status: `aslms queue-status` did not return within 120 s from the host (the dev database port is unreliable after WinNAT reserves ranges); not recorded.
- Test database was the throwaway container, not the shared stack's.

## Follow-ups
- Row 305 `courts-and-forums-followups` (the advisories). Row 304 `masters-sync-live-run` (after the `migrate` step 0045 and `init`).
- Deploy: `migrate` step (0045), then `init`, rebuild and recreate the app services with the court-data switch on.

## Push
See the integrator's return: pushed after this commit.
