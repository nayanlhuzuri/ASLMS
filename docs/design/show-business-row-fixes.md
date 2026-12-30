# Design: Hearing rows beside an officer's record, and non-200 Show Business answers (rows 347, 349 and 350)

```
slug: show-business-row-fixes
status: approved
author: architect
date: 2026-12-28
approved_by: owner on 2026-12-28, as written, with proposal A for decision 1 (the officer's manual row is never written by a full record; the court's hearing kept on its own row beside it; migration 0054)
```

## Context
Backlog row 356 (owner, 28 Dec 2026): rows 347, 349 and 350 folded into one cycle, built right after row 209 and
before row 210, and deployed before the court's first sitting after the winter vacation. All three are edges of the
hearing-business work: row 221 `show-business-new-hearings` (design approved 26 Dec 2026) and row 345
`show-business-new-hearings-advisories` (approved 27 Dec 2026, done). The plan names Show Business "with each new
hearing" for the proceedings timeline, and manual case entry (design `manual-case-entry`, decision 42) adds the
officer's own hearing record. This row makes the court's record and the officer's record live side by side without
either writing over the other. It adds no feature.

**What the code does today** (`backend/aslms/services/cases.py`, `backend/aslms/services/hearing_business.py`,
`backend/aslms/integration/napix/client.py` on `main` at a3986db):
- `case_hearings` has one unique key, (case_id, business_date, purpose), shared by every source (`dossier`,
  `show_business`, `causelist`, `manual`). An officer's Update After Hearing (`case_entry.update_after_hearing`)
  writes a `manual` row of the hearing date with the **next** purpose the officer typed (empty when the case was
  disposed or no date was given), what happened as `business_text`, the outcome as `short_order_text`, and the next
  date as `hearing_date`. It never writes `bench_text` or `causelist_type`.
- **Row 347.** `_sync_hearings` builds its lookup from every row of the case. When a history item's (date, purpose)
  is held by a `manual` row and no `show_business` row of the date exists, it writes the court's `hearing_date`,
  `bench_text`, `causelist_type` and `judge_designation` onto the officer's row (true since row 295). The officer's
  next date is lost from the row, the court's hearing has no court row, and the date is never registered as a
  `case_history` hearing.
- **Row 349.** When a `show_business` row of the date exists, row 345 decision 7 adopts it (`source = dossier`) but
  keeps its own purpose (`""` or `"Show Business"`), because the officer's row holds the record's purpose. The next
  full record (the 3- and 7-day follow-ups of row 238, the 22:00 refresh) builds a fresh lookup: the record's (date,
  purpose) finds the officer's row again, no `show_business` row is left to adopt, so the court's values are written
  onto the officer's row and the adopted row is never updated again (`cases.py` 641-676).
- **Row 350.** A status on an answer other than HTTP 200 (the District Court sends "no record" and other statuses
  as an encrypted HTTP 400, notes §10.3) goes through `_raise_for_http_error`, which raises `NapixNotFound` for 600
  and 628, `NapixInputError` for `HTTP_ERROR_INPUT_CODES` (603 to 608, 619, 620, 623) and `NapixProtocolError` for
  any other status (`client.py` 814-818). On HTTP 200 the same "other" status raises `NapixInputError`
  (`_raise_for_status`), which row 345 decision 5 reads as one empty answer. `hearing_business.ask` catches only
  `NapixNotFound` and `NapixInputError` (line 355), so on the District Court a 601 or 609 reaches the runner as a
  fault: the queue's 10-minute to 72-hour failure ladder repeats the call and spends District Court allowance, for
  an answer that on the High Court would be one empty ask.

**State of the live database** (read only, 28 Dec 2026): `alembic_version` 0052 (0053 of row 209 merged, not yet
applied); `case_hearings` 496,871 rows, all `source = dossier` (no `manual`, no `show_business`), 820 with purpose
`""`, 1,809 (case, date) pairs with more than one row; `hearing_business_checks` empty; no `show_business` queue row;
latest held hearing 23 Dec 2026. Nothing has been written that needs repair.

