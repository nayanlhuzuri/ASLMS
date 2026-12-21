# Design: Guides catch-up 2 (documents only)

```
slug: guides-catch-up-2
status: approved
author: architect
date: 2026-12-21
approved_by: owner on 2026-12-21 (row 314 folded in; the design as written)
```

## Context
Backlog row 324 (owner, 18 Dec 2026: "a documentation cycle straight after row 323, the same kind as row 307"). The
three reader documents were last brought up to date by row 299 `manual-case-entry-guides` on 13 Dec 2026: Software
Documentation 1.16 (`docs/software-documentation/build.js`), Hosting Guide 1.9 (`docs/hosting-guide/build.js`) and
`docs/ASLMS_Process_Workflows.md` (section 4.11). Since then these were built, and all but row 329 deployed (decisions
log, entries of 15 to 20 Dec 2026):

| Row | What | State on 21 Dec 2026 |
|---|---|---|
| 298 | Enter From a Sheet (migration 0047) | deployed 15 Dec; the guides still say it "goes into service with database version 0047" |
| 315 | Insights fixes: a case-type save no longer answers 500; a Compliance click keeps the department and Claimed; a shared link to a view the viewer may not see opens their own view with a note and Clear Filters; charts one column below 820 px | deployed 15 Dec |
| 253 | Precedent notes, backend (migration 0048, runner in the `api` process, `PRECEDENT_*`) | deployed 15 Dec, `PRECEDENT_NOTES_ENABLED` false |
| 284 | AI Summary and Similar Cases tabs, the order summary block, Find Cases Like This, the AI Summaries section on Data Collection | deployed 17 Dec |
| 285 | Precedent notes portal: the Write dialog, the card, the note page, the Data Collection section | deployed 18 Dec, notes still off |
| — | `SUMMARIES_ENABLED` switched on by the owner | 18 Dec 2026, 14:23 |
| 326, 327 | Summaries no longer wait for the court work; each sentence an object with its sources; prompt version 2; `SUMMARY_NUM_PREDICT` 1000 | deployed 19 Dec |
| 329 | Writer queue past held cases, lasting "not read yet", mark tidying, `rewrite` trigger, sources added that hold the facts, prompt version 3, a summary's first sentence removed like any other (owner's answer (b)) | merged 21 Dec (793a2af), deploy pending |
| 323 | Home page label and reduced motion, API reference `before_gate` | deployed 19 Dec; no guide sentence is known to be wrong |

Row 308 `runbook-catch-up` (six gaps in `docs/operations.md` and two notes found by row 307) is folded in by the row
itself. The runbook already gained section 32 (precedent notes, row 253) and section 33 (the `ai-writer`, rows 252,
326 and 329), so of row 308's point 3 only the courts and District Court masters and the manual-entry lookup settings
are still missing. Row 319's point 5 ("the two Word guides and the runbook section for `ai-writer`") is this row.

What is in the guides today, read from `build.js`: section 6.5 already describes Similar Cases and Case Summaries as
"built and deployed in the server (6 December 2026) … switched off until their screens are ready", the `ai-writer` as
writing "only while the court work and the Case Assistant are idle", `SUMMARY_NUM_PREDICT` as 700, system health as
"ten ASLMS services", the latest database version as 0047; precedent notes are not mentioned anywhere; Annexure E has no
summary; the Process Workflows document has no walk-through of AI summaries, Similar Cases, Find Cases Like This or
precedent notes (rows 284 and 285 left it unchanged while the switches were off).

**Not covered.**
- Code, configuration, tests' behaviour, migrations, endpoints, settings: none change. The one allowed code-adjacent
  output is a throwaway script under the scratchpad for Annexure E (decision 6), never committed.
- Row 317's live checks (precedent notes Verification 2 to 5 and 7 on the owner's machine) and the guide text that
  needs their results (decision 3).
- Row 325 `system-health-tabs` (not built) and row 328 (tests only).
- Live figures from the dev database (counts of summaries written, case vectors): none are queried; the guides quote
  only measurements already recorded in the decisions log or reports.
