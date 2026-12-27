# Design: Hearing business review advisories (row 221 follow-ups)

```
slug: show-business-new-hearings-advisories
status: approved
author: architect
date: 2026-12-27
approved_by: owner on 2026-12-27, as written
```

## Context
Backlog row 345 (integrator, 27 Dec 2026): the seven review advisories of row 221 `show-business-new-hearings`
(design `docs/design/show-business-new-hearings.md`, approved 26 Dec 2026; merged 27 Dec 2026; deployed 27 Dec 2026
from `main` at 8556d14 with `HEARING_BUSINESS_FROM=2026-12-27`). The plan's Annexure of NAPIX APIs names Show
Business "with each new hearing" for the "Proceedings timeline". Row 221 built that. This row tidies the edges the
review found. It adds no feature.

State of the live database (read only, 27 Dec 2026): migrations up to 0052 applied; `ref_event_type`
`hearing_business_recorded` at sort order 490; `hearing_business_checks` empty; no `show_business` queue row; all
496,871 `case_hearings` rows are `source = dossier` (none `show_business`, none `manual`), none with
`business_text` or `short_order_text`. The latest held hearing is 23 Dec 2026 (court vacation), so the first asks
come after the court's next sitting. Nothing has been written that needs repair.

The seven points, and where each stands:
1. **Sort order 49 against the seed's 490.** Closed before 0051 was applied: commit 707b1f3 (owner-approved, 27 Dec
   2026) set 490 in the migration, and the live row reads 490. All that is left is a guard test (decision 1).
2. **Checks never closed.** A check whose asks end in a gateway fault (`NapixUnavailable`, the empty HTTP 200, an
   auth or gateway error, a protocol error) keeps `state = 'waiting'` with its old `next_ask_on`. The 21:30 job
   revives its queue row every night, so it is never closed and is asked again for ever. A check whose case is merged,
   loses its CNR or loses its court family after registration is left out of `due_refs`, so it also stays `waiting`
   for ever and is counted as waiting.
3. **Unmapped status codes.** `client._raise_for_status` raises `NapixInputError` for every status it does not map
   (601 `INVALID_DATE`, 602, 609, 616, 624, 632 to 634, and any unknown code). `hearing_business.ask` reads every
   `NapixInputError` as `input_refused` and ends the check at once. If the court's real answer for a hearing whose
   business is not yet recorded is such a code (601 is likely), every check would end on day 1.
4. **Orphan `show_business` rows.** Neither `ask` nor the full-record apply locks the case before it reads the case's
   hearing rows. If an ask and a full record of the same case run at the same time in the two worker slots, each can
   add a row for the same date without seeing the other's. The court's text then stays on a `show_business` row
   beside the dossier row, and later full records never adopt it. Separately, when a full record's (date, purpose) is
   already held by a `manual` row, `_sync_hearings` matches that manual row, and a `show_business` row of the date is
   left on its own.
5. **`short_order_text` of `manual` rows.** Since the row 221 review fix, Case Details (`assistant_sources`) and the
   research case sheet (`research_index.sheet_inputs`) read `business_text` only from court rows. They still read
   `short_order_text` from every row, so a `manual` row's "Pending" or "Disposed: …" (the officer's Update After
   Hearing record, manual-case-entry decision 45) reaches Case Details and the State-wide sheet. This predates row
   221.
6. **A missing test.** The current test proves only the text `sheet_inputs` builds. It does not prove that the sheet
   pass writes a new sheet only for the case whose hearing changed, or that `manual` rows are left out.
7. **Documents.** The Software Documentation still says Show Business is "used only for the system health test"
   (section 5, Annexure C) and does not list the 21:30 job (Annexure A). `docs/napix_integration_notes.md` §7 does not
   say that Show Business is now in daily use.

Not covered (for the scribe to propose as follow-ups, not built here):
- When a full record's (date, purpose) matches a `manual` row and no `show_business` row of the date exists,
  `_sync_hearings` writes the court's hearing date, bench, list type and judge onto the officer's row. This has been
  true since row 295 and is unchanged here.
- An Update After Hearing on a hand-entered case that has its CNR moves `cases.last_hearing_date`, so the job
  registers a `court_status` check for the officer's date. The court is asked, which does no harm.

## Decisions
1. **Point 1: no change, one guard.** The fix is in the applied 0051 (707b1f3), so the migration is not edited again
   and no new migration is needed. `test_migration_0051` asserts sort order 490. A new guard test checks that every
   `ref_event_type` row a migration inserts carries the seed's sort order (0051 at 490, 0052 at 500), so a
   migration and the seed can never disagree again. *Alternative:* fix the seed to 49 (rejected: 490 is the seed's
   rule, `order * 10`).