**Not covered** (for the scribe to propose, not built here):
- The Hearings tab does not label a row's source, so on a hand-entered case linked to its court record the officer's
  row and the court's row of one date read alike. A small "Entered by Hand" mark on `manual` rows (the API already
  returns `source`) is a portal follow-up.
- Other queue kinds that reach the District Court (dossier, order PDF, status batch) read an "other" status on HTTP
  400 as a fault (failure ladder) while the same status on HTTP 200 is skipped by the runner. Whether the client should
  map both paths alike for every caller is a wider question than this row.
- Row 348 (an Update After Hearing moving `cases.last_hearing_date` on a hand-entered case with a CNR) stays its own
  row.

## Decisions
1. **Row 347: the officer's `manual` row is never written by a full record; the court's hearing is kept on its own
   `dossier` row beside it.** *This is the architect's proposal for the owner's decision at approval (backlog row
   356).* The officer's row is their record of what they entered (manual-case-entry decision 42): its next date, purpose
   and texts stay as typed, its `updated_at` never moves after entry. The court's hearing of the same date and purpose
   is a separate `dossier` row with the court's hearing date, bench, list type and judge, as on every other case. It
   is read by Case Details, the research case sheet and the hearing-business registration like any court row (row
   345 decision 8 already leaves `manual` texts out of the first two). This needs the key change of decision 2
   (migration 0054).
   *Alternatives, for the owner:*
   - **B, no migration:** the officer's row is never written, and a history item whose (date, purpose) is held only
     by a `manual` row goes to the court row of the same date that no other item of the record names (an adopted Show
     Business row), else it is left out of `case_hearings` (kept verbatim in `napix_responses` and the snapshot,
     counted `hearings_beside_manual` in the apply counts). It avoids a migration but leaves a court field without a
     typed home whenever no Show Business row exists (CLAUDE.md: a field without a home is a defect), and the match by
     date is weaker than the court's own key. If the owner picks B, decisions 2 and 3 are replaced by this rule, there
     is no migration, and the tests of decision 2 go.
   - **C, today's behaviour:** the court's values written onto the officer's row. Rejected: the officer's next date is
     lost, the court's hearing has no court row, and row 349 cannot be fixed without a second purpose for one key.
2. **Migration 0054 `case_hearings_court_key`: the unique key covers court rows only.** The constraint
   `uq_case_hearings_case_id_business_date_purpose` is replaced by two partial unique indexes:
   `ix_case_hearings_court_key` (case_id, business_date, purpose) WHERE source <> 'manual', and
   `ix_case_hearings_manual_date` (case_id, business_date) WHERE source = 'manual'. The second backs in the database
   the rule Update After Hearing already enforces (one officer record per hearing date, 409 `already_recorded`). Both
   are created before the old constraint is dropped, in the migration's one transaction (about 497,000 rows, seconds).
   The upgrade first counts (case_id, business_date) pairs with more than one `manual` row and stops with a clear
   message if any exist (0 today). The downgrade counts pairs where a `manual` row and a court row share (case_id,
   business_date, purpose), refuses with that count if any exist, and otherwise restores the constraint and drops the
   two indexes. *Alternatives:* add `source` to the old key (rejected: it would also allow a `dossier` and a
   `show_business` row of the same key, which row 221 decision 9 and row 345 decision 6 exist to prevent); keep the
   old constraint name on a partial index (rejected: `NAMING_CONVENTION` names partial unique indexes `ix_*`, as
   `ix_order_sections_current` and `ix_case_entry_matches_open` are).
3. **`_sync_hearings` reads and writes court rows only.** Its lookup holds the case's rows whose source is not
   `manual`; `manual` rows are neither read nor written. A history item's (date, purpose) found in the lookup is
   written as today. A key not found first adopts a `show_business` row of the same date (row 221 decision 9:
   `source = dossier`, the record's purpose, the court's text kept), else adds a `dossier` row. The adoption can now
   always take the record's purpose, because an officer's row no longer holds the court's key. Row 345 decision 7's
   branch (the `adopted` map and the purpose kept beside a `manual` row) is removed, and with it row 345 deviation 2.
   The case row lock before the read (row 345 decision 6) is unchanged.