- `docs/schema/schema.md`, `.env.example`, `docs/team/README.md`: no change (no table, variable or command is added).

## Decisions

### A. Scope and boundaries

1. **The documents describe `main` at the start of the build, with each part's deployed state from the decisions
   log.** Row 329 is described as built; section 13.1 of the Software Documentation and the Hosting Guide's revision row
   say whether it is deployed on the build day (read from the log, never assumed). *Alternative:* wait for row 329's
   deploy (rejected: it holds the cycle on an owner-gated window; the behaviour is merged and approved).

2. **Rows folded in.**
   - **Row 308, all six points** (the row itself says so). Each is closed as decision 10 says.
   - **Row 314 `manual-case-entry-guides-followups`** (two sentences in the same three files: the refused-sheet exit
     code and the 409 `open_cases` on deactivating a forum). Recommended because the same guides are regenerated in
     this cycle and the runbook section 31 carries the same wrong exit code (it says "1 the sheet was refused"; the
     code, `cli/case_entries.py` 246-250, sends every `ImportRefused` to exit 2 and gives exit 1 to lookups still
     waiting, `WorkflowError` and the not-checked states). The owner strikes this line at approval to keep row 314
     separate; otherwise row 314 is marked folded into row 324.
   - **Row 317 point (3)**, the "Amended by `precedent-notes`" line in `docs/design/assistant-ollama.md` "Not covered",
     and the matching "Amended by `similar-and-summaries`" line that row 252's decision 1 asked for and that was never
     written. Two lines beside the existing `research-index` amendment; the original text is kept.
   - **Row 319 point (5)** (the guides and the `ai-writer` runbook section).
   *Alternative:* a separate cycle for each (rejected: every one edits the same files and is regenerated once).

3. **Boundary with row 317 (precedent notes live checks and guides).** This row writes precedent notes into the three
   documents as built and deployed, **switched off until the owner's live check** (owner checklist B2 to B4). Row 317
   keeps: (1) its live checks; (2) Annexure E's worked precedent note (its Verification 7 needs the real local model);
   (3) the measured times and the "switched on" wording once B4 passes, as a short revision of each guide. The scribe
   rewrites row 317's backlog text at the end of this cycle to say exactly that. *Alternative:* leave all precedent
   text to row 317 (rejected: the owner's row asks for rows 253 and 285 now, and the feature, its switch and its
   screens are deployed).

### B. Software Documentation 1.17

