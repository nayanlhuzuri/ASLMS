# Report: napix-window-per-family (row 224)

Merged 6 Dec 2026, squash of `feature/napix-window-per-family` (5 commits), merge commit `95bf2d4`, tag
`feature/napix-window-per-family-done`. Design: `docs/design/napix-window-per-family.md` (approved by the owner).

## What changed
72 files, 17 of them in `frontend/`. No migration, no table. The NAPIX client and recorder keep rate state per court
family (High Court, District Court); `napix_window` (detect, assess, readings), the runner, the court-search guard
(`NAPIX_DC_SEARCH_FLOOR`, default 50, for the District Court), `calls_since`, `by_user` and `data_load.hourly_limit`
read the High Court family only, so a District Court call never moves the High Court window, remaining count, guard or
figures. Overview belongs to neither window; the runner's probe is the High Court Bench Master (changes napix-window
decision 4). Additive API fields: `dc_window` on `/admin/napix/health`, `/admin/data-health`, `/admin/system-health`
and `/admin/data-load/pulse`, `today.by_court`, `by_user.dc_window`, `allowance.dc`, `family` on window models; metric
`aslms_napix_window_remaining{family}`; CLI window lines for both families. Portal: High Court labels on the window
figures, District Court Allowance card on System Health, District Court line on Automatic Collection. New tests include
`backend/tests/unit/test_napix_families.py`.

## Gates
- Branch check: `git log main..feature/napix-window-per-family` holds only this feature's five commits.
- CI on `main` (head c9f8d0a, equal to the local `main`): last run `success` (run 47552533595).
- `ruff check .`: All checks passed.
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`,
  `APP_ENV=test`): **5134 passed, 3 skipped, 1 h 32 min**; the skips are non-database (`REQUIRE_DB=1` makes a database
  skip a failure). Container and image removed.
- `docker compose build`: succeeded.
- Screen check (frontend changed): `web` and `uicheck` images built from the branch, private network, no Compose `up`:
  1024 passed, 16 skipped (the width-limited states), `findings.json` empty (0 findings), run `20261206-0404`, about
  8 min. Containers, network and images removed.
- `git status`: clean on the branch apart from the untracked `.claude/skills/design-taste-frontend/` (not in the
  repository, not merged).
- Design status `approved`; decisions-log entry (row 224, 2026-12-06) and backlog row present.

## Review findings
Three advisories, none blocking; all carried to row 301 `napix-window-per-family-followups`:
1. `by_user.today` counts High Court calls only, while decision 8 keeps day totals at all court calls (not recorded as a
   deviation).
2. `today.calls` and `today.by_court` come from two queries, so the split can differ by one while the worker writes.
3. `window_block(..., family="hc")` has a default the design does not give.

## Deviations
Overview counted in neither window (recorded in the design note and decisions log). The three advisories above are
unrecorded deviations, now row 301.

## Follow-up rows
301 `napix-window-per-family-followups`.

## Push
See the integrator's return values (main and tag pushed after this commit when the remote accepts them).

## Load status (`aslms queue-status`)
`order_pdf` done 337,794, pending 68,364; `status_batch` done 5,500, pending 275, running 1, failed 1, skipped 10.