4. **Row 349 is closed by decision 3, and proved by running the full record twice.** The adopted row carries the
   record's (date, purpose), so the next full record (a 3- or 7-day follow-up, the 22:00 refresh) matches it by the
   court's own key and writes the court's later hearing date, bench, list type and judge onto it, while the officer's
   row stays as written through every run. A full record whose purpose for a date changes between two runs adds a new
   `dossier` row for the new key, as on every case today (unchanged).
5. **`apply_show_business` ignores `manual` rows when it names a new row.** Its row choice is unchanged (the earliest
   `dossier` row of the date, else a `show_business` row, else a new `show_business` row; never a `manual` row). Its
   check for an existing purpose `""` of the date leaves `manual` rows out, so beside an officer's row of purpose `""`
   the court's row takes purpose `""` (not `"Show Business"`), and a later full record whose purpose is `""` matches
   it by key. The purpose `"Show Business"` stays only for a `causelist` row of purpose `""` (no code writes that
   source today).
6. **Row 350: a status is read the same on HTTP 200 and on any other HTTP answer.** A pure helper
   `answer_for_error(exc) -> HearingBusinessAnswer | None` in `services/hearing_business.py` holds row 345 decision 5
   for both paths:

   | Exception from the call | `napix_status` | Answer |
   |---|---|---|
   | `NapixNotFound` | 600, 628 | `not_found` (an empty ask, next step) |
   | `NapixInputError` or `NapixProtocolError` | in `HTTP_ERROR_INPUT_CODES`, or None for `NapixInputError` (ASLMS refused before the call) | `input_refused` (check `not_given` at once) |
   | `NapixInputError` or `NapixProtocolError` | any other status (601, 602, 609, 616, 624, 632 to 634, an unknown code) | `empty` (one ask, next step) |
   | `NapixProtocolError` | in `RETRY_CODES` (629), `AUTH_CODES` (626, 627) or `GATEWAY_CODES` (631) | None: re-raised, the queue's failure ladder |
   | `NapixProtocolError` | None (no status: an undecryptable or unreadable body) | None: re-raised, the failure ladder |
   | any other error (`NapixUnavailable`, `NapixEmptyResponse`, `NapixAuthError`, `NapixGatewayError`, ...) | | None: re-raised, the failure ladder |

   A status in 629, 626, 627 or 631 stays a fault because on HTTP 200 it raises `NapixUnavailable`, `NapixAuthError`
   or `NapixGatewayError`, which take the ladder: both paths then read every status alike. `ask` catches
   `NapixNotFound`, `NapixInputError` and `NapixProtocolError`, takes the helper's answer, and re-raises when it is
   None (the caller rolls back, as today). `ends_at_once` stays and is used by the helper. The call itself is already
   in `napix_call_log` with its `http_status` and decrypted `napix_status`; no answer is stored in `napix_responses`
   for an exception, as on the HTTP 200 path. *Alternatives:* change `_raise_for_http_error` to raise
   `NapixInputError` for the other statuses (rejected here: it changes every caller of the District Court client,
   so the runner would skip, not retry, other statuses on dossier, order PDF and status batch rows; it reverses
   manual-case-entry round 1's mapping, approved 5 Dec 2026, and is listed under Not covered); catch every
   `NapixProtocolError` (rejected: an undecryptable body is a real fault and must be retried and seen).
7. **Hearing-business registration follows on its own.** With the court's hearing on a `dossier` row, a hand-entered
   case linked to its court record also registers the date as `case_history` (row 221 decision 2). `NO_TEXT_HELD`
   already leaves `manual` text out. No change to `register_new`, `due_refs` or the counts.
8. **No repair command.** No `manual` row exists on the live database. A full record that wrote onto an officer's row
   leaves a mark that Update After Hearing never writes: a non-null `bench_text` or `causelist_type` on a `manual` row.
   Verification 1 counts such rows before the `migrate` step; 0 is expected, and any found are reported to the owner
   with the case and date (the officer's own values are in the entry version `hearing_update`), not repaired by code.
9. **No API, screen, setting, audit or reference-data change.** `GET /cases/{ref}/hearings` may return one more row
   for a date on a linked hand-entered case, already possible in its shape (`source` on each row). No audit row:
   system work, as in row 221 decision 6.
10. **Documents.** In this row: the decisions-log entry; the `docs/schema/schema.md` note below and the Notes cell of
    the `case_hearings` row ("Unique (case_id, business_date, purpose)" becomes "Unique (case_id, business_date,
    purpose) over court rows; one `manual` row per (case_id, business_date)"); `docs/napix_integration_notes.md` §7
    "Show Business in daily use (rows 221 and 345)" gains one line: a status on a non-200 answer is read as on HTTP
    200 (row 356); `docs/operations.md` §36 gains the same line and the migration; `docs/ASLMS_Process_Workflows.md`
    §4.11 one sentence: the officer's hearing record is never changed by the court's record, which is kept beside it.
    The Software Documentation is left to the next guides catch-up (row 351), which the scribe extends with this
    sentence.
11. **Deploy: the `migrate` step, before the court's first sitting after the vacation.** The `pre-migrate` backup,
    the `migrate` step (0053 of row 209 if it is still unapplied, then 0054), `docker compose build`, then `api worker
    worker2 scheduler web ai-writer` recreated with `--no-deps --force-recreate` and the court-data switch on. The
    downtime waits for the owner's go-ahead (owner present). No `init` (no seed change).

## Data
Migration **0054** `case_hearings_court_key` (new; no applied migration is edited). No new table, column, enum
value or reference code. The paragraph appended to `docs/schema/schema.md` after the row 345 note:

> As built from show-business-row-fixes (row 356, migration 0054): `case_hearings` (class transaction; PK `id` uuid
> v7; `case_id` → cases RESTRICT; `created_at`, `updated_at`; system-written and officer-written through
> `case_entry`, no `created_by` / `updated_by`) is unique on (case_id, business_date, purpose) over court rows only,
> by the partial unique index `ix_case_hearings_court_key` WHERE source <> 'manual', and on (case_id, business_date)
> for officers' rows, by `ix_case_hearings_manual_date` WHERE source = 'manual'; the constraint
> `uq_case_hearings_case_id_business_date_purpose` is dropped. A full record (`cases._sync_hearings`) and a Show
> Business answer (`cases.apply_show_business`) read and write court rows only: an officer's `manual` row (Update
> After Hearing) is never changed after it is written, and the court's hearing of the same date and purpose is its
> own `dossier` row beside it. A Show Business row is adopted by the first full-record item of its date and takes
> that item's purpose. A Show Business ask reads a status the same whether it came on HTTP 200 or on another HTTP
> answer: 600 and 628 not found, the input-refusal statuses at once, 629, 626, 627 and 631 a fault, any other status
> one empty answer. Grants unchanged (no DELETE; not on the §6 cascade list).

Model (`domain/cases.py`): `UniqueConstraint("case_id", "business_date", "purpose")` becomes
`Index("ix_case_hearings_court_key", "case_id", "business_date", "purpose", unique=True,
postgresql_where=text("source <> 'manual'"))` and `Index("ix_case_hearings_manual_date", "case_id", "business_date",
unique=True, postgresql_where=text("source = 'manual'"))`, so the model and the migrations agree.

## Services
- `services/cases.py`:
  - `_sync_hearings` (decision 3): the case row lock first (unchanged); the lookup from rows `source <> manual`;
    adoption of a `show_business` row of the date by the first unmatched key with the record's purpose; the `adopted`
    map and the `manual` branch removed; docstring and comments name rows 221, 345 and 356.
  - `apply_show_business` (decision 5): the purpose-`""` check adds `CaseHearing.source != HearingSource.MANUAL`;
    docstring updated.
- `services/hearing_business.py` (decision 6):
  - `answer_for_error(exc: Exception) -> HearingBusinessAnswer | None` (pure), importing `HTTP_ERROR_INPUT_CODES`,
    `RETRY_CODES`, `AUTH_CODES`, `GATEWAY_CODES` and `NOT_FOUND_CODES` from `integration/napix/client.py`.
  - `ask`: `except (NapixNotFound, NapixInputError, NapixProtocolError) as exc:` → `answer = answer_for_error(exc)`;
    `raise` when None. The module docstring and `ask`'s docstring name row 356.
- `services/case_entry.py`: unchanged (the 409 `already_recorded` check stays before the insert; the index is its
  database backstop).
- No audit row, no event change. Documents per decision 10.

## API
No endpoint, field or error code changes. `GET /cases/{ref}/hearings` (`cases.view_scope` or `cases.view_all`,
`require_visible`) keeps its shape; on a linked hand-entered case a date may show the officer's row and the court's
row. `POST /case-entries/{id}/hearing-update` (`next_dates.review`, holder or owning department) keeps its 409
`already_recorded`. The published API reference is not regenerated.

## Jobs
None new or changed. The 21:30 `hearing-business` job, the `show_business` queue kind (daily lane, priority 52, ref
`<CNR>|<YYYY-MM-DD>`), the 22:00 refresh and the hearing follow-ups keep their schedules; a `show_business` row whose
ask meets an "other" status on a non-200 answer now ends `done` with answer `empty` instead of `failed`.

## Tests
Unit:
- `test_hearing_business_answer_for_error`: the table of decision 6 row by row: `NapixNotFound` 628 → `not_found`;
  `NapixInputError` None and 605 → `input_refused`, 601 and 699 → `empty`; `NapixProtocolError` 601, 609, 616, 632 and
  699 → `empty`, 605 and 623 → `input_refused`, 629, 626, 627 and 631 → None, no status → None; `NapixUnavailable`,
  `NapixEmptyResponse`, `NapixAuthError`, `NapixGatewayError` → None.
- `test_hearing_business_ends_at_once` unchanged and green.

Database (`tests/db`, scripted gateway `gw.encrypted_status`):
- `test_full_record_leaves_manual_row_as_written` (row 347): a `manual` row (H, "HEARING") with the officer's next
  date, what happened and outcome; a full record bringing (H, "HEARING") adds one `dossier` row (H, "HEARING") with
  the court's hearing date, bench, list type and judge; every column of the `manual` row and its `updated_at` are
  unchanged; the apply counts `case_hearings` 1.
- `test_full_record_twice_updates_adopted_row` (row 349, replaces `test_full_record_adopts_show_business_beside_manual_row`):
  a `manual` row (H, "HEARING") and a `show_business` row (H, "") with the court's text. `_sync_hearings` run once:
  the `show_business` row becomes `dossier` with purpose "HEARING", text kept, the court's values written. Run again
  with a later hearing date and another bench (a follow-up): the same row carries the new values, no row is added
  (`case_hearings` count 0), and the `manual` row is unchanged after both runs (all columns and `updated_at`). Two
  rows of date H in all.
- `test_full_record_twice_without_show_business`: a `manual` row (H, P) and no court row; two runs give one `dossier`
  row (H, P) updated by the second run, and the `manual` row unchanged.
- `test_show_business_beside_manual_empty_purpose`: a `manual` row (H, "") (a disposal); a `given` answer of H adds a
  `show_business` row with purpose `""`; a full record of (H, "") then adopts it by key; the `manual` row unchanged.
- `test_ask_dc_http_400_status_follows_decision_5` (row 350): a District Court case's due check; the gateway answers
  Show Business with HTTP 400 and an encrypted status:
  - 601: `asks` 1, `last_answer = empty`, next step of the ladder, the queue row `done` (not `failed`), no
    `source_failures` row, one `napix_call_log` row with `http_status` 400 and `napix_status` 601, nothing in
    `case_hearings`;
  - 628: `last_answer = not_found`, next step;
  - 605: `input_refused`, check `not_given` at once;
  - 629: the queue row `failed` on the ladder, the check unchanged;
  - an encrypted body the key cannot decrypt: `failed`, the check unchanged.
- `test_ask_hc_and_dc_read_a_status_alike`: status 609 sent on HTTP 200 to a High Court case and on HTTP 400 to a
  District Court case end in the same check state, answer and next ask date.
- `test_migration_0054`: after upgrade the two indexes exist and the old constraint does not; a `manual` row and a
  `dossier` row of the same (case, date, purpose) both insert; a second `manual` row of a (case, date) is refused
  (IntegrityError); two `dossier` rows of one key are refused; the upgrade stops with its message when two `manual`
  rows of a (case, date) exist; the downgrade refuses while a `manual` and a court row share a key, and restores the
  constraint once that pair is gone.
- Unchanged and green: the other `test_hearing_business.py` tests (`test_show_business_write_waits_for_full_record`
  included), the Update After Hearing tests (409 `already_recorded`), the model-and-migration agreement check, the API
  reference test and the call-graph court-call test.

## Verification
1. Before the `migrate` step (read only): `SELECT source, count(*) FROM case_hearings GROUP BY 1`; `SELECT count(*)
   FROM case_hearings WHERE source = 'manual' AND (bench_text IS NOT NULL OR causelist_type IS NOT NULL)` is 0 (any
   row found is reported to the owner with its case and date, decision 8); `SELECT count(*) FROM (SELECT case_id,
   business_date FROM case_hearings WHERE source = 'manual' GROUP BY 1, 2 HAVING count(*) > 1) x` is 0.
2. Deploy per decision 11 from a clean worktree of `main`, with the owner present: `pre-migrate` backup, `migrate`
   (`alembic_version` 0054), `docker compose build`, the app services recreated with the court-data switch on, web
   build ID checked, API health 200, `aslms-backup-1` up.
3. After the migration: `SELECT indexname FROM pg_indexes WHERE tablename = 'case_hearings'` lists
   `ix_case_hearings_court_key` and `ix_case_hearings_manual_date` and not `uq_case_hearings_case_id_business_date_purpose`;
   the `case_hearings` count is unchanged.
4. The first nights after the court's first sitting (with row 345's Verification 4): `SELECT http_status,
   napix_status, ok, count(*) FROM napix_call_log WHERE api = 'dc-show-business-api/showBusiness' AND created_at >
   <21:30> GROUP BY 1, 2, 3`. No `show_business` queue row is `failed` with a `NapixProtocolError` that names a
   status other than 629, 626, 627 or 631: `SELECT last_error FROM fetch_queue WHERE kind = 'show_business' AND
   status = 'failed' AND last_error LIKE 'NapixProtocolError%status%'` read against that list. Record any non-200 status seen in notes §7.
