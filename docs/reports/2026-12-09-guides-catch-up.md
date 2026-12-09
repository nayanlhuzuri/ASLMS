# Guides catch-up (row 307 `guides-catch-up`)

Merged 9 Dec 2026 as 0b16fa6, tag `feature/guides-catch-up-done`. Documents only: no code, no migration.
Rows 276 (`research-index-docs`) and 290 (`general-requests-guides`) are folded into this row.

## What changed
- `docs/ASLMS_Software_Documentation.docx` 1.15 (generator `docs/software-documentation/build.js`, `ref.json`,
  `README.md`): brought up to date with 9 Dec 2026 (meaning search, general requests, similar cases and
  summaries, per-family quota window, District Court client, courts and forums, manual case entry).
- `docs/ASLMS_Hosting_Guide.docx` 1.8 (`docs/hosting-guide/build.js`, `toc.json`): brought up to date with
  9 Dec 2026 (pgvector `postgres` image, `ai-writer`, `worker2`, per-family window, migrations through 0046).
- `docs/ASLMS_Process_Workflows.md`: general requests walk-through.
- `docs/backlog.md`: rows 307, 276, 290 done; new row 308 `runbook-catch-up` (todo) for gaps in
  `docs/operations.md` found during the cycle.
- Both Word files were rendered with LibreOffice and checked.

## Gates (documents-only diff)
- `git diff main...feature/guides-catch-up --name-only`: only `docs/` files.
- `ruff check .`: all checks passed.
- Docs-reading tests (`test_api_reference_outputs`, `test_openapi_docs`, `test_ci_workflow`, `test_repo_policy`,
  `test_branding`, `test_wording_guard`): 1091 passed.
- Full pytest and `docker compose build` not run (no code, compose or migration file changed); CI runs the full
  suite on push.
- CI on main: the run for bda2d45 (48269101819) hit the backend job's 45-minute limit (slow runners, as on
  25 Nov and 6 Dec) and was rerun; at the time of this merge it was still in progress and was not waited for.

## Review findings
Two blocking and six advisory findings, all fixed in fea9ebd and checked.

## Deviations
None. The owner's own files (`docs/LIMBS_*.docx`, `.claude/skills/design-taste-frontend/`) were left unstaged.

## Follow-up
Row 308 `runbook-catch-up`.

## Load status
Not taken (documents-only change).
