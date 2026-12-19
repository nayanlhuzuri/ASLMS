# Report: home-and-api-reference-followups (row 323, folding rows 282 and 289)

Merged 19 Dec 2026 as 3315ad3 (squash of `feature/home-and-api-reference-followups`), tag
`feature/home-and-api-reference-followups-done`. Design: `docs/design/home-and-api-reference-followups.md`
(approved by the owner 18 Dec 2026).

## What changed

- Home page (row 282): the Assistant picture's label names what it cites (`frontend/src/lib/messages.ts`);
  the picture holds a still copy and a live copy chosen by CSS `prefers-reduced-motion`, so server and client
  renders agree and nothing changes at hydration (`HomeSamples.tsx`, `homeChat.ts`, `home.module.css`).
- API reference (row 289): `GET` and `PUT /me/notification-preferences` documented with `before_gate=True`
  (`apidocs/ops_alerts.py`); a test compares every operation's `before_gate` with its route's sign-in dependency;
  the court-call test is rewritten on a static call-graph walk (`backend/tests/call_graph.py`, self-tests in
  `tests/unit/test_call_graph.py`) with a reviewed list of the functions that reach a NAPIX client.
  Published reference regenerated (`docs/api/*`, `docs/ASLMS_API_Reference.docx`, `frontend/openapi.json`).
- No table, endpoint, field, error code or migration. Deploy is a rebuild of `api` and `web`.

## Gates

- `ruff check .`: All checks passed.
- `pytest -q` (backend, Compose postgres up): 5859 passed, 3 skipped, 453 warnings, 2:07:50; every run green.
- `docker compose build`: succeeded (api, worker, worker2, scheduler, web, init, pgbouncer).
- Screen check (frontend changed; private network `tmpha-net`, temporary images `tmpha-web` and `tmpha-uicheck`
  from the branch, shared stack untouched): 300 routes and states, 1048 screenshots, 0 findings, 1340 passed.
  Container, network and both images removed.
- CI on main: head of `origin/main` (898ac77) `success`.
- Clean tree: only the owner's three standing files; design status `approved`; decisions-log entry and backlog
  row present.

## Merge notes

- Local `main` was behind `origin/main` (898ac77, three docs commits: rows 324 to 327 and the owner checklist);
  it was fast-forwarded (`--ff-only`) before the squash. A stale scratch worktree (a deploy checkout of main in
  the scratchpad) held `main`; its `node_modules` junction was removed first, then the worktree.
- The squash conflicted in `docs/backlog.md` and `docs/claude_ASLMS_design_decisions.md` (both append-only
  files changed on both sides); both sides were kept.
- The suite ran on the branch before the merge; main's added commits were documents only.

## Review findings and how each was closed

Three advisories, none blocking, all in the test-only walker: a module-level `NapixClient` is not a node; the
walk treats the NAPIX layer's own functions as dead ends; decorators are not followed and the limits paragraph
does not say so. Parked as follow-up row 328 `call-graph-blind-spots`.

## Deviations

None beyond the design note's own recorded deviations.

## Follow-up rows

- 328 `call-graph-blind-spots` (the three advisories).

## Load status (`aslms queue-status`)

causelist_day done 431 / skipped 288; causelist_recheck done 18 / skipped 38; dossier done 80,622 (first rows
shown; the command's output was cut at that point when read).
