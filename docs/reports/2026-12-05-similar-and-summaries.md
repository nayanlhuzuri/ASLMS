# Report: similar-and-summaries (row 252, round 1, backend)

Merged 5 Dec 2026, squash of `feature/similar-and-summaries` (12 commits), merge commit `6e7468f`, tag
`feature/similar-and-summaries-done`. Design: `docs/design/similar-and-summaries.md` (approved by the owner 26 Nov 2026).

## What changed
68 files, backend only plus the generated portal types. Migration 0044 (case summaries, summary versions and requests,
research case vectors with the recipe version); services for the model gate, cited writing, summary sources, the
writer queue and the `ai-writer` loop, case vectors, Similar Cases and Find Cases Like This; routers for summaries and
similar cases; the `ai-writer` Compose service; status, preflight and data-health `summaries` block;
`aslms summaries` and the similar-cases commands; `docs/schema/schema.md`, DB_STANDARD amendment, decisions log,
`CLAUDE.md` current focus. Frontend: only `openapi.json`, `schema.d.ts`, `enumCodes.json`, `enumLabels.ts` and
`messages.ts` (generated types and labels); the portal screens are row 284.

## Gates
- Branch check: `git log main..feature/similar-and-summaries` holds only this feature's commits.
- CI on `main` (head 1045e14): last run `success` (run 47508539204).
- `ruff check .`: All checks passed (before and after the merge).
- `pytest -q` against a throwaway container of the branch's own pgvector image (port 7433, `ASLMS_TEST_REQUIRE_DB=1`,
  `APP_ENV=test`): **5116 passed, 3 skipped, 1 h 34 min**. The three skips are non-database (no POSIX `sh` twice, one
  hand-saved NAPIX envelope), none a database test. Container and image removed afterwards.
- `docker compose build`: succeeded.
- Screen check (frontend changed): `web` and `uicheck` images built from the branch, private network, no Compose `up`:
  `uicheck: 218 routes and states, 724 screenshots, 0 findings`; 1016 passed, 16 skipped. Containers, network and
  images removed.
- `git status`: clean on the branch apart from the untracked `.claude/skills/design-taste-frontend/` (not part of the
  repository, not merged).
- Design status `approved`; decisions-log entry and backlog row present.

## Merge notes
The squash conflicted in `docs/backlog.md` and `docs/claude_ASLMS_design_decisions.md` only (appends on both sides;
main had meanwhile added rows 293 to 299). Both sides were kept. The branch's follow-up row 294 clashed with main's
row 294 `courts-and-forums`, so it is now **row 300** `similar-and-summaries-followups` (references in the decisions
log and `CLAUDE.md` changed to match). Migration 0044 follows main's 0043 with no clash. The code gates ran on the branch
tree; the merge changed only these three documents (the CI workflow and API reference tests were rerun after it: pass).

## Review findings and how each was closed
- Blocking, writer spun on a `waiting` result: closed by `d40a4c5` (a waiting subject is put aside).
- Blocking, a request left `running` by a stopped writer was lost: closed by `4934912` (put back on start).
- Blocking, a background order that answers NotSummarised was picked again at once: closed by `61d2976`, `e4795b8`,
  `3e6d653` (the failure row is resolved, REWRITE_SQL offers only orders with a current judgment or final-order reading,
  test `test_order_no_longer_summarised_leaves_queue_not_spun`); a re-review confirmed it.
- Advisories left open, none blocking, all now in row 300:
  1. `pick` looks at the first 20 subjects only; 20 or more claimed cases waiting on PDFs can starve later subjects.
  2. Find Cases Like This: the hourly limit is checked under the per-user lock, which a rollback releases before the
     counting audit row is written, so parallel requests can pass the limit.
  3. `ai-writer` loads the whole `.env` (NAPIX, JWT and mail secrets) through `env_file`; the compose test checks
     only the `environment:` block.
  4. The summary passage view does not re-check that the cited document is still a non-archived court order.
  5. `_trigger` records `claimed` for any first version written without a request, claimed or not.
  6. `rewrite_count` / `rewrite` count every current summary, while the queue offers fewer; `counters.skipped` mixes
     two meanings.
  7. Earlier-round advisories still open: case vectors retired when the embedding loop stops early (decision 31);
     DIRTY_SQL misses reused-embedding chunks until the 01:45 reconcile; `ix_research_case_vectors_sheet_embedding_id`
     missing from `schema.md`; the data-health `summaries` block reads `source_failures` and the last job outside
     `isolated()`; `_read_only` defined but unused; missing test `test_order_summary_read_rule_documents_view`.
- To track (design Deviation 14): the judged recipe check of decision 5 (orders-only or sheet-only leading sheet +
  orders by more than 10 points of precision@5 would change `CASE_VECTOR_RECIPE` and rebuild every vector) is handed
  to the integrator after deploy.

## Deviations
Recorded in the design note (deviations 1 to 16). Merge deviation: the follow-up row number (300, not 294).

## Deploy (not done here; the owner's step)
`migrate` (0044), then `init`, `docker compose build`, `ai-writer` service started with the court-data switch carried
for the other services, `ollama` chat model available; see the decisions log entry.

## Load status
`aslms queue-status` from the host printed nothing within 100 s (no reachable database from the host shell in this
run; the shared stack was not touched). Not recorded.

## Push
See the final return of the integrator run: `main` and the tag pushed fast-forward only when the remote accepted them.
