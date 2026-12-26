# Design: What happened at each new hearing, from NAPIX Show Business

```
slug: show-business-new-hearings
status: approved
author: architect
date: 2026-12-26
approved_by: owner on 2026-12-26, as written, District Court cases included (decision 4 kept)
```

## Context
Backlog row 221 (owner, 3 Nov 2026: direction approved; decisions log "Owner direction: what happened at each new
hearing, from Show Business"). The plan's Annexure of NAPIX APIs names Show Business, "Business transacted in a case on
a given date", called **"With each new hearing"**, used for the **"Proceedings timeline"**; §5.3 lists Show Business
among the APIs that keep the case page current. Nothing calls it in the daily work today: the hearing history comes
from Search by CNR (`historyofcasehearing`), which gives each hearing's date, purpose, bench and next date but not what
happened. On the dev database (read only, 26 Dec 2026) all 496,871 `case_hearings` rows are `source = dossier` and
none has `business_text` or `short_order_text`.

The owner's direction:
1. New hearings only, found from the court's own record: the daily status check moves a case's
   `last_hearing_date`, or a full-record refresh brings a hearing date not yet held; never from the cause list alone (a
   listed case is often not reached, and the stored lists hold about two thirds of the court's hearings).
2. One call per case and hearing date, the day after the hearing; while the answer is empty, again on a short ladder
   (about 3, 7 and 14 days), then recorded as not given; never asked again once text is held. No backfill of the held
   hearings (about three weeks of the whole allowance).
3. The text goes into the existing `case_hearings.business_text` and `short_order_text`.
4. Every call through `backend/aslms/integration/napix/`, logged, the answer stored verbatim.
5. The architect states how the text is shown on the case page (Hearings tab, history) and to the Case Assistant.

Row 221 was to be designed with row 220 `case-refresh-redesign`. Row 220 was folded into row 238
`rolling-case-refresh` (done, deployed 14 Nov 2026), whose decision 9 built the "new hearing" condition on
`cases.last_hearing_date` (`tracking.followup_condition`) for the dossier follow-ups at 3, 7, 14 and 30 days. This row
reuses that trigger and adds the second one the owner named (a hearing date first brought by a full record).

In place and reused:
- `integration/napix/hc.py::show_business(cnr, business_date)` and `dc.py::show_business` (GET
  `hc-show-business-api/showBusiness` / `dc-show-business-api/showBusiness`, `cino|business_date`), the call recorder
  (`napix_call_log`, `napix_responses` verbatim, `recorder.store_now`), the runner's per-family client
  (`QueueRunner._source_for`) and per-family quota window (row 224).
- `services/cases.py::apply_show_business` (fills `case_number_text`, `business_text`, `short_order_text`,
  `judge_designation` of the hearing of that date, or adds a `show_business` hearing), built in rows 294 and 295 and
  tested on the District Court sample; never called by the daily work yet.
- `fetch_queue` (one row per (`kind`, `ref`), `enqueue(..., requeue=True, as_new=True)`, the failure ladder and
  `source_failures`), the two worker slots, `schedules.PLAIN_SCHEDULE` / `schedule_view`, `job_runs`.
- The Hearings tab (`GET /cases/{ref}/hearings`, `HearingOut` already carries `business_text` and
  `short_order_text`; `components/case/Hearings.tsx` already has a Business column showing "—"), its tab search
  (`hearing_search` already matches both texts), the Timeline tab (`ref_event_type`, `lib/timeline.ts`), the
  Assistant's Case Details source (`assistant_sources`, `assistant_ollama.details_text`), the research index's case
  sheet (`research_chunks.case_sheet_text`, rewritten when a `case_hearings` row changes).

The live answers seen (`docs/specs/samples/show_business_*.json`, `dc/dc_show_business_2026-11-03.json`; notes §7 and
§10.3): `desgname`, `case_number` (zero-padded), `business_date`, `business` (free text: "issue notice returnable on
17.8.2026,", "Disposed of", "Withdrawn"; `""` for a District Court date asked the same day), `short_order_det` (null or
"1-Order Passed"). No field is new; every field already has its home (coverage §D and §F.3). What the High Court
answers for a hearing whose business is not yet recorded (an empty `business`, or `628 RECORD_NOT_FOUND`) has not been
seen live; the design treats both as "empty" (decision 7) and the first night's answers are read in Verification step 4.

Volume, measured on the dev database: hearing rows by business date 7-23 Dec 2026 were 307 to 794 a working day (61 on
a Saturday), about 640 on average; cases whose `last_hearing_date` is that day 299 to 661.

Not covered: a backfill of past hearings (owner: none); an alert to owners when the court records what happened (no
owner direction; a possible follow-up); Update From the Court (row 177) asking Show Business (it stays the full record
and order PDFs); any change to the full-record follow-ups of row 238; reports (the Hearings and Disposals report keeps
its counts); SourceTrace ingestion (the text is a court record field, not a document; nothing is sent).

## Decisions
1. **One record per case and hearing date: a new table `hearing_business_checks`.** It holds the ladder (asks, next ask
   date, last answer) and the outcome (`waiting`, `given`, `not_given`) for each (case, business date) the job finds.
   *Alternatives:* columns on `case_hearings` (rejected: the status check can move `last_hearing_date` before the full
   record brings the hearing row, a date can have several hearing rows (1,809 such pairs on dev), and `case_hearings` is
   rewritten by every full record); the `fetch_queue` row alone (rejected: the queue is derived work state, its row is
   revived and re-tagged by other callers, and the case page would read operations data to say "not given").
2. **A hearing is new when the court's own record says so, from either of two sources** (owner, point 1):
   - `court_status`: the case's `cases.last_hearing_date` H (written from `date_last_list` by the status check and by
     every full record; the trigger of row 238 decision 9);
   - `case_history`: a `case_hearings` row of `source = dossier` whose `business_date` is H (a full record brought a
     date, including a hearing between two status checks that `last_hearing_date` has already moved past).
   Never a cause-list listing, never a `manual` hearing. When both sources name the same date, `court_status` is
   recorded.
3. **No backfill: a start date and a 14-day window.** Only hearings with `H ≥ HEARING_BUSINESS_FROM` (new setting, an
   ISO date; empty switches the feature off: nothing is registered or queued) and `0 ≤ D − H ≤ 14` on the run's IST date
   D are registered. The integrator sets the deploy date. A hearing first found more than 14 days after it took place is
   not asked (the ladder has ended by then). *Alternative:* "hearings found after deployment" by `created_at` (rejected:
   the first full fetches of the backdated load would register years-old hearings).
4. **Which cases.** A case with a CNR, not merged, whose court has a NAPIX family (`courts.napix_family` `hc` or `dc`),
   whatever its status (a hearing that disposed the case is the one whose "Disposed of" matters most) and whether
   claimed or not (the owner's volume counted every held case). A date whose hearing row already holds `business_text`
   is not registered. **District Court cases are included**, through the District Court client and its own allowance
   (the runner's `_source_for`, as the status check and the nightly refresh already route them, design
   `manual-case-entry` decision 48); today these are only the cases entered by hand and found in the court. This goes
   beyond the row's text, which names the High Court API; flagged for the owner, who may strike it at approval
   (then the condition is `napix_family = 'hc'`).
5. **The ladder: asks on days 1, 3, 7 and 14 after the hearing, by IST date** (owner, point 2). Registered on run date D,
   the first ask is on `max(H + 1, D)` (the day after, or at once when found late). After an empty answer on date A the
   next ask is `H + s` for the smallest s in (1, 3, 7, 14) with `H + s > A`; when none is left the check ends
   `not_given`. So at most four asks; a hearing found on day 5 is asked on day 5, then 7 and 14. A late night (host off)
   asks once when it comes back and then follows the remaining steps. A check is never asked again once `given`.
6. **One daily job at 21:30 IST** (`hearing-business`, Celery `aslms.hearing_business`): it registers the new hearings
   (decisions 2 to 4, `INSERT … ON CONFLICT DO NOTHING` on (case_id, business_date)) and queues the due checks
   (`state = 'waiting' AND next_ask_on ≤ D`), oldest hearing first, capped by `HEARING_BUSINESS_DAILY_MAX` (new setting,
   default 3,000, 0 to 20,000; 0 queues nothing and the rest stay due). It runs after the 20:00 status check, so the day's
   moved `last_hearing_date` values are registered the same evening (first ask the next evening), and before the 22:00
   nightly refresh. One `job_runs` row with the counters; no audit row (system work, no person acts; as the nightly
   refresh, design `rolling-case-refresh` decision 21). *Alternatives:* inline registration in the status batch and the
   full-record apply (two more writers in the hottest paths for no gain: the job runs the same evening); folding into
   the 22:00 job (its counters and its off switch are the routine refresh's).
7. **What an answer means.** One queue row per ask: kind `show_business` (new `fetch_kind` value), ref
   `<CNR>|<YYYY-MM-DD>`, daily lane, priority **52**. The answer is:
   - `given`: `business_date` equals the date asked and `business` or `short_order_det` holds text (after `as_text`,
     so `""`, spaces and the sentinels read as absent). `apply_show_business` writes the hearing, the check becomes
     `given`, the event of decision 10 is written;
   - `empty`: the same date with neither text, or no `business_date`; `not_found`: the gateway's 628 (`NapixNotFound`);
     `date_mismatch`: another date answered. All three count as an empty answer: the check's next ask follows decision
     5 and nothing is written to `case_hearings` (the answer is still stored verbatim in `napix_responses`);
   - `input_refused`: `NapixInputError` (the court refused the CNR or date); asking again cannot help, so the check ends
     `not_given` at once;
   - a gateway fault (`NapixUnavailable`, the empty HTTP 200, a timeout) is not an ask: the queue row takes the usual
     failure ladder and the check stays `waiting` with its date; a row that ends `failed` leaves the check due, so the
     next night's job queues it again (`as_new`).
   The handler locks the check `FOR UPDATE`; a check already `given` makes no call (row `skipped`, `already_given`).
8. **Priority 52, after case details and before order PDFs.** The owner's order stands (24 Oct and 12 Nov 2026: case
   details first, then order PDFs). Show Business is a case detail of one hearing: it runs after the status-change
   re-fetches and the hearing follow-ups (50, which usually bring the hearing row the text belongs to), before the
   disposed refresh (55), the routine refresh (56 to 59) and every order PDF (60, 80). About 640 to 1,200 short calls
   (about 0.4 s each at the court) on a working night, about 4 to 5% of the daily allowance, within the daily lane's
   band; the people's reserve is untouched. *Alternative:* 61, after live order PDFs (an officer would wait longer for
   what happened than for the order PDF, which the court publishes later anyway).
9. **Where the text lands on `case_hearings`.** `apply_show_business` fills the earliest `dossier` row of the date,
   else an existing `show_business` row, else adds a `show_business` row (`purpose ''`); it **never writes a `manual`
   row** (an officer's Update After Hearing text). When a later full record brings that date, `_sync_hearings` adopts
   the `show_business` row with `purpose ''` for the first new (date, purpose) instead of adding a second row (it takes
   the dossier's purpose and `source = dossier`), so the text is not left on an orphan row. A date with several dossier
   rows keeps the text on the earliest one; the others show the check's state (decision 11).
10. **The history: one timeline event per hearing given.** New `ref_event_type` `hearing_business_recorded` (label
    "Hearing business recorded", timeline label "What happened at a hearing"), a court event (shown to everyone who can
    see the case, like `listing_changed`), not on the tracking card, not handled by the alerts scan (no alert, see
    Context). Payload `{cnr, business_date, business (≤ 300 characters), short_order (≤ 120)}`, dedupe
    `hearing_business:<CNR>:<date>`. This is the plan's "Proceedings timeline".
11. **The Hearings tab.** `HearingOut` gains two read-only fields from the check of the row's (case, date):
    `business_state` (`given`, `waiting`, `not_given`, or null when never asked: an older hearing, a forum case, the
    feature off) and `business_next_ask_on` (date, only while `waiting`). The Business column shows the court's text and
    the short order as today; with no text it shows, in Title Case:
    - `waiting`: "Not Recorded by the Court Yet" and, muted, "ASLMS Asks Again on 2 Jan 2027";
    - `not_given`: "Not Recorded by the Court";
    - null: "—", as today.
    The texts are court records and visible to whoever may open the case (the endpoint's rule is unchanged).
12. **The Case Assistant.** The Case Details source gains each hearing's business text: the hearings line reads
    `- 23 Dec 2026; purpose: …; bench: …; next date: …; what happened: <business>; order: <short order>`
    (`assistant_sources` adds `business`, `assistant_ollama.details_text` writes it). It is court information from
    NAPIX, open to every assistant user like the rest of Case Details; the server's sentence check sees it in the cited
    source. No prompt version change. The research index's case sheet reads the last 5 hearings' business text with
    their short order ("Hearings: notice issued … | disposed of …"), so meaning search and Similar Cases find it; no
    chunker version change (a sheet is rewritten when its hearing row changes, and no held sheet changes today).
13. **Commands.** `aslms daily-cycle hearing-business [--dry-run]` does what the 21:30 job does (`--dry-run` prints the
    counts and writes nothing); `aslms hearing-business status` prints the waiting, given and not-given counts of the
    last 7 and 30 days and the asks per check. No audit row, as decision 6.
14. **Screens of Data Collection.** Automatic Collection gains the entry "21:30 · Ask the court what happened at each
    new hearing, the day after and again after 3, 7 and 14 days while it has not recorded it", facts `{waiting,
    given_7d, not_given_7d}` shown as "120 waiting, 3,410 recorded and 85 not recorded in the last 7 days". The kind's
    plain name on Overview and Problems and Fixes is "Hearing Business"; a failed row reads "Hearing of 23 Dec 2026,
    GAHC010153612024". Retry on Problems and Fixes works as for any kind (`admin.napix_refetch`).

## Data
Migration **0051** (`0051_show_business_new_hearings`, down revision 0050). Paragraph for `docs/schema/schema.md`
(Group 3, after `case_hearings`):

> | `hearing_business_checks` | id (uuid v7 PK), case_id (→ cases RESTRICT, NOT NULL), business_date (date NOT NULL),
> found_by (`hearing_business_found_by` NOT NULL: `court_status` / `case_history`), state (`hearing_business_state`
> NOT NULL default `waiting`: `waiting` / `given` / `not_given`), asks (smallint NOT NULL default 0; answered asks),
> next_ask_on (date NULL; IST), last_asked_at (timestamptz NULL), last_answer (`hearing_business_answer` NULL: `given`
> / `empty` / `not_found` / `date_mismatch` / `input_refused`), response_id (→ napix_responses RESTRICT, NULL; the
> latest stored answer), given_at (timestamptz NULL), created_at, updated_at | Unique (case_id, business_date). CHECKs
> `ck_hearing_business_checks_waiting` (`(state = 'waiting') = (next_ask_on IS NOT NULL)`),
> `ck_hearing_business_checks_given` (`(state = 'given') = (given_at IS NOT NULL)`), `ck_hearing_business_checks_asks`
> (`asks BETWEEN 0 AND 10`). Partial index `ix_hearing_business_checks_due` (next_ask_on) WHERE state = 'waiting';
> `ix_hearing_business_checks_response_id`. Trigger `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to
> `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE; not on the §6 cascade list). Comment
> `class=transaction`. Written only by `services/hearing_business.py` (the 21:30 job registers, the queue handler
> records each ask); a (case, date) is asked at most four times, on days 1, 3, 7 and 14 after the hearing (IST), and
> never again once `given` (design `show-business-new-hearings`). System-written: no `created_by` / `updated_by`. |

Group 9 note (`fetch_queue`):

> As built from show-business-new-hearings (row 221, migration 0051): `fetch_kind` gains `show_business` (ref
> `<CNR>|<YYYY-MM-DD>`, daily lane, priority 52: one Show Business ask of a hearing on the ladder of
> `hearing_business_checks`). `job_runs.job` gains the free-text value `hearing-business` (the 21:30 IST job and `aslms
> daily-cycle hearing-business`). `ref_event_type` gains `hearing_business_recorded`.

Migration 0051, in order: the three enum types; the table with its constraints, indexes, trigger, comment and grants;
the `ref_event_type` row (`ON CONFLICT DO NOTHING`, the seed's values); last, in an autocommit block (unused inside the
migration, as 0023 and 0046), `ALTER TYPE fetch_kind ADD VALUE IF NOT EXISTS 'show_business'`. Downgrade refuses while
any `fetch_queue` row of kind `show_business` or any `hearing_business_recorded` event exists (the 0046 pattern), else
drops the table and the types and deletes the unused event row; the enum value stays (PostgreSQL cannot drop it).

`case_hearings` itself is unchanged (no column); `napix_coverage.md` unchanged (every Show Business field already has
its home; an empty answer's fields live only in `napix_responses`).

New settings (not secrets; `.env.example` documented): `HEARING_BUSINESS_FROM` (ISO date, default empty = off),
`HEARING_BUSINESS_DAILY_MAX` (int, default 3000, 0 to 20000).

## Services
- `domain/cases.py`: `HearingBusinessCheck` model, enums `HearingBusinessState`, `HearingBusinessFoundBy`,
  `HearingBusinessAnswer`. `domain/ops.py`: `FetchKind.SHOW_BUSINESS`. `domain/reference.py`:
  `EventType.HEARING_BUSINESS_RECORDED`.
- `services/hearing_business.py` (new):
  - `STEPS = (1, 3, 7, 14)`, `WINDOW_DAYS = 14`.
  - `first_ask_on(heard, today) -> date` and `next_ask_on(heard, asked_on) -> date | None` (pure, decision 5).
  - `classify(data, asked) -> HearingBusinessAnswer` (pure, decision 7).
  - `case_conditions()`: decision 4 as SQL (CNR, not merged, court family `hc`/`dc`).
  - `register_new(session, d, start) -> {"court_status": n, "case_history": n}` (decisions 2 and 3; skips dates whose
    hearing row holds `business_text`).
  - `due_refs(session, d, limit) -> list[str]`: `<CNR>|<date>` of the waiting checks due on `d`, oldest hearing first.
  - `run_daily(session, settings, *, today=None, dry_run=False) -> dict`: register, then
    `queue.enqueue(SHOW_BUSINESS, ref, PRIORITY["show_business"], requeue=True, lane=DAILY, as_new=True)` for each due
    ref; returns `{from, registered_court_status, registered_case_history, due, queued, capped, off}`.
  - `async ask(session, source, ref, *, recorder, today=None) -> (result, skipped)`: the runner handler (decision 7):
    locks the check, calls `source.show_business(cnr, date)`, stores the answer with `recorder.store_now` (its id to
    `response_id`), classifies, applies on `given` (`cases.apply_show_business`, then `emit_event`
    `HEARING_BUSINESS_RECORDED`), updates `asks`, `last_asked_at`, `last_answer`, `next_ask_on` or the end state.
    Catches `NapixNotFound` (empty) and `NapixInputError` (`not_given`); lets every other error reach the queue's
    failure ladder. Result `{cnr, business_date, answer, state, next_ask_on}`.
  - `states_for(session, case_id, dates) -> dict[date, (state, next_ask_on)]` for the Hearings tab.
  - `counts(session, d) -> {waiting, given_7d, not_given_7d, given_30d, not_given_30d, asks_per_check}`.
- `services/cases.py`: `apply_show_business` row choice per decision 9 (dossier row, else `show_business` row, else a
  new one; never `manual`); `_sync_hearings` adopts a `show_business` row with `purpose ''` (decision 9).
- `services/queue.py`: `PRIORITY["show_business"] = 52`; the docstring's kinds and priorities.
- `services/runner.py`: `dispatch` handles `FetchKind.SHOW_BUSINESS` with `self._source_for(s, cnr)` (the family's
  client and window); "NAPIX is off" raised as for the other kinds when no client.
- `services/schedules.py`: `run_hearing_business(session, settings, *, today=None)` (a `job_runs` row
  `hearing-business`, failed and re-raised on error, as `run_nightly_refresh`); `PLAIN_SCHEDULE` entry and
  `schedule_view` facts (decision 14). `services/job_repair.py`: `SCHEDULER_JOBS` gains `hearing-business`.
- `services/case_detail.py::hearings`: the two fields of decision 11, read with one query per page.
- `services/assistant_sources.py` (`business` on each hearing), `services/assistant_ollama.py::details_text` (the
  "what happened" part), `services/research_index.py::sheet_inputs` and `research_chunks.case_sheet_text` (decision
  12; the module's SQL scan keeps to court-public columns: `business_text` is one).
- `services/seed.py`: the event's labels (`EVENT_TYPE_LABELS`, `EVENT_TIMELINE_LABELS`); not in
  `TRACKING_CARD_EVENTS`. `services/case_detail.py`: `COURT_EVENTS` gains it.
- `jobs/celery_app.py`: beat `hearing-business` (`crontab(hour=21, minute=30)`), task `aslms.hearing_business`.
- `core/config.py`: `hearing_business_from: date | None = None`, `hearing_business_daily_max: int = Field(3000, ge=0,
  le=20000)`.
- `cli/pipeline.py`: `daily-cycle hearing-business [--dry-run]`; new `cli/hearing_business.py` with `status`.
- Frontend: `components/case/Hearings.tsx` (decision 11) with `messages.ts` texts; `lib/timeline.ts` detail
  `hearing_business_recorded: (p) => join(["Hearing of " + date(p.business_date), str(p.business),
  str(p.short_order)])`; `messages.ts` kind `show_business: "Hearing Business"`; `lib/dataCollection.ts::failedWhat`
  for `show_business`; regenerated `schema.d.ts` and `openapi.json`.
- Documents: `docs/ASLMS_Process_Workflows.md` (the daily rhythm: the 21:30 ask, and "how a held case stays up to
  date"), the Software Documentation (`build.js`, then the `.docx`), `docs/operations.md` new section 36 (the
  settings, the job, `aslms hearing-business status`, what "not recorded" means), `docs/napix_integration_notes.md` §7
  (the empty form seen on the first night), the API reference entry for `GET /cases/{ref}/hearings` and the published
  reference regenerated, `docs/claude_ASLMS_design_decisions.md` entry.

## API
One changed read endpoint, no new endpoint, no new error code:
- `GET /cases/{ref}/hearings`, unchanged `Permission` (`cases.view_scope` or `cases.view_all`) and visibility
  (`require_visible`); each item gains `business_state` (`"given" | "waiting" | "not_given" | null`) and
  `business_next_ask_on` (date or null). `api/apidocs/ops_cases.py` entry text updated.
- `GET /cases/{ref}/timeline`: unchanged; it may now carry `hearing_business_recorded` items (court events, visible to
  every viewer of the case).
- `GET /admin/data-load/schedule` (`admin.data_load`): the new entry and its facts, additive.

## Jobs
- Beat `hearing-business`, 21:30 IST, task `aslms.hearing_business` → `schedules.run_hearing_business`; `job_runs.job
  = 'hearing-business'`.
- Queue kind `show_business`, ref `<CNR>|<YYYY-MM-DD>`, daily lane, priority 52, revived `as_new` by the job for each
  ask; claimed by both worker slots; failure ladder and `source_failures` (`fetch_show_business`) as every kind.

## Tests
Unit:
- `test_hearing_business_ladder`: `first_ask_on` and `next_ask_on` give days 1, 3, 7, 14 and then None; a hearing found
  on day 5 is asked on 5, 7, 14; a late night asks once and follows the remaining steps; IST dates.
- `test_hearing_business_classify`: the three live samples are `given` ("Disposed of" with a null short order
  included); the District Court sample (`business ""`, null short order) is `empty`; spaces and sentinels are empty; an
  answer of another date is `date_mismatch`; `{}` is `empty`.
- `test_timeline_detail_hearing_business` (frontend): the line reads the date, business and short order, never JSON.
- `Hearings.test.tsx`: text shown; "Not Recorded by the Court Yet" with the next ask date; "Not Recorded by the Court";
  "—" for null; Title Case guard passes.
- `dataCollection.test.ts`: the kind's name and `failedWhat` for a `show_business` ref.

Database (`tests/db`, scripted gateway):
- `test_register_from_status_and_history`: a moved `last_hearing_date` registers `court_status`; a dossier hearing row
  of a date not held registers `case_history`; a cause-list listing alone registers nothing; a `manual` hearing,
  a forum case, a case without CNR, a date before `HEARING_BUSINESS_FROM`, a date more than 14 days old and a date whose
  row holds text register nothing; empty `HEARING_BUSINESS_FROM` registers and queues nothing; a second run adds no row.
- `test_daily_job_queues_due_checks`: due checks queued at 52 in the daily lane, oldest hearing first, capped by
  `HEARING_BUSINESS_DAILY_MAX` (the rest stay due); a `done` row revived `as_new`; `--dry-run` writes nothing; one
  `job_runs` row; no audit row.
- `test_ask_given_fills_hearing_and_event`: the pending sample fills the dossier row's `business_text`,
  `short_order_text`, `judge_designation`, `case_number_text`; check `given`, `response_id` set, one
  `hearing_business_recorded` event with the dedupe key; a second ask makes no call (`already_given`).
- `test_ask_empty_follows_ladder_then_not_given`: empty, 628 and another date each count as one ask, write nothing to
  `case_hearings` and move `next_ask_on`; after the day-14 ask the check is `not_given`; `NapixInputError` ends it
  `not_given` at once; `NapixUnavailable` leaves the check unchanged and the queue row on its failure ladder.
- `test_apply_show_business_row_choice`: the dossier row is filled before a `show_business` row; a `manual` row is
  never written; with no row a `show_business` row is added and a later full record adopts it (one row for the date,
  `source = dossier`, the text kept).
- `test_show_business_routes_by_family`: a District Court CNR's ask goes to the District Court client and counts in
  its window; a High Court CNR's to the High Court's.
- `test_hearings_tab_business_state`: the two fields per row; null for a date never checked; the visibility rule
  unchanged (a viewer who may not open the case gets 403/404 as before).
- `test_assistant_case_details_hearing_business`: the Case Details source carries "what happened: …"; the sentence
  check keeps a sentence citing it.
- `test_case_sheet_reads_business_text`: the sheet's Hearings line holds the business text; the sheet is rewritten
  only for the case whose hearing changed.
- `test_schedule_view_hearing_business`: the entry and its facts.
- `test_migration_0051`: upgrade, downgrade refusal while a `show_business` row exists, downgrade on an empty table,
  upgrade again; grants and `class=transaction` comment; no DELETE for `aslms_app`.
- The API reference test (every operation documented) and the call-graph court-call test (no new court-call
  operation: the ask runs only in the worker) stay green.

## Verification
1. Deploy (migration deploy, owner present for the downtime): `pre-migrate` backup, the `migrate` step (0051), `init`
   (seed: the event type), `docker compose build`, set `HEARING_BUSINESS_FROM=<deploy date>` in `.env`, then `up` with
   the court-data switch and `api worker worker2 scheduler web` recreated with `--no-deps --force-recreate`; web build
   ID checked; `aslms-backup-1` up.
2. The evening of the deploy: `docker compose exec api aslms daily-cycle hearing-business --dry-run` reports the
   hearings of the deploy date registered from `court_status` (about 300 to 650 on a working day) and nothing queued
   (first asks are the next evening).
3. The next evening after 21:30: `job_runs` `hearing-business` `success`; `fetch_queue` kind `show_business` rows
   pending or done at 52, daily lane, as many as the checks due; `napix_call_log` api `hc-show-business-api/showBusiness`
   calls equal to the rows run, none outside the worker.
4. The integrator reads 20 stored answers (`napix_responses` api `hc-show-business-api/showBusiness`) of the first
   night and records in notes §7: the share `given` on day 1, the form of an empty answer (empty `business` or 628),
   any key not in coverage §D (a defect if found). If an unexpected form appears (neither text nor 628), stop the job
   (`HEARING_BUSINESS_DAILY_MAX=0`) and report.
5. SQL after 15 days: `SELECT state, count(*), max(asks) FROM hearing_business_checks GROUP BY 1`: no check with more
   than 4 asks; no `given` check asked again (`fetch_queue` rows of a given check all finished before `given_at`, or
   `already_given`); `case_hearings` rows with `business_text` equal to the `given` checks (one per check); no `manual`
   row changed.
6. Calls a day: `show_business` calls on a working night between about 600 and 1,500, and the people's reserve never
   used by the daily lane (System Health's Court Calls figures).
7. Owner's browser check at 1280 px and 375 px: on a case heard yesterday, the Hearings tab shows "Not Recorded by the
   Court Yet" with the next ask date, then the court's text the day it is given; the Timeline shows "What happened at a
   hearing" with the date and text; Data Collection → Automatic Collection shows the 21:30 entry; the case's Assistant
   tab answers "what happened at the last hearing?" with the text, citing Case Details.

## Open questions
None. One flag for the owner at approval: decision 4 includes the District Court cases already held (cases entered by
hand and found in the court), on the District Court allowance; strike it to keep this row to the High Court.

## Deviations
Written by the developer (26 Dec 2026), where the design was silent; the smallest reasonable choice each time.
1. **District Court rows wait on their window.** `show_business` joins `queue.DC_ROW_SQL` (a ref whose first six
   characters are a District Court establishment's code), so the runner claims a District Court ask only while the
   District Court window allows, as it does for that family's dossier and order rows; the call itself goes through
   `_source_for` as designed.
2. **"A hearing row that holds `business_text`" is a court row.** Registration skips a date only when a `dossier` or
   `show_business` row of it holds text; an officer's `manual` text (Update After Hearing) is not the court's record,
   so it does not stop the ask (decision 9 never writes that row either).
3. **A court row beside a `manual` row of the same date.** When the date has no `dossier` or `show_business` row but a
   `manual` or cause-list row already holds purpose `''` (the unique key), the added `show_business` row takes the
   purpose "Show Business". `_sync_hearings` adopts a `show_business` row of the date whatever its purpose.
4. **The sentinels** read as absent in `business` and `short_order_det` (classification and the written hearing):
   `""`, spaces, `0`, `-`, `null`, `none`, `na`, `n/a` (case-insensitive).
5. **Counts.** `not_given` in the last 7 or 30 days is counted by the ending ask (`last_asked_at`); `given` by
   `given_at`; `asks_per_check` is the average asks of the checks that ended in the last 30 days.
6. **Dry run.** `aslms daily-cycle hearing-business --dry-run` rolls its registrations back and writes no `job_runs`
   row; it reports `due` and `capped` as the real run would.
7. **The research sheet** joins a hearing's business text and its short order with `; ` in the "Hearings:" line.
8. **Business column with a short order only** keeps today's form ("—" and the order line); the asking state is shown
   only when the court gave neither text.
9. **A ref whose case or check is gone** (a CNR no longer held, a check missing) ends the queue row `skipped` with
   `no_case` or `no_check` and makes no call.
10. **Portal enum lists.** `HearingBusinessState`, `HearingBusinessFoundBy`, `HearingBusinessAnswer` and
    `HearingOut.business_state` are in `enumLabels.ts`'s not-shown list: the column words them through `messages.ts`.
11. **Readers take business text from court rows only** (review fix). The research sheet's "Hearings:" line
    (`research_index.sheet_inputs`) and Case Details (`assistant_sources.case_details`) read `business_text` only from
    `dossier` and `show_business` rows; a `manual` row's text is the officer's Update After Hearing record
    (manual-case-entry, decision 45), so a hand-entered case later linked to its CNR does not carry it into All Court
    Orders, meaning search, Similar Cases or Case Details. The `manual` row's short order line ("Pending",
    "Disposed: <reason>") is read as before (the readers' behaviour before this row), left for the reviewer.
