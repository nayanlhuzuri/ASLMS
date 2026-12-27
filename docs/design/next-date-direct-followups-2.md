# Design: Next hearing follow-ups 2 (row 203 review advisories)

```
slug: next-date-direct-followups-2
status: approved
author: architect
date: 2026-12-27
approved_by: owner on 2026-12-27, as written, with the flagged decisions 1 (cases entered by hand not refused), 3 (a correction can be corrected again) and 6 (the reason in the history event)
```

## Context
Backlog row 218. The row 203 review (`docs/reports/2026-11-02-next-date-direct-followups.md`) left two advisories on
`docs/design/next-date-direct-followups.md`. Point 1 needed the owner; the owner decided it on 3 Nov 2026 (decisions log,
"Owner decision: an entered date while a correction stands, and next-date changes in the case history"). Both points
were checked against `main` (7d8d665) on 27 Dec 2026; neither is fixed.

1. **An entered date that does nothing.** While a correction of the latest order's reading is the case's next hearing
   (row 203 decision 2: step 2, basis `manual`, `corrected` true), `next_hearing.court_given` is false, so
   `next_dates.check_no_court_date` (`services/next_dates.py` 1061-1066) lets `enter` (1236-1268) through. The new
   plain `manual` row ranks at step 4, which `_merge` (`services/next_hearing.py` 238-286) reaches only when step 2 is
   empty, so the API answers 201 and audits `next_date.enter` while the header, the alerts and the Case Assistant keep
   the corrected date. `workflow_actions.available` (36-70) also offers Enter Next Date in that state.
   **Owner (3 Nov 2026), option A:** while a correction stands for the latest order, Enter Next Date is refused (409)
   with a plain message that a correction of that date stands and that a different date in the order is made by
   correcting the reading again; the newest entry never replaces the correction. **And** every change of a case's next
   hearing date is shown in the case history: the old and new date, where the change came from (the court's record,
   the reading of an order, a confirmation, a correction, an entered date), who made it and when, and the reason where
   one was given.
   Today: the Timeline (`case_detail.timeline`, 939-978; `frontend/src/lib/timeline.ts` 123-127) shows
   `next_date_entered` as date · office · number only, so a correction (`_insert_corrected`, which emits
   `next_date_entered` with `corrects`) reads as a plain entered date; `next_date_reviewed` with action `corrected`
   shows no action word; and a change of the shown date by the court's record, a new order's reading, a rollover or a
   repair command writes no history entry with the old and new date (only `next_date_changed`, the court's verbatim
   NAPIX date, which is not the date ASLMS shows).
   Also found while checking: once a correction stands, **nothing can correct it again**. `reportable_row`
   (1709-1718) returns None for a correction, so Report Wrong Next Date and Correct It disappear and `POST
   /next-dates/{id}/correct` answers 409 `not_order_reading` for the correction's row; the owner's message ("correct the
   reading again") would point at a path that does not exist. And `_insert_corrected` writes a new row without looking
   for an existing `manual` row of the same date and order, so correcting to a date that order already had a manual row
   for breaks the unique key `(case_id, next_date, source, order_id)` (an unhandled 500).
2. **A test that touches every case.** `tests/db/test_next_hearing.py::test_refresh_all_commits_each_page` sets
   `next_hearing_set_at` NULL on every case of the world, walks all of them with `refresh_all` and asserts over the
   sorted ids of all live cases, so its result depends on whatever else the world holds and it rewrites the stored next
   hearing of cases that are not its own.

Not covered: the Overview card's "Next Date From Orders" (`effective_for_case`, unchanged, as row 203 left it); no
backfill of history for changes before this row is deployed (decision 9); the guides (decision 12).

## Decisions
1. **One check decides whether a date may be entered: `next_hearing.entry_block`.**
   - `entry_block(session, case, *, today=None) -> Literal["court_date_fixed", "correction_stands"] | None`, recomputed
     for the one case (never the stored columns), under the caller's case lock:
     `court_date_fixed` when the value is court-given (today's rule, decision 6 of next-date-direct);
     `correction_stands` when the value is a step-2 correction (basis `manual`, `corrected` true) and the case is
     linked to the court record (it has no `case_entries` row in state `manual`); else None.
   - `NextHearing` gains `corrected: bool = False`, set by `_merge` when step 2 returns a correction. It is not stored
     (`_as_tuple` and the six columns are unchanged); it only lets `entry_block` and decision 5 read it from `compute`.
   - A passed correction does not stand (it is never step 2 or 3, row 203 decision 3), so entering is allowed again
     once its date has passed, as for any passed manual date. A court date ahead after the order outranks the
     correction (step 1), and the answer is then `court_date_fixed`, as today.
   - **Cases entered by hand are left out of the refusal** (design manual-case-entry, decision 42): there the holder's
     newer date already wins over a reading or correction made before it (`_merge`, `entered`), so an entry is never
     silently unused and the owner's reason (an entry that has no effect) does not arise. Alternative: refuse there too
     (refused: it would block Update After Hearing's own rule and the entry's next hearing).
2. **Enter Next Date is refused while a correction stands (owner, option A).**
   - `check_no_court_date` becomes `check_date_open(session, case)`, raising 409 `court_date_fixed` or 409
     `correction_stands` from `entry_block`. It is called where `check_no_court_date` is called today: `enter`,
     `confirm` and `reject` (a confirmation or a replacement date would be just as unused behind a standing correction).
     A refused attempt writes no row, no event and no audit row (as `court_date_fixed`).
   - The message (`CORRECTION_STANDS`): "A correction of the next date stands for the latest order of this case, so a
     date entered here would not be used. If the order gives a different date, the reading is corrected again: use
     Correct It, or Report Wrong Next Date to ask for it."
   - `workflow_actions.available`: `next_dates` is `may_enter and block is None`; `next_dates_blocked` is the block
     (`Literal["court_date_fixed", "correction_stands"] | None`). The case page shows the plain line for either
     reason in place of the button (decision 10).
3. **A standing correction can be reported and corrected again** (needed by the owner's message; changes
   next-date-direct decision 17's row and row 203's "a reading (not a correction)", flagged for the owner).
   - `reportable_row` returns the latest order's step-2 candidate when it is dated today or later, **a reading or a
     correction**. `report_wrong`, `correct`, `keep` and the hourly `report_still_current` sweep follow it unchanged:
     a report raises the `next_date_reported` alert on the correction's row (key `next_date_reported:<row id>`, numbered
     as Deviation 16); Reading Is Right closes it and keeps the correction.
   - `correct` on a correction: the correction row becomes `rejected` (reviewer, time, `note` = the reason), exactly
     as a reading does; with a date, a new correction is written linked to the same order (it is a correction because
     the order's original reading stays `rejected`); without a date the case has no date from that order, falls to
     step 3, 4 or none, and entering is allowed again. Event `next_date_reviewed` (action `corrected`, `next_date` the
     old corrected date, `corrected_to` the new date or null, plus `was_correction: true`), audit `next_date.correct`,
     as today.
   - A rejected `manual` row no longer answers an order: `answered_condition` (207-214) counts only manual rows whose
     `review_status` is not `rejected`. So a correction withdrawn without a date gives the order its *enter* item back
     (marked wrong), as a first correction without a date does today. No other code path writes a rejected manual row.
   - Correcting to the date already in use is refused: 409 `already_entered` ("This is already the corrected date in
     use."). Correcting to a date the order already had a closed `manual` row for (for example 20 Nov → 25 Nov → 20 Nov)
     reopens that row instead of inserting (status `not_needed`, reviewer, time and `note` cleared, `updated_by` the
     corrector), audited `next_date.reopened` with `reason {basis: "correction", corrects: <row id>}`. This also closes
     the latent 500 of a first correction to such a date. Alternative: refuse the earlier date (refused: it blocks
     undoing a mistaken correction).
   - The portal is told which row the buttons act on (decision 10): `workflow.next_date_target`.
4. **History: one event for every change of the shown date, `next_hearing_changed`.**
   - Written by `next_hearing._refresh_chunk`, in the same transaction as the six columns, for each locked case whose
     stored date changes: `old.date != new.date`, a date appearing or a date going. A change of basis only (the same
     date now from the court's record, say) is not a change of the date and writes none; the differs flag writes none.
   - Not written for a case's first value (its `next_hearing_set_at` was NULL: never computed). That is not a change;
     the case's creation and court events already carry it.
   - Payload (no other free text than `reason`):
     `{from_date, to_date, from_basis, to_basis, from_corrected, to_corrected, source, next_date_id, ref_no, order_id,
     order_no, order_date, office_code, reason}` where `next_date_id`, `ref_no` and the order are those of the new
     value (null for a court date or none), `office_code` is the acting office of a person's action (null for system
     work), and `reason` is the text given with the action (decision 6). `actor_user_id` on the event is the person
     (null for system work), so the Timeline shows who; `occurred_at` is when.
   - Dedupe key `next_hearing_changed:<case id>:<next_hearing_set_at ISO>` (one per case per refresh; two real changes
     of the same dates are both kept, which a payload hash would not do).
   - Shown to every reader of the case's timeline (added to `OWNERSHIP_EVENTS`, like `next_date_entered`): the same
     readers who already see the case's next dates and their notes through `GET /cases/{ref}/next-dates`. Not an alert
     source (not in `alerts.HANDLED_EVENTS`): the alerts keep reading the stored value as today.
   - Volume: one event per case per date change; the integrator records a day's count (Verification 5).
5. **Where the change came from: the caller names it.** `refresh(..., change: HearingChange | None = None)` with
   `@dataclass(frozen=True) HearingChange(source: str, actor_user_id: UUID | None = None, office_code: str | None =
   None, reason: str | None = None)`. Sources (a fixed list, `next_hearing.CHANGE_SOURCES`):

   | source | caller |
   |---|---|
   | `court_record` | `refresh_after_court_change` (dossier, Current Status, cause lists, merges); `refresh_due`'s retried failures |
   | `order_reading` | `next_dates.read_order` (a new order read, `supersede_older`) |
   | `confirmation` | `confirm` |
   | `correction` | `correct`; `reject` (the "Not accepted" of an old pending reading, with or without a replacement: row 203 decision 1 already calls that a correction) |
   | `entered_date` | `enter`; `case_entry.project` (Update After Hearing, Edit Entry) |
   | `order_archived` | `end_archived_order` |
   | `date_passed` | `refresh_due`'s rollovers (time alone: a manual date or a correction that passed) |
   | `repair` | `refresh_all` (`hearing-refresh --all`, `--case`) and `direct_apply` |

   With no `change` given (any other caller), the source is read from the new value: `court` → `court_record`,
   `order` / `around` → `order_reading`, `confirmed` → `confirmation`, `manual` → `correction` when corrected else
   `entered_date`, none → `date_passed`. The six owner words map onto these sources; `order_archived`, `date_passed`
   and `repair` are system changes the owner's "every change" also covers.
6. **The reason travels in the event.** For a person's action the payload's `reason` is the text given with it: the
   correction's reason (required, 10 to 300), the entered date's note, a rejection's note (optional, ≤ 300); null
   otherwise. **Change to next-date-extraction decision 14 / portal-next-dates decision 15 ("no payload carries the
   note text"), flagged:** the owner asked for the reason in the history, and the same text is already shown to every
   reader of the case's next dates (the form says so: no internal remarks). Storing it in the event keeps it after a
   row's note changes (decision 3's reopen clears one). Audit rows keep the length and hash only, as today.
7. **The two existing next-date events read plainly.** No payload change except `was_correction` (decision 3):
   - `next_date_reviewed` with action `corrected` → "Corrected · 15 Nov 2026 → 20 Nov 2026 · <office>", or "Corrected ·
     15 Nov 2026 marked wrong, no date given · <office>"; with `was_correction` "Correction corrected again · …".
     Old events carry `action: corrected` and `corrected_to`, so the words apply to them too.
   - `next_date_entered` with `corrects` → "Corrected date · 20 Nov 2026 · <office> · <ref>"; without it as today.
   - `next_hearing_changed` → "15 Nov 2026 → 20 Nov 2026 · Corrected by hand · <office> · Reason: <reason>"; "No date"
     for a null side; source words: From the Court's Record, Read From the Order of <date>, Confirmed, Corrected by
     Hand, Entered by Hand, Order Archived, Date Passed, Recalculated. The actor's name is the Timeline's own column.
8. **The repair commands' dry run counts the history they would write.** `preview_all` adds `would_record` (cases
   whose date would change and that were computed before). `RefreshResult` gains `changes_recorded`;
   `refresh_due`'s counters gain `hearing_changes_recorded`; the CLI prints both.
9. **No backfill.** The history of the shown date starts when this row is deployed; earlier changes cannot be told
   apart reliably from the audit rows (system refreshes wrote none). The better words of decision 7 apply to the old
   events at once.
10. **Portal.**
    - `CaseNextDate.tsx`: the line `T.hearing.correctionStands` when `next_dates_blocked === "correction_stands"`
      (next to the existing `court_date_fixed` line); Report Wrong Next Date and Correct It act on
      `workflow.next_date_target` (not on `next_date_from_orders`, which can be an older order's reading), shown when
      the target exists and the flag allows.
    - `Dialogs.tsx`: `ReportWrongNextDate` and `CorrectNextDate` take `corrected` from the target and say "The date in
      use, 20 Nov 2026, was corrected by hand from the order of 12 Oct 2026" in place of "the date read".
    - `messages.ts`: `correction_stands` in `NEXT_DATE_ERRORS` (the server's sentence), `already_entered` for Correct
      It; `timeline.ts`: the three `DETAIL` lines of decision 7. Title Case labels and the wording guards as usual.
11. **The brittle test is scoped to its own cases** (point 2). `refresh_all` (and `preview_all`) take
    `among: Collection[uuid.UUID] | None = None`: when given, the keyset walk reads only those live ids (pages and
    commits unchanged). The CLI does not pass it. The test resets and asserts only its five cases, and checks that the
    world's other cases keep their six columns and `next_hearing_set_at` (snapshot before, equal after). Alternative:
    restore the other cases afterwards (refused: the walk would still refresh, supersede and audit rows of cases that
    are not the test's).
12. **Guides.** The Software Documentation (case page, Timeline, next dates) and `docs/ASLMS_Process_Workflows.md`
    gain the refusal, Correct It on a correction and the history lines in the next guides catch-up row (the scribe
    adds it to the backlog when this row is built).

## Data
No table, no column, no index. One reference-data row, written for `docs/schema/schema.md` (Group 0 notes):

> **`ref_event_type`** gains `next_hearing_changed` (label "Next hearing changed", timeline label "Next hearing date
> changed", `is_tracking_card` true, `sort_order` its position in `EventType`, appended last, active), inserted by
> migration 0052 with `ON CONFLICT (code) DO NOTHING` and by `aslms seed`; design next-date-direct-followups-2. Payload
> `{from_date, to_date, from_basis, to_basis, from_corrected, to_corrected, source, next_date_id, ref_no, order_id,
> order_no, order_date, office_code, reason}`; `source` one of `court_record`, `order_reading`, `confirmation`,
> `correction`, `entered_date`, `order_archived`, `date_passed`, `repair`; `reason` is the text given with a person's
> action (the one next-date event whose payload carries it). Shown on the case Timeline to every reader of the case;
> not an alert source.

`next_dates` keeps its columns and keys; the code now writes `rejected` on a `manual` row (a correction corrected
again) and reopens a closed `manual` row for a correction to its date; schema.md's `next_dates` note gains that
sentence. Migration **0052** `next_hearing_changed` (reference data only; or the next free number at build time):
the row above; downgrade refuses while any `next_hearing_changed` event exists (restore a backup instead, runbook
section 6), else deletes the row (the 0051 pattern). Seed: `EventType.NEXT_HEARING_CHANGED`,
`EVENT_TIMELINE_LABELS`, `EVENT_TYPE_LABELS`, `TRACKING_CARD_EVENTS`.

## Services
- `services/next_hearing.py`: `NextHearing.corrected`; `_merge` sets it; `entry_block` (decision 1); `HearingChange`,
  `CHANGE_SOURCES`, `refresh(..., change=None)` passed to `_refresh_chunk`, which reads `next_hearing_set_at` with the
  stored columns (`_stored`), and for each changed case writes `next_hearing_changed` through `cases.emit_event` (one
  query per chunk for the old and new rows, their orders and `_corrected_orders`); `refresh_after_court_change`
  passes `court_record`; `refresh_due` splits rollovers (`date_passed`) and failures (`court_record`) into two calls;
  `refresh_all(..., among=None)` and `preview_all(..., among=None)` (decision 11) with `repair` and `would_record`;
  `RefreshResult.changes_recorded`.
- `services/next_dates.py`: `check_date_open` in place of `check_no_court_date` (enter, confirm, reject);
  `CORRECTION_STANDS`; `reportable_row` takes a correction (decision 3); `correct` on a correction (`was_correction`,
  the same-date refusal); `_insert_corrected` reopens an existing closed row of the same date and order through
  `_reopen` with the cleared fields; `answered_condition` excludes `rejected` manual rows; every `next_hearing.refresh`
  call passes its `HearingChange` (the acting office's code, the actor, the reason or note); `direct_apply` and
  `hearing_refresh` pass `repair`.
- `services/case_entry.py`: `project`'s refresh passes `HearingChange("entered_date", actor, member office, note)`.
- `services/workflow_actions.py`: `entry_block` once; `next_dates_blocked`; `next_date_target`
  `{id, next_date, corrected, order: {id, order_no, order_date} | null}` when report or correct is allowed, else null.
- `services/case_detail.py`: `NEXT_HEARING_CHANGED` in `OWNERSHIP_EVENTS`.
- Audit: no new action. `next_date.correct` (now also for a correction), `next_date.reopened` (decision 3) and the
  existing actions; `AUDIT_ACTIONS` unchanged. Refusals write none.
- Court information only: nothing here calls NAPIX, SourceTrace or any model.

## API
| Method and path | Function (`Permission`) | Change |
|---|---|---|
| `POST /cases/{ref}/next-dates` | `next_dates.review` | 409 `correction_stands` (decision 2), besides `court_date_fixed`, `already_entered`, `not_owned` |
| `POST /next-dates/{id}/confirm`, `POST /next-dates/{id}/reject` | `next_dates.review` | 409 `correction_stands` |
| `POST /next-dates/{id}/report` | `next_dates.report_wrong` | the row may be a standing correction (decision 3); errors unchanged |
| `POST /next-dates/{id}/correct` | `next_dates.correct` | the row may be a standing correction; 409 `already_entered` for the date already in use; response unchanged (`rejected` is the corrected row, `entered` the new correction or null) |
| `POST /next-dates/{id}/keep` | `next_dates.correct` | unchanged (works for a report on a correction) |
| `GET /cases/{ref}` (`workflow`) | `cases.view_scope` or `cases.view_all` | `next_dates_blocked` adds `correction_stands`; new `next_date_target` (nullable, above); additive |
| `GET /cases/{ref}/timeline` | `cases.view_scope` or `cases.view_all` | items of type `next_hearing_changed` (payload above); visibility as `next_date_entered` |

The entries in `backend/aslms/api/apidocs/` (descriptions, error codes, an example of the new timeline item) are
updated, `docs/api/openapi.json`, the HTML and Word copies regenerated (`backend/tools/export_openapi.py`), and
`frontend` `gen:api` run (`schema.d.ts`).

## Jobs
No new job. The 5-minute `aslms.next_dates_read` job's `refresh_due` writes `date_passed` and `court_record` changes
and reports `hearing_changes_recorded`. The repair commands write `repair` changes, page by page as today.

## Tests
pytest, `tests/db/test_next_date_correction.py`:
- `test_enter_refused_while_a_correction_stands`: order O read 15 days ahead, corrected to 20 days ahead; `enter` 25
  days ahead → 409 `correction_stands`; no `next_dates` row, event or audit row added; the value still the correction;
  `workflow`: `next_dates` false, `next_dates_blocked` `correction_stands`, `next_date_target` the correction.
- `test_confirm_and_reject_refused_while_a_correction_stands` (an old pending reading as fixture).
- `test_entry_allowed_once_the_correction_has_passed` and `test_court_date_ahead_answers_court_date_fixed`.
- `test_case_entered_by_hand_is_not_refused`: an entered case with a correction of an uploaded order's reading; a
  newer entered date is accepted and becomes the value.
- `test_correct_a_correction_with_a_new_date`: the correction `rejected` with the reason, the new correction the value
  (`corrected` true), `next_date_reviewed` with `was_correction`, audit `next_date.correct`.
- `test_correct_a_correction_without_a_date`: the value falls to the court's passed date (or none); `enter` allowed;
  the order is an *enter* item again (marked wrong).
- `test_correct_back_to_an_earlier_corrected_date_reopens_it`: 20 → 25 → 20 days ahead: no integrity error, one row per
  date, `next_date.reopened` audited, the reopened row the value.
- `test_first_correction_to_a_date_with_a_closed_manual_row_reopens_it` (the latent 500).
- `test_correct_to_the_date_in_use_is_refused`: 409 `already_entered`.
- `test_report_and_keep_on_a_correction`: report raises the alert on the correction's row; Reading Is Right closes it;
  the hourly sweep keeps it open while the correction stands and closes it when a court date ahead supersedes it.

pytest, `tests/db/test_next_hearing.py`:
- `test_every_change_of_the_date_is_recorded`: a case computed once; a cause list ahead (`court_record`), the date
  passes and a new order is read (`order_reading`), corrected (`correction`, actor, office, reason), a court date
  ahead (`court_record`): one `next_hearing_changed` each with from and to dates and bases, `to_corrected` on the
  correction, the order of the new value.
- `test_no_change_event_when_only_the_basis_changes` (a reading of 20 Nov, then the court lists 20 Nov) and
  `test_no_change_event_for_the_first_value` (`next_hearing_set_at` NULL before).
- `test_rollover_records_date_passed`: a manual date passes; `refresh_due` writes `date_passed` with `to_date` null and
  `hearing_changes_recorded` 1.
- `test_repair_commands_record_repair` and `test_preview_counts_would_record`.
- `test_change_without_a_named_source_reads_it_from_the_value` (each basis to its source).
- `test_two_changes_of_the_same_dates_are_both_kept` (the dedupe key).
- `test_refresh_all_commits_each_page` rewritten (decision 11): five own cases, `among` = them, `page=2` → three
  commits; a failure on the third page leaves the first four (sorted) written and the fifth not; the world's other
  cases' six columns and `next_hearing_set_at` equal their snapshot.

pytest, other files:
- `tests/db/test_case_detail.py::test_timeline_shows_next_hearing_changes`: a case reader sees the event with its
  reason and actor name; `q` finds it by its label.
- `tests/db/test_alerts_generate.py::test_next_hearing_changed_raises_no_alert`.
- `tests/db/test_case_entry.py::test_update_after_hearing_records_entered_date` (source, actor, office).
- `tests/db/test_migration_0052.py`: 0052 inserts the row; its downgrade refuses while an event exists; `tests/db/test_seed_and_refno.py`
  the row and labels.
- The existing suites pass, including the row 203 tests and the API reference gap tests.

vitest:
- `src/lib/timeline.test.ts`: the `next_hearing_changed` line for each source, "No date" for a null side, the reason;
  `next_date_reviewed` corrected with and without a date and with `was_correction`; `next_date_entered` with `corrects`.
- `src/components/nextdates/nextdates.test.tsx`: the `correction_stands` line and no Enter Next Date button;
  Correct It and Report Wrong Next Date open on `next_date_target` with the corrected wording; 409 `correction_stands`
  shown from the server's sentence.

## Verification
1. `ruff check` clean; `pytest -q` green; frontend `tsc`, `eslint`, vitest green; `gen:api` shows only
   `next_dates_blocked`'s new value and `next_date_target`; the API reference regenerated with no gap.
2. `alembic heads` shows 0052. Deploy: the `pre-migrate` backup, the `migrate` step (0052), `init` (seed), `docker
   compose build`, then `api worker worker2 scheduler web` recreated with `--no-deps --force-recreate` and the
   court-data switch on; web build ID checked; `aslms-backup-1` up.
3. Before deploy, on the dev database (read-only): the number of cases whose stored value is a standing correction
   (`next_hearing_basis = 'manual'` and the row's order has a `rejected` order reading, dated today or later), recorded
   in the report.
4. After deploy, on one such case (or one corrected for the check by the Super Administrator): Enter Next Date is not
   offered and the line explains why; `POST /cases/{ref}/next-dates` answers 409 `correction_stands` with no audit row;
   Correct It on the correction to another date changes the header, and the Timeline shows "Corrected · …" and the
   `next_hearing_changed` line with the old and new date, Corrected by Hand, the office and the reason.
5. After the first full day: `select payload->>'source', count(*) from events where type = 'next_hearing_changed'
   group by 1`, recorded in the report with the day's `refresh_due` counters, to confirm the volume is in line with
   the cases whose date changed.
6. `aslms next-dates hearing-refresh --all --dry-run` prints `would_record`.
7. Owner's browser check at http://localhost:3000: a case with a correction shows the refusal line in place of Enter
   Next Date; its Timeline shows each change of the next hearing date with where it came from, who and when.

## Open questions
None. The owner decided point 1 on 3 Nov 2026. Three decisions follow from it and are flagged for the owner's approval
of this note: decision 3 (a standing correction can be reported and corrected again, so "correct the reading again"
exists; changes next-date-direct decision 17's row), decision 1's last bullet (cases entered by hand are not refused,
since their entered date already takes effect) and decision 6 (the history entry carries the reason text; changes
"no payload carries the note text" for this one event).

## Deviations
Recorded by the developer while building (27 Dec 2026); none changes a business rule or an API field.
1. **The reader's own "answered" check follows decision 3 too.** Besides `answered_condition`, `next_dates._answered`
   (used by `is_enter_item` when an order is read) also leaves out `rejected` manual rows, so the reader and the queue
   agree on whether a withdrawn correction answers its order.
2. **A correction corrected again keeps one review event per review.** The `next_date_reviewed` event of a correction
   takes the key `next_date_reviewed:<row id>:<reviewed_at>` (a reading keeps `next_date_reviewed:<row id>`), because
   a reopened correction (decision 3, 20 → 25 → 20) can be corrected a second time and the first key would drop that
   event. A reopened row writes no new `next_date_entered` event (its key exists); the `next_date_reviewed` and
   `next_hearing_changed` events carry the change.
3. **`was_correction` is on every `corrected` event**, `false` for a reading, `true` for a correction (decision 7 reads
   only `true`).
4. **An open manual row of the same date and order is used as it is.** `_insert_corrected` reopens a closed row of the
   same date and order (decision 3) and, when such a row is already open (only after an earlier entry linked to the
   order), returns it without inserting, so the unique key never answers 500.
5. **A case both rolled over and with an unresolved refresh failure** is refreshed once, in `refresh_due`'s failure
   call (source `court_record`), not twice.
6. **The entered date's note on a case entered by hand** (decision 5's `case_entry.project`) is the entry's next
   purpose, the same text `project_entry_date` stores as the manual row's note; null when the case is disposed.
7. **`direct_apply --apply`** reports `changes_recorded` like `hearing-refresh` (decision 8); the dry run of `direct`
   is unchanged.
8. **Portal texts.** `correction_stands` in `NEXT_DATE_ERRORS` is a fixed copy of the server's `CORRECTION_STANDS`
   sentence (the portal's `errorText` hands a contextual text the error's extra fields, not its message); Correct It
   uses `CORRECT_NEXT_DATE_ERRORS`, `NEXT_DATE_ERRORS` with `already_entered` worded "This is already the corrected
   date in use.", so Enter Next Date keeps its own wording. `CaseWorkflowActionsOut.next_dates_blocked` (now two
   values, so an enum to the label guard) is placed in `NOT_SHOWN`.
9. **Where the vitest cases are.** The card's cases (the refusal line, Report and Correct on `next_date_target` with
   the corrected wording, `already_entered`) are in `src/components/case/case.test.tsx`, beside the card's existing
   fixtures; the 409 `correction_stands` in the server's sentence is in `src/components/nextdates/nextdates.test.tsx`.
   Three existing case-page cases gained `next_date_target`, which now drives the two buttons.
10. **Existing tests changed by the owner's decisions.** `test_correct_with_a_date` now expects 409 `correction_stands`
    for a date entered while the correction stands (owner check J reversed by option A);
    `test_a_correction_beats_a_second_open_reading` expects the correction to be reportable (decision 3);
    `test_no_outside_call` corrects the correction again instead of entering a date.
11. **Migration test.** `tests/db/test_migration_0052.py` also checks that a row the seed wrote first is kept by the
    upgrade (`ON CONFLICT DO NOTHING`); `events` is append-only, so the refusal fixture is emptied by the suite's wipe.