2. **Point 2: a waiting check ends `not_given` once the run's IST date D is later than its hearing date H + 14.** The
   21:30 job does this first, in a new step `expire_overdue(session, d)`:
   `UPDATE hearing_business_checks SET state = 'not_given', next_ask_on = NULL WHERE state = 'waiting' AND
   business_date < :d - 14`. It applies whatever the case's state (merged, no CNR, no family). It runs even when
   `HEARING_BUSINESS_FROM` is empty or `HEARING_BUSINESS_DAILY_MAX` is 0, because closing is not asking. In a dry run
   it is counted and rolled back. `asks` and `last_answer` stay as they were, so a check with `asks = 0` or a
   `last_answer` of null that ends this way reads "never answered". The same step closes the open `source_failures`
   row (`fetch_show_business`, ref `<CNR>|<date>`) of each check it ends (`source_failures.resolve`, one statement),
   so Problems and Fixes no longer offers a Retry that cannot help. A queue row still pending for an ended check runs
   later as `skipped` `ended` with no call (the handler's existing rule). On the Hearings tab the check reads "Not
   Recorded by the Court", as the owner's direction said ("then recorded as not given"). The job's result and its
   `job_runs` counters gain `expired`, and `aslms daily-cycle hearing-business [--dry-run]` prints it.
   *Alternatives:* end the check from the queue's `failed` hook (rejected: a check of a dead case, or one held back by
   the cap, has no queue row and would still never end); end a dead case's check at once (rejected: one rule is
   simpler, and the check costs nothing while it waits, since `due_refs` already leaves it out).
   The 14-day bound matches row 221 decision 3's window and its last ladder step. An ask of day 14 that the queue has
   not run by the next evening's 21:30 is ended unasked. The daily lane drains overnight, so this is accepted.
3. **The handler checks the case again before it calls.** `ask` reads the case's court family. A case that no longer
   meets row 221 decision 4 (merged, or a court without a `hc` / `dc` family) ends the queue row `skipped` with
   reason `out_of_scope` and makes no call. The check is left for decision 2.
4. **Counts leave out dead cases and count every ended check.** `hearing_business.counts` joins `cases` and `courts`
   with `CASE_CONDITIONS`, so a check of a merged case or a case without a family counts nowhere (waiting, given, not
   given, asks per check). A `given` check is still counted by `given_at`. A `not_given` check is counted by
   `updated_at`, the time it ended, which replaces `last_asked_at` (row 221 deviation 5). Nothing writes an ended check
   again: the handler skips it, registration is `ON CONFLICT DO NOTHING`, and expiry touches only waiting checks. So
   `updated_at` is its end time, and an expired check that was never answered is still counted. `asks_per_check` is
   the average over checks that ended in the last 30 days by the same column. The facts on Automatic Collection and
   `aslms hearing-business status` keep their shape.
5. **Point 3: only the input-refusal codes end a check at once.** In `ask`, a `NapixInputError` is `input_refused`
   (check `not_given` at once) only when its `napix_status` is in `HTTP_ERROR_INPUT_CODES` (603 to 608, 619, 620,
   623). It is also `input_refused` when its `napix_status` is None, which is ASLMS's own refusal of a parameter
   before any call. Any other status (601, 602, 609, 616, 624, 632 to 634, an unknown code) counts as **one empty
   answer**: `last_answer = 'empty'`, `asks` + 1, and the next step of the ladder. A small pure helper
   `ends_at_once(exc) -> bool` in `services/hearing_business.py` holds this rule and imports the set from
   `integration/napix/client.py`. The status of each call stays in `napix_call_log` (`napix_status`), where
   Verification 4 reads it. *Alternatives:* a new `hearing_business_answer` value `other_status` (rejected: it needs
   migration 0053 and a deploy with downtime for a label no screen shows, while the call log already keeps the code);
   send these statuses to the queue's failure ladder (rejected: up to six calls a night for each check until decision 2
   ends it, for a status that may be the court's normal "not yet").
6. **Point 4, prevention: one case lock for the two writers of a case's hearings.**
   - `ask` takes the case row lock (`SELECT id FROM cases WHERE id = :id FOR UPDATE`, the statement of
     `workflow_common.lock_case`) only on a `given` answer, after the court call and before `apply_show_business`.
     It never holds the case lock across a court call, so an officer's action on the case never waits on the court.
   - `cases._sync_hearings` takes the same lock before it reads the case's hearing rows. `apply_dossier` already takes
     this lock later in the same transaction (`matching.score_cases`), so this only moves it earlier and adds no new
     lock.
   Whichever of the two commits second then reads the other's rows: the ask writes onto the dossier row, or the full
   record adopts the `show_business` row (row 221 decision 9). Lock order stays acyclic: `ask` holds the check lock,
   then takes the case lock; the full record never locks a check, and the 21:30 job never locks a case.