4. **Version 1.17, one revision row** ("Brought up to date with the system of <build date>: AI summaries in service
   since 18 December 2026 …, Similar Cases and Find Cases Like This, precedent notes built and switched off until the
   owner's check, Enter From a Sheet in service, Insights refinements"). The cover's version and date change; the
   document-scope line in section 1 ("as built on 13 December 2026") moves to the build date.

5. **Content, section by section** (the developer reads each named design note for the facts; every sentence below is
   a topic, not final wording):
   - **2 (overview table)** the Local model row: summaries in service, precedent notes built and switched off.
   - **4.5 Case page**: the tab list gains **AI Summary** (second, after Overview) and **Similar Cases**; one paragraph
     each, from `docs/design/similar-and-summaries-portal.md`: the AI label strip, facts line, parts with citation
     buttons, orders not read, removed sentences, Versions, every state in words (Writing, Out of Date and Refreshing,
     Withheld, Switched Off); Similar Cases with matching passages and Court Record Only for a case the reader may not
     open. The order summary block under What the Order Says for judgments and final orders.
   - **4.11 Case Assistant**: Find Cases Like This and Ask About These Cases with the chosen-cases chip (up to 10) on All
     Court Orders; **Write a Precedent Note** (the dialog, the Precedent Notes card, the note page with progress,
     entries by year then outcome, cited passages, Copy to Note, Write Again and versions, the words for Stopped Early,
     Withheld by the Checks and Text Has Changed), stated as switched off until the owner's check, from
     `docs/design/precedent-notes-portal.md`. A note is its officer's own: another officer or the Super Administrator
     is told it is not one of theirs.
   - **4.12 Insights paragraph** (row 315): a shared link to a view the viewer may not see opens their own view with a
     note and Clear Filters; a Compliance click keeps the department and Claimed. The existing sentence "another person
     opening it sees only the counts of their own view" stays.
   - **4.14 Data collection and system health**: the AI Summaries and Precedent Notes sections (counts only, the switch
     shown) and Cases Ready for Similar Cases on the Research Index section; the number of ASLMS service checks read
     from `backend/aslms/services/system_health.py` (the text says ten; row 325 counts thirteen).
   - **4.18** Enter From a Sheet: "in service since 15 December 2026" in place of the 0047 condition.
   - **6.2 table, 6.5 "Similar cases" and "Case summaries"**: in service; summaries switched on by the owner on
     18 December 2026; written beside the court work and never waiting for it, a person's question first (the writer
     gives way within about half a second), one subject at a time (row 326); each sentence returned with its own list
     of sources and the marks placed by ASLMS (row 327); a sentence whose quote, date, number, case number or name is
     not in the sources it cites gets at most two added sources among those given that hold it, never for an uncited
     sentence or an outcome word; a summary is withheld when more than half its sentences are removed, none cited is
     left, or (an order summary) no "What the Court Decided" sentence is left; unlike an answer, a summary's first
     sentence is removed like any other (owner, 20 December 2026); "Its text has not been read yet" and the background
     wait of `SUMMARY_WAIT_HOURS` (row 329). Source: runbook section 33 and the two `summaries-no-court-wait` notes.
   - **6.5 new subsection "Precedent notes"**: the search (row 251's hybrid search, one order per case, up to 12 cases),
     one local-model call per order, the per-sentence check and citation, grouping by year then outcome, versions and
     Write Again, the limits (per officer per day, the queue, the note's time), the runner in the `api` process giving
     way to questions, Stopped Early after a restart, court information only, private to its officer, the issue's words
     never in the audit log, the address, a toast or another screen. Switched off until the owner's check. From
     `docs/design/precedent-notes.md` decisions 2 to 22.
   - **7 architecture table**: the `ai-writer` row reworded (beside the court work, gives way to questions and to a
     precedent note); the `api` row names the precedent runner.
   - **8 data design**: the order-readings row gains precedent notes, their versions and entries (append-only).
   - **9 security**: precedent notes private to the officer, court information only, issue words not audited.
   - **13.1 Status**, **13.2 Variations**: the Similar cases and summaries row's "switched off until their screens are
     built" goes; a new row "Precedent notes through SourceTrace" → "written by the local model inside ASLMS, each
     sentence checked and cited, private to the officer; switched off until the owner's check" → "Owner's case research
     plan of 12 Nov 2026 (local first); design approved 26 Nov 2026" (precedent-notes decision 1). **13.3**: entries
     now built leave the list; the row 319 optional server additions (a passage route for Find Cases Like This, case
     numbers with chosen cases) and row 311 (reports' Court and Forum filter) stay or are added as planned.
   - **Annexure A**: the Summary writer row reworded as in section 7; a "Continuous (`api` process)" row for the
     precedent note runner, no court call, idle while switched off.
   - **Annexure D**: "Precedent note", "Added source" (a source ASLMS adds to a sentence that holds its fact), "Withheld
     summary".
   - **Annexure E**: decision 6.

6. **Annexure E gains a summary example (E.14 to E.16), produced by the real checks, never written by hand.** The
   owner asked on 12 Nov 2026 for "the sample case's summary and its citations" (design `similar-and-summaries`, scope
   and decision 30, Verification 7). The developer builds it in a throwaway test database from the masked fixtures
   already used by Annexure E (`backend/tests/fixtures/orders/judgment_parts.txt` and `final_directions.txt`, masked
   case numbers `WP(C)/XXXX/2024` and `WA/XXX/2023`), with a **scripted writer reply** (the pattern of
   `backend/tests/db/test_summaries.py`, the scripted connector of the test suite) holding one deliberately wrong date
   and one sentence whose name is only in a source it did not list, and runs it through the services of `main`
   (prompt version 3: sentence objects, marks placed, sources added, the sentence check). The annexure shows: the
   sources given (labels), the scripted reply, each sentence's result (kept, source added, removed and why), the
   stored summary with its removed-sentence note, and the rule that differs from an answer (the first sentence).
   It is labelled "scripted reply prepared for this example" exactly as E.13 is labelled illustrative. The script
   lives under the scratchpad and is not committed; its printed output is kept with the build report.
   - **Deviation from `similar-and-summaries` decision 30**: the "Similar Cases list of a masked case" is **not**
     added. Over a test database of two fixture cases a list shows nothing true about the collection, and a list from
     the live database would carry real names. Section 6.5's recipe text stands in its place. Flagged for the owner.
   - If the example cannot be produced without changing committed code, the developer stops, records why in the
     report and opens a follow-up row; nothing is written from imagination (CLAUDE.md, never fabricate).
   - The annexure's title becomes "Worked example: two orders from text to answer and summary"; the contents and
     `TOC_PAGES` follow.

### C. Hosting Guide 1.10

7. **Version 1.10, one revision row; content:**
   - **1.2 / references table**: `docs/design/precedent-notes.md`, `precedent-notes-portal.md`,
     `similar-and-summaries-portal.md`, `summaries-no-court-wait.md` and `-followups.md`; "summaries switched off" goes.
   - **2.1 services table**: the `ai-writer` row (beside the court work, gives way to a question or a precedent note,
     idle only while `SUMMARIES_ENABLED` is false); the `api` row names the precedent runner; the `pgbouncer` row as
     today.
   - **2.3 The Case Assistant on one VM**: the chat model is shared by questions, summaries and precedent notes, in
     that order of precedence; one GPU.
   - **6.10** rewritten: summaries switched on 18 Dec 2026; the settings table with `SUMMARY_NUM_PREDICT` **1000** (the
     guide says 700; `core/config.py` and `.env.example` say 1000) and every default re-read from `core/config.py`;
     switching on and off (`.env` line and the recreate of `api` and `ai-writer` with the switch carried, as owner
     checklist B1 and B5); prompt versions and why a withheld summary is written again; the commands
     (`aslms summaries status | write | rewrite`, `aslms similar --case | --describe`).
   - **New 6.11 "Precedent notes"**: the eight `PRECEDENT_*` settings with defaults, the two conditions
     (`ASSISTANT_MODE=ollama`, `RESEARCH_INDEX_ENABLED=true`) and the preflight's context check, the runner in `api`,
     the restart behaviour, `aslms precedent-notes status | search | check`, switched off until the owner's check.
   - **8.8 Database versions**: "the latest database version is 0048, applied 15 December 2026"; a 0048 row
     (precedent notes; the downgrade refuses while any note exists; restore the `pre-migrate` backup); the 0047 row's
     "applied with the next release" goes.
   - **9.4 PgBouncer and the connection budget**: decision 9.
   - **9.6 Scheduled jobs**: the `ai-writer` row reworded; a precedent runner line (continuous, in `api`).
   - **9.9 Common problems**: a summary shown as Withheld (what it means, `aslms summaries status`, never relax the
     check); 503 `precedent_busy` (queue full) and 429 (daily limit); the Summary Writer check text unchanged.
   - **9.10**: row 314 point (1), the exit codes as the code has them.
   - **10.3 After every update**: `ai-writer` running and, with summaries on, the Summary Writer check green.
   - **Annexure B**: a Precedent notes row (eight settings); the Summaries row unchanged in names.
   - **Annexure C**: `aslms precedent-notes status | search | check`; `aslms courts list`, `aslms masters sync --dc
     [--dry-run]` if not already listed.
   - The switch prefix is read from `switch.md` as today; no `.js` file carries the switch (the guard hook allows it
     only in documentation suffixes).

### D. Runbook and notes (row 308)

8. **`docs/operations.md` changes.**
   - **Section 1**: `postgres` image `aslms/postgres:16.15-pgvector0.8.7` (built from `infra/postgres`); a new
     `ai-writer` row ("the summary writer, `aslms ai-writer run`, as `aslms_app` through PgBouncer; section 33"); the
     `pgbouncer` row names `ai-writer` among its clients; the `api` row names the precedent runner (section 32).
   - **Section 6 step 2**: `docker compose stop api worker worker2 scheduler web ai-writer pgbouncer`; **step 4** writes
     the `up` with the court-data switch carried, in the form section 11 and section 33 already use.
   - **Section 18**: the PgBouncer clients include `ai-writer`; the connection budget text per decision 9.
   - **Section 30** gains `ENTRY_LOOKUP_TTL_MINUTES` (30) and the two District Court settings it relies on
     (`NAPIX_DC_STATE_CODE`, `NAPIX_DC_SEARCH_FLOOR`), defaults re-read from `core/config.py`.
   - **Section 31**: the exit codes corrected (row 314 point 1).
   - **New section 34 "Courts, forums and the District Court masters"** (rows 294 and 304): the one `courts` list and
     its families; forums kept by the Super Administrator (Courts and Forums, `admin.courts`), a forum with Open
     entered cases cannot be deactivated (409 `open_cases`); `masters-dc-weekly` on Sunday 04:45 IST (the District Court
     masters, then the High Court case types of GAHC02 to GAHC04 against the **High Court** allowance), claimed only
     while the family window allows; `aslms masters sync --dc [--dry-run] [--hc-case-types …]` and `aslms courts list
     [--level] [--family] [--q] [--inactive]`, options read from `cli/courts.py`; reading the result in the job's
     `job_runs` row. Facts from `docs/design/manual-case-entry.md` and the row 294 report; nothing new is decided.
   - **Pilot go-live checklist**: `ai-writer` running; the summaries and precedent-notes switches as the owner set them.

9. **Connection budget (row 308 point 4): document, do not change the check.** The preflight formula
   (`NAPIX_REQUEST_SLOTS + 2 + 1 + DB_APART_POOL_SIZE + 4 ≤ PGBOUNCER_DEFAULT_POOL_SIZE`, 16 of 20 with the defaults)
   stays as coded. Runbook section 18 and Hosting Guide 9.4 add one paragraph: the `ai-writer` and the precedent runner
   use short transactions and give the connection back before every model call, so each holds at most one server
   connection at a time, briefly, inside the reserve of 4; the busiest real use with the defaults is 17 of 20. The
   developer confirms this by reading `services/ai_writer.py`, `services/summaries.py` and
   `services/precedent_runner.py` (each model call is made outside a `session_factory()` block); if either holds a
   connection across a model call, the developer writes the true figure, records it as a finding in the report and
   opens a follow-up row for the check, and changes no code. *Alternative:* add the `ai-writer` to the formula
   (rejected here: that is a code change to `services/preflight.py` and its tests, outside a documents-only row; the
   owner can ask for it as its own row).

10. **Row 308's other points.**
    - Points 1 to 3: decision 8 (the `ai-writer` section is section 33, already written; this row adds what section 33
      lacks: its row in section 1, the stop list, the budget).
    - Point 5: `docs/design/similar-and-summaries.md` gets two inline markers, "(built as 0044; Deviations 1)", beside
      "This row takes **0043**" and the heading "Migration 0043"; nothing else in that approved note changes.
    - Point 6: every current document already lists ten `RESEARCH_*` settings (runbook section 28, Hosting Guide 6.9 and
      Annexure B, `.env.example`). "Nine" survives only in the decisions log entry of 23 Nov 2026 and the done row 276,
      which are history and are not edited; this cycle's decisions-log entry states the correction in one line.

### E. Process Workflows

11. **`docs/ASLMS_Process_Workflows.md`**, in the owner's plain words, as the portal designs asked (row 284 decision 26,
    row 285 decision 23):
    - **4.9** gains three parts: "Reading a case's AI summary" (how to check a sentence against its order, what
      Writing, Out of Date and Refreshing, Withheld, Switched Off, "Its text has not been read yet" and an added source
      mean); "Similar cases and Find Cases Like This" (how to find them and ask about them; Court Record Only);
      "Precedent notes" (how to write, read, check, write again and copy into a case note; Stopped Early, Withheld by
      the Checks, Text Has Changed), headed as switched off until the owner's check.
    - The Insights note (rows 258 and 259) gains row 315's shared-link and Compliance behaviour.
    - **4.11** gains row 314 point (2) (a forum with Open entered cases cannot be deactivated).
    - **2.2** schedule table: the summary writer as continuous and beside the court work.
    - **5 Data handling at a glance**: AI summaries and precedent notes use court information only, never notes,
      remarks, internal documents or drafts; a precedent note is seen only by its officer.
    - The "Describes" line gains: "and, as built on `main` on <build date> (rows 252, 253, 284, 285, 298, 315, 326,
      327 and 329): AI summaries, Similar Cases and Find Cases Like This (4.9), precedent notes switched off until the
      owner's check (4.9), the Insights refinements (4.9) …". Section 6 gains nothing: the first-sentence rule was
      decided by the owner on 20 Dec 2026.

### F. Method

12. **Every number and default is re-read from the code, not copied from an older guide**: the service checks from
    `services/system_health.py`, the settings from `core/config.py`, the jobs from `jobs/celery_app.py`, the CLI options
    from `aslms/cli/`, the functions from the seed (`ref.json`, kept by `test_guides_ref_snapshot.py`; 63 expected,
    since migration 0048 adds no function and rows 284 to 329 have no migration; the snapshot test decides).

13. **Generation and rendering as each folder's README says**: `docx@9.5.1` installed under the scratchpad, never in
    the repository; both guides rendered to PDF with LibreOffice; the Software Documentation's `TOC_PAGES` and the
    Hosting Guide's `toc.json` (by `toc.py`) corrected from the rendered copies; both READMEs updated if a date or
    count they state changes (the Software Documentation README's "13 Dec 2026 (63 functions, 10 user types)").

14. **Small companions.** `docs/owner-checklist.md` B1 ticked "done 18 Dec 2026 (switched on at 14:23)"; row 319's
    backlog text notes points 3 and 5 done; row 308 (and row 314, decision 2) marked folded into row 324; row 317's text
    narrowed (decision 3). The decisions log gets one entry; `CLAUDE.md`'s current-focus line is the scribe's.

15. **Plan.** No new deviation from the plan. The guides record the two variations already approved (summaries and
    similar cases written locally, decision 1 of `similar-and-summaries`; precedent notes written locally, decision 1 of
    `precedent-notes`). The one departure from an approved note is decision 6's omitted Similar Cases list.

## Data
None. No table, column, index, reference code or migration. `docs/schema/schema.md` is unchanged.

## Services
None. No module changes. The Annexure E script of decision 6 calls existing services from the scratchpad and is not
committed.

## API
None. No endpoint, field, error code or `Permission` changes; the published API reference is not regenerated.

## Jobs
None added or changed. The documents describe the existing jobs (`masters-dc-weekly`, `entry-recheck`,
`case-imports-abandon`, the `ai-writer` service, the precedent runner) as coded.

## Tests
No new test is required (documents only). These must pass on the branch:
- `backend/tests/unit/test_guides_ref_snapshot.py`: `ref.json` still equals the seeded codes (63 functions, 10 types).
- `test_branding.py` (no agency names in the documents), `test_wording_guard.py` (no eOffice words, "Assign" not
  "Allot"), `test_openapi_docs.py` and the other docs-reading tests that row 307 ran (`test_api_reference_outputs`,
  `test_ci_workflow`, `test_repo_policy`).
- `ruff check .` (unchanged code).
The full `pytest -q` and `docker compose build` are not needed when `git diff main...feature/guides-catch-up-2
--name-only` lists only `docs/` files (and no file under `backend/` or `frontend/`); CI runs the full suite on push.

## Verification
1. `git diff main...feature/guides-catch-up-2 --name-only` lists only files under `docs/` (the three documents, the
   two `build.js`, `toc.json`, the READMEs, `docs/operations.md`, the two design-note amendments, the owner checklist,
   the backlog and the decisions log).
2. Both guides regenerate from `build.js` without error and render to PDF; the contents pages match the rendered page
   numbers (`TOC_PAGES`, `toc.json`); the revision rows read 1.17 and 1.10.
3. A text search of the rendered PDFs and the Process Workflows finds no stale phrase: "switched off until their
   screens", "only while the court work", "`SUMMARY_NUM_PREDICT`" with 700, "ten ASLMS services", "latest database
   version is 0047", "goes into service with database version 0047"; and finds "Precedent note" in the Software
   Documentation (4.11, 6.5, 13.2, Annexure A and D), the Hosting Guide (6.11, Annexures B and C) and Process
   Workflows (4.9).
4. Each settings table's defaults equal `core/config.py` and `.env.example` (`SUMMARY_*`, `PRECEDENT_*`, `ENTRY_*`,
   `NAPIX_DC_*`); each CLI line runs `--help` cleanly in the `api` container (read-only).
5. Annexure E's summary example is the printed output of the scratch run (kept in the report), and every Kept,
   Source Added and Removed line matches it.
6. The connection-budget paragraph's statement (decision 9) is backed by the code lines the developer cites in the
   report.
7. The owner reads Software Documentation 4.5, 4.11, 6.5 and Annexure E, Hosting Guide 6.10 and 6.11, runbook
   section 34 and Process Workflows 4.9.

## Open questions
None. Two recommendations for the owner to confirm or strike at approval: folding in row 314 (decision 2) and leaving
the Similar Cases list out of Annexure E (decision 6).

Owner, 21 Dec 2026: approved with row 314 folded in; both recommendations stand as written.

## Deviations

1. **Runbook section 34 does not read `masters-dc-weekly` from a `job_runs` row** (decision 8 said "reading the result
   in the job's `job_runs` row"). The job (`jobs/celery_app.py`, Sunday 04:45, `schedules.enqueue_dc_masters`) only
   queues `fetch_queue` rows of kind `masters` and writes no `job_runs` row of its own. Section 34 tells the operator to
   read the queue and Failed Fetches on Data Collection, the court call log and `aslms courts list --family dc` instead.
   No code was changed.
2. **Annexure E omits the Similar Cases list of a masked case**, as decision 6 recommended and the owner approved on
   21 Dec 2026 (a departure from `similar-and-summaries` decision 30). Annexure E.16 says so in one sentence and points
   to section 6.5.
3. **Software Documentation 13.2: the approval date of the "Similar cases and summaries" variation corrected** from
   "5 Dec 2026" to "26 Nov 2026", the day the owner approved `similar-and-summaries` (and `precedent-notes`); the new
   "Precedent notes through SourceTrace" row gives the same date.
4. **Two stale lines outside the listed sections were corrected in the Process Workflows**: the "How ASLMS reads an
   order" note said row 250 was "not yet deployed" (deployed 17 Nov 2026), and the section 4.6 table said System
   health watches "ten ASLMS services" (ten, and three more when switched on). Both are facts from the decisions log
   and `services/system_health.py`.
5. **Annexure E's scripted run.** The scratch test (`test_annexe_summary.py` under the scratchpad, not committed) ran
   against a throwaway container of the project's `aslms/postgres:16.15-pgvector0.8.7` image on port 7433, migrated to
   0048 by the test fixtures; the dev database was not touched. The case was set Disposed (10.03.2025, DISPOSED OF) as
   the masked order says, and the order read into Facts (S2), Reasoning (S3) and Conclusion (S4) by the order reader.
   The scripted reply's wrong date (12.08.2023 for 12.08.2024) is the summary's first sentence, so the run also shows
   the summary's own first-sentence rule.