5. Once a hand-entered case with a CNR has a court record and an officer's record of one date: both rows are on its
   Hearings tab, the `manual` row's `updated_at` equals its `created_at`, and after the next full record the court's
   row carries the refreshed values. Repeat of row 345's check: `SELECT count(*) FROM (SELECT case_id, business_date
   FROM case_hearings GROUP BY 1, 2 HAVING bool_or(source = 'dossier') AND bool_or(source = 'show_business')) x` is 0.

## Open questions
None. Decision 1 is the architect's proposal; the owner chooses A (as written) or B at approval, as row 356 asks.

## Deviations
1. **Autogenerate against a scratch database (developer, 28 Dec 2026).** The developer's rule is to autogenerate
   migrations against the dev database, but the dev database is at 0052 and the head is 0053 (row 209 merged, not
   applied), and Alembic refuses to autogenerate against a database behind head. Migration 0054 was autogenerated
   against a scratch database upgraded to 0053 from the same chain (the same schema as dev plus 0053), then reviewed by
   hand: both partial unique indexes created before the old constraint is dropped, the upgrade's count of doubled
   `manual` rows and the downgrade's count of shared keys added. The dev database was only read.
2. **"Failed" in the tests is the queue's failure ladder (developer).** The Tests section says the queue row ends
   `failed` for 629 and an undecryptable body. After one fault the runner keeps the row `pending` with `attempts` 1, a
   `not_before` and `last_error` naming `NapixProtocolError` (the ladder of every queue kind, as in
   `test_gateway_fault_leaves_the_check_and_takes_the_failure_ladder`); the test asserts that, with the check unchanged.