7. **Point 4, adoption beside a `manual` row.** In `_sync_hearings`, if the full record's (date, purpose) is held
   only by a `manual` row and a `show_business` row of that date exists, the full record adopts the `show_business`
   row: `source` becomes `dossier`, the dossier's fields (hearing date, bench, list type, judge) are written, the
   court's text is kept, and the row **keeps its own purpose**, because the unique key (case_id, business_date,
   purpose) leaves no other choice. The `manual` row is left exactly as the officer wrote it. A key held by a dossier
   row is matched as today. A `show_business` row beside a dossier row can no longer form under decision 6, and none
   exists on the live database, so no repair command is needed. Verification 5 checks for such rows.
8. **Point 5: court rows only for both texts.** `assistant_sources.case_details` gives `business` and `short_order`
   only for `dossier` and `show_business` rows (null for `manual`). The row stays in the hearings list with its date,
   purpose and next date, as today. `research_index.sheet_inputs` reads only `dossier` and `show_business` rows in
   its "Hearings:" subquery, so a `manual` row takes none of the sheet's five hearing places (`SHEET_HEARINGS`). The
   Hearings tab (`case_detail.hearings`) is unchanged and still shows the officer's own text on the officer's row,
   under the case page's visibility. No sheet held today changes (there are no `manual` rows live), so there is no
   chunker version change and no backfill.
9. **Point 6: the sheet pass is tested end to end** through `research_index.sync_sheets` (see Tests).
10. **Point 7: documents.** These are updated in this row:
    - Software Documentation 1.18 (`docs/software-documentation/build.js`, then the `.docx`): section 5 (the bullet
      that says Show Business is used only for the system health test now says it is asked at each new hearing),
      Annexure A (the 21:30 `hearing-business` job), Annexure C (the High Court and District Court Show Business
      rows: "What happened at each new hearing (21:30 IST), and the system health test"), section 4.5 or 4.9 (the
      Hearings tab's Business column and the timeline's "What happened at a hearing"), and the version table. Check
      `TOC_PAGES` against a rendered copy.
    - `docs/napix_integration_notes.md` §7: a subsection "Show Business in daily use (rows 221 and 345)" (the 21:30
      job, the ladder of days 1, 3, 7 and 14, about 600 to 1,500 calls on a working night, how each answer form is
      read: text given, empty `business`, 628, an input-refusal code, any other status; the 14-day end), with a
      placeholder for the first nights' forms that the integrator fills in at Verification 4. The Show Business row
      of §10.3 points to it.
    - `docs/operations.md` §36: the 14-day end, the status rule, the counts, and what to do if an input-refusal code
      shows on valid refs.
11. **No migration, no API change, no screen change.** `hearing_business_checks` keeps its columns and enum values.
    Only the meaning of two answers is sharper (schema note below). The deploy is a rebuild and recreate of the app
    services.

## Data
No migration, no new table or column, no reference code. One note is appended to `docs/schema/schema.md` after the
row 221 note (Group 3, `hearing_business_checks`):

> As built from show-business-new-hearings-advisories (row 345, no migration): a `waiting` check ends `not_given` at
> the 21:30 job once the run's IST date is later than `business_date` + 14, whatever its case's state (`asks` and
> `last_answer` kept; its open `fetch_show_business` failure resolved). `last_answer` `input_refused` only for the
> input-refusal statuses (603 to 608, 619, 620, 623) or a request ASLMS refused before the call; any other status
> other than 628 reads as `empty` and takes the next step. An ended check is never written again, so `updated_at` is
> its end time. Checks of merged cases or of courts without a NAPIX family are left out of every count. The case row
> lock is taken by the Show Business write and by the full record before they read a case's hearing rows.

## Services
- `services/hearing_business.py`:
  - `ends_at_once(exc: NapixInputError) -> bool` (pure, decision 5).
  - `expire_overdue(session, d) -> int` (decision 2): the update and the `source_failures` resolution in two
    statements. It returns the number of checks ended.
  - `run_daily`: calls `expire_overdue` first, before the off and cap tests (counted and rolled back in a dry run).
    `out["expired"]`.
  - `ask`: re-checks decision 4 (`out_of_scope`, no call, decision 3); maps `NapixInputError` through `ends_at_once`
    (decision 5); on `given`, takes the case lock before `apply_show_business` (decision 6).
  - `counts`: the join on `CASE_CONDITIONS`, `not_given` and `asks_per_check` by `updated_at` (decision 4).
