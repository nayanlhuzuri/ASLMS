# Report: summaries-long-cases (row 330)

Date: 22 Dec 2026. Branch `feature/summaries-long-cases`, squash-merged to `main` as 81fc4fc, tag `feature/summaries-long-cases-done`.

## What changed
- Summary prompt version 4: procedural history only for orders that decided or directed something, at most 6 sentences of at most 25 words (`services/summaries.py`, `services/cited_writing.py`).
- Length counted after the sentence checks; a case summary still too long drops its oldest history sentences first, never the about, position, directions or latest history; order summaries are never shortened. A reply still too long is stored as a withheld version with reason `too_long`.
- Portal: "ASLMS Left Out N Sentences on Earlier Orders" with a link to the Orders tab (`SummaryBlock.tsx`, `messages.ts`), uicheck state `summary-shortened`; additive `shortened` on the summary version in the API; API reference regenerated.
- Precedent notes: tidied marks and supplemented sources as for summaries (`precedent_notes.py`, prompt version 2); `SUMMARY_NUM_PREDICT` default 1500.
- No migration, no new setting; `schema.md` clauses updated; decisions log, design notes and runbook sections 32 and 33 updated. 37 files.

## Gates
- `ruff check .`: All checks passed.
- `pytest -q`: 5926 passed, 3 skipped (1 h 47 min), all green on the one clean run. (A second, cut-short run I started by mistake was stopped before the real run was judged; the real run alone is reported.)
- `docker compose build`: succeeded.
- Screen check (private network, temporary images, shared stack untouched): 1,344 passed, 20 skipped, `findings.json` empty, four widths including `summary-history-shortened`.
- CI on `main` (bf4c052): success. Tree clean apart from the owner's three files. Design status approved; backlog row and decisions-log entry present.

## Review findings and how each was closed
1. Stored `checks` counts taken before the history fit: advisory, open, follow-up row 331.
2. `shortened` counts items, not sentences, so the note can understate: advisory, open, follow-up row 331.
3. uicheck for `summary-shortened` at four widths not run by the review: closed here, run by the integrator, 0 findings.

## Deviations
None.

## Follow-up rows
331 `summaries-long-cases-followups`.

## Deploy
The deploy is the owner's step: rebuild and recreate `api worker worker2 scheduler web ai-writer` with the court-data switch on (no migration), then the design note's live Verification on the case ASLMS/GHC/CASE/2026/017702 (`aslms summaries write --case`).

## Load status
`aslms queue-status` (through the api container): dossier 84,116 done, 3,601 pending; causelist_day 431 done; order_pdf 409,062 done; collection running.
