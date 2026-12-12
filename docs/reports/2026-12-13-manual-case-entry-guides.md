# Report: manual case entry guides (row 299)

Date: 13 Dec 2026. Branch `feature/manual-case-entry-guides`, squash-merged to `main` as 6d07912, tag `feature/manual-case-entry-guides-done`.

## What changed
Documents only, no code, no migration, no table or endpoint.
- `docs/ASLMS_Software_Documentation.docx` (`docs/software-documentation/build.js`, `ref.json`, README): version 1.16, section 4.18 rewritten as the portal walk-through for manual case entry, new Annexure F on the court list.
- `docs/ASLMS_Hosting_Guide.docx` (`docs/hosting-guide/build.js`, `toc.json`): version 1.9, section 9.10, runbook sections 30 and 31, the three jobs, migration 0047.
- `docs/ASLMS_Process_Workflows.md`: section 4.11.
- `backend/tests/unit/test_guides_ref_snapshot.py`: the guides' reference snapshot matches the seeded codes.
- Decisions log, design note `manual-case-entry` and CLAUDE.md current focus updated.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own PostgreSQL image (pgvector) on 127.0.0.1:7433, `ASLMS_TEST_REQUIRE_DB=1`: 5410 passed, 3 skipped, 6131 s (1:42:11). The 3 skips are platform skips on Windows (symbolic links and POSIX permissions in `test_store_check.py`, a hand-saved envelope in `test_napix_inspect.py`); no database test skipped.
- `docker compose build`: succeeded. `frontend/` unchanged, so no screen check.
- Design note status `approved`; decisions-log entry and backlog row present.
- CI on `main`: the latest run on `main` (49013726063) was still pending, not failed.
- `git status`: the branch itself was clean. The working tree held the owner's unrelated, uncommitted files (`docs/LIMBS_Complete_Overview.docx` modified, `docs/LIMBS_User_Journey_and_Minimum_Features.docx` and `.claude/skills/design-taste-frontend/` untracked); they are not part of the branch and were left untouched and uncommitted.

## Review findings
Two advisories, documents only, not closed in the branch; both became follow-up row 314:
1. Hosting Guide 9.10 gives the wrong exit code for a refused sheet (all refusals exit 2; exit 1 is lookups still waiting).
2. Software Documentation Annexure F.3 and Process Workflows 4.11 omit that a forum with Open cases cannot be deactivated (409 `open_cases`).

## Deviations
None.

## Load status
`aslms queue-status` did not answer within 120 s from this host (the dev database's published port is unreliable after boot); not recorded.

## Push
See the final return of the integrator run (pushed commit and CI run).