- `services/cases.py::_sync_hearings`: the case row lock first (decision 6). The adoption beside a `manual` row
  (decision 7): build the lookup from all rows as today; when the matched row is `manual` and a `show_business` row
  of the date exists, use that row instead (purpose kept). `apply_show_business` is unchanged.
- `services/assistant_sources.py`: `short_order` only from `_COURT_HEARING_SOURCES` (decision 8).
- `services/research_index.py::sheet_inputs`: `WHERE h.source IN ('dossier', 'show_business')` in the ranked
  subquery; the `CASE` on `business_text` becomes unnecessary and is removed (decision 8).
- `services/schedules.py::run_hearing_business`: `expired` in the `job_runs` counters. `cli/pipeline.py`: the
  dry-run line prints `expired`.
- No audit row anywhere: system work, as in row 221 decision 6.
- Documents per decision 10; `docs/claude_ASLMS_design_decisions.md` entry; `docs/schema/schema.md` note.

## API
No endpoint, field or error code changes. `GET /cases/{ref}/hearings` (`cases.view_scope` or `cases.view_all`,
`require_visible`) keeps its shape. An ended check reads `business_state = "not_given"`, as before. `GET
/admin/data-load/schedule` (`admin.data_load`) keeps its facts' shape, now with dead cases left out. The published
API reference is not regenerated (no change).

## Jobs
- Beat `hearing-business` (21:30 IST, `aslms.hearing_business`): first `expire_overdue`, then register and queue as
  before. `job_runs` counters gain `expired`.
- Queue kind `show_business`: unchanged kind, ref, lane (daily) and priority (52). New skip reason `out_of_scope`.

## Tests
Unit:
- `test_hearing_business_ends_at_once`: True for `napix_status` None and for each code of `HTTP_ERROR_INPUT_CODES`;
  False for 601, 602, 609, 616, 624, 632, 633, 634 and 699.

Database (`tests/db`, scripted gateway):
- `test_ask_other_status_counts_as_empty`: `NapixInputError` with status 601 counts one ask, `last_answer = empty`,
  next step of the ladder, nothing written to `case_hearings`; status 605 and a None status end the check
  `input_refused` / `not_given` at once; the queue row ends `done` (not `skipped`) for 601.
- `test_overdue_checks_end_not_given`: with D = H + 15, a waiting check that only ever met gateway faults (`asks` 0)
  ends `not_given` at the job's run (`expired` 1, `asks` and `last_answer` unchanged, its open `fetch_show_business`
  failure resolved), while a check with D = H + 14 stays waiting and is queued; a check of a merged case and one whose
  court lost its family end the same way and are never queued; with `HEARING_BUSINESS_FROM` empty and with
  `HEARING_BUSINESS_DAILY_MAX = 0` the expiry still runs; `--dry-run` reports `expired` and writes nothing; a pending
  `show_business` row of an ended check then runs `skipped` `ended` with no call.
- `test_ask_out_of_scope_case_makes_no_call`: a merged case's and a family-less court's due check: no call, `skipped`
  `out_of_scope`, the check unchanged.
- `test_counts_leave_out_dead_cases`: counts with checks of live, merged and family-less cases; only the live ones
  are counted; an expired check that was never answered is in `not_given_7d`; `asks_per_check` over ended checks by
  `updated_at`.
- `test_show_business_write_waits_for_full_record`: two sessions. A full-record apply of case X, not yet committed,
  holds the case lock, and `ask`'s `given` write in the other session waits (proved with `SET lock_timeout`). After
  the commit the ask writes the text onto the new dossier row and adds no `show_business` row. The other way round:
  an ask's uncommitted `show_business` row holds the lock, the full record waits, then adopts the row (one row for
  the date, `source = dossier`, text kept).
- `test_full_record_adopts_show_business_beside_manual_row`: a `manual` row (H, P) and a `show_business` row (H,
  "Show Business") exist; a full record bringing (H, P) adopts the `show_business` row (`source = dossier`, bench and
  hearing date written, business text kept, purpose kept); the `manual` row's purpose, business text, short order,
  hearing date and bench are unchanged.
- `test_manual_hearing_text_never_in_sheet_or_case_details` (extended): a `manual` row's `short_order_text`
  ("Disposed: withdrawn") is absent from the sheet and Case Details' `short_order` is None for it; with six court
  rows and one newer `manual` row, the sheet's "Hearings:" line holds the five newest court rows.
