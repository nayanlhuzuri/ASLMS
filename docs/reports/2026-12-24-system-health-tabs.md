# Cycle report: row 325 `system-health-tabs` (24 Dec 2026)

Merged as one squash commit on `main` (1dfe75c), tag `feature/system-health-tabs-done`. Design
`docs/design/system-health-tabs.md` (approved 23 Dec 2026). No migration.

## What changed

- **System Health** is five page tabs in the address (`/system/overview`, `/system/high-court`, `/system/district-court`,
  `/system/services`, `/system/calls`): each tab carries an attention mark, Overview holds a "What Needs Attention" line per
  tab, old addresses redirect. ASLMS Services groups the 13 checks into inner tabs with compact cards and Show Details.
  District Court API cards with History and Send; Connection Check stays on High Court with a line on the allowance.
  Check Again on every tab.
- **Data Collection, AI and Search** (`/data/ai-search`): the Research Index, AI Summaries and Precedent Notes cards side by
  side (3, 2, 1 columns) and four lists: latest summaries, summaries not written, latest precedent notes (the note's own
  record only), chunks not yet indexed. Four read-only list endpoints (`services/ai_activity.py`, `routers/napix_admin.py`).
- Backend: `services/system_health.py`, `service_checks.py`, `napix_reference.py`, `napix_samples.py`, `napix_inspect.py`,
  `napix_api_check.py`, schemas, API reference entries. Frontend: kit `PanelTabs`, `TabItem.mark`, compact `Kpi`,
  `SystemHealth.tsx`, `AiSearch.tsx`, routes, messages, layout signature, 17+ uicheck states.

## Fix round (24 Dec, commits 4ef8277, f047eb2, ab354f2, 0db946d, 33cb32a)

Closed the 69 screen-check findings on `/data/ai-search` (compact figures on one line, tile row as a size query, Try Again
at normal size, exact uicheck locators) and the three review advisories: District Court sample checks driven from the court
ids, the token card's label from both catalogues, Check Again marking Court Calls stale on every tab.

EXPLAIN (dev database, 88,125 cases, no District Court case held):

| Check | Before | After |
|---|---|---|
| `dc_cnr` | 73.1 ms | 0.08 ms |
| `dc_current_status` | 54.4 ms | 0.07 ms |
| `dc_show_business` | 386.0 ms | 0.11 ms |
| `dc_order` | 460.0 ms | 0.08 ms |
| `dc_case_number` | 54.9 ms | 0.08 ms |
| `dc_filing_number` | 52.9 ms | 0.08 ms |
| Total | about 1,081 ms | under 1 ms |

## Gates

- `ruff check .`: All checks passed. `ruff format --check .`: 731 files already formatted.
- Full `pytest -q`: 5997 passed, 3 skipped, 0 failed (1:49:43; slowed for part of the run by the backup job on the host).
- Frontend: `npm run lint` clean, `npm run typecheck` clean, vitest 136 files, 3529 passed.
- Screen check rerun by the integrator on a private network against images built from the branch head (`tmp325-*`, removed
  afterwards): `uicheck: 322 routes and states, 1132 screenshots, 0 findings`, Playwright 1428 passed, 20 skipped.
- `docker compose build`: succeeded.
- CI on `main` before the merge: run 51281260740, success. Branch clean (the three unrelated untracked or modified LIMBS
  and skill files were not staged).

## Deviations

Recorded in the design note's Deviations 1 to 16 (District Court 625 name left to row 332, tiles wrap to fewer a row,
two uicheck states not drawn, and the rest).

## Deploy (owner's step, not done)

No migration. `docker compose build`, then rebuild and recreate `api worker worker2 scheduler web ai-writer` with
`--no-deps --force-recreate` and the court-data switch on (`NAPIX_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api, worker,
worker2); check the web build ID, `/` 307, `/login` 200, API health 200, `aslms-backup-1` up. Then the design's Verification
3 to 6. Verification 4 is the live District Court Sends (at most 4 calls), the orchestrator's after the owner's go-ahead.

## Follow-ups

Row 332 `dc-status-codes` already on the backlog. No new rows.

## Load status

`aslms queue-status` (24 Dec): dossier 82,852 done, 5,300 pending, 36 skipped; masters 246 done; order_pdf 409,062 done, 5,205 pending, 33 skipped; status_batch 8,195 done, 1 failed, 41 pending, 11 skipped.
