# Cycle report: filter-loading (row 286)

Merged 1 Dec 2026 into `main` as one squash commit, after row 283 `api-reference`. Frontend only, no migration, no API change.

## What it does
- One kit updating state (`frontend/src/components/ui/updating.tsx`): a moving bar, the earlier content dimmed and not clickable (`inert`, `aria-busy`), a polite "Updating…" announced beside the busy area, shown after about 150 ms and held at least about 300 ms; a still bar under reduced motion.
- Every filtered list keeps its content while new results load; the skeleton shows only on first load.
- Insights shows the updating state from the click, covering the debounce. The State Cases tile is gone; the Cases tile reads "Cases (State Cases Only)" or "Cases (All Cases)". API and exports unchanged.

## Gates
- Worktree: vitest 119 files, 2,987 tests; production build by `docker build`; uicheck 207 routes and states at four widths, 0 findings.
- Review: three advisories (Cause List controls on the stale day, status inside `aria-busy`, stale rows keyboard-reachable), all fixed with tests.
- On the merged tree: typecheck, lint and vitest (119 files, 2,987 tests) green.

## Deploy
A `web` rebuild from `main`, the build ID checked, deployed with row 283.