- `test_sheet_rewritten_only_for_changed_case` (point 6): cases A, B and C each with a current `case_sheet`. A Show
  Business `given` answer on A, and an Update After Hearing `manual` row on C with text and short order. Then
  `research_index.sync_sheets(since)` writes exactly one new sheet (A's, the old one retired `sheet_changed`). B's
  sheet keeps its id and is not retired. C is read (its hearing changed) but gets no new sheet, because the text hash
  is the same.
- `test_migration_0051` asserts the `hearing_business_recorded` sort order is 490. New
  `test_reference_rows_match_seed`: on a database upgraded to head with no seed, every `ref_event_type` row inserted by
  a migration has the sort order, label and timeline label the seed would write.
- Unchanged and green: the existing `test_hearing_business.py` tests (the `NapixInputError("bad cino")` case now
  carries a None status and still ends `input_refused`), the API reference test, the call-graph court-call test.

## Verification
1. Deploy (no migration, no `init`): `docker compose build` from a clean worktree of `main`, then `up` with the
   court-data switch and `api worker worker2 scheduler web` recreated with `--no-deps --force-recreate`; web build ID
   checked; `aslms-backup-1` up.
2. `docker compose exec api aslms daily-cycle hearing-business --dry-run` prints `expired` (0 while no check is past
   its 14 days) with the other counts as before.
3. The first evening after the court's first sitting after the vacation: `job_runs` `hearing-business` `success`
   with `expired` in its counters; `show_business` rows queued at 52 in the daily lane.
4. Row 221's Verification 4, which also confirms point 3. Read the first night's Show Business calls:
   `SELECT napix_status, ok, count(*) FROM napix_call_log WHERE api LIKE '%show-business-api/showBusiness' AND
   created_at > <21:30> GROUP BY 1, 2` and 20 stored answers in `napix_responses`. Record in notes §7 the share
   `given` on day 1 and the real form of "not yet recorded" (empty `business`, 628, 601 or another code). If an
   input-refusal code (603 to 608, 619, 620, 623) shows on valid refs, set `HEARING_BUSINESS_DAILY_MAX=0`, recreate
   the app services and report: that code would end good checks.
5. SQL after 15 days: `SELECT count(*) FROM hearing_business_checks WHERE state = 'waiting' AND business_date <
   (now() AT TIME ZONE 'Asia/Kolkata')::date - 15` is 0. No date has both a `dossier` and a `show_business` row:
   `SELECT count(*) FROM (SELECT case_id, business_date FROM case_hearings GROUP BY 1, 2 HAVING bool_or(source =
   'dossier') AND bool_or(source = 'show_business')) x` is 0. No `manual` row changed by the job (`updated_at` of
   `manual` rows unchanged since their entry).
6. The owner reads the Software Documentation 1.18 sections named in decision 10 and notes §7.

## Open questions
None.

## Deviations
Recorded by the developer (27 Dec 2026); none changes a rule, field or screen.
1. **The guard's reach (decision 1).** `test_reference_rows_match_seed` empties the database, downgrades to 0045 and
   upgrades to head, so it re-runs the `ref_event_type` inserts of 0046, 0051 and 0052 (ten rows) and compares each
   with what `seed_ref_tables` would write (sort order, label, timeline label, tracking-card flag). Going further back
   would run some forty downgrades on every suite run; the codes, labels and sort orders in the older migrations'
   constants (0018, 0021, 0023, 0034, 0035) were compared once with the seed's values and agree.
2. **A repeated history entry after an adoption (decision 7).** When a full record names the same (date, purpose)
   twice and the first one adopted a `show_business` row beside an officer's row, the second matches the adopted row,
   not the officer's, so the officer's row is never written in that run.
3. **`asks_per_check` (decision 4)** averages the checks that ended in the last 30 days by `updated_at` for `given`
   and `not_given` alike: an ended check is never written again, so `updated_at` is its end time either way.
4. **The case lock in `_sync_hearings` (decision 6)** is the `SELECT … FOR UPDATE` statement written in place, not a
   call to `workflow_common.lock_case`, to keep `services/cases.py` free of an import of the workflow module; `ask`
   calls `lock_case` itself.
5. **Documents.** `docs/ASLMS_Process_Workflows.md` (sections 2.4 and 2.7) is brought into step as well, since it
   also said Show Business was used only by the System Health test. `TOC_PAGES` was checked against a Word rendering
   of the old and the new Software Documentation (no LibreOffice on this host): every heading stays on the same page,
   so it is unchanged. The Hosting Guide does not describe row 221 and is not changed.
