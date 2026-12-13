# Design: State Insights follow-ups (the case-type save race, the Compliance click, shared links, the 768 px chart grid)

```
slug: state-insights-followups
status: approved
author: architect
date: 2026-12-13
approved_by: owner on 2026-12-13 (as written; the deploy goes with row 298, migration 0047, in one downtime after this row merges)
```

## Context
One small cycle for two backlog rows, by the owner's decision of 7 Dec 2026 ("Rows 268 and 271 are one small cycle
after row 299 and before row 253"). Both rows are folded into this one (row 315).

- **Row 268 `state-insights-case-type-save-race`** (reviewer advisory of row 267, 19 Nov 2026). The 10-minute
  `insights-refresh` places the seed case-type lines inside its long build transaction. A Super Administrator's save of
  the same case type at that moment answers 500 and the choice is lost.
- **Row 271 `state-insights-portal-advisories`** (review advisories of row 259, 20 Nov 2026). Five points on the
  `/insights` page.

The designs this builds on: `docs/design/state-insights.md` (rows 258 to 260, decisions 21 to 24 and 31 to 35),
`docs/design/state-insights-review-advisories.md` (row 267, decision 5 and its deviation 7) and
`docs/design/filter-loading.md` (row 286, decision 4). Plan §5.1 and §5.10. Nothing here departs from the plan.

**The code today (checked on `main` at ad9c0c5, 13 Dec 2026; the rows' line numbers were written in November).**
1. **The race.**
   - `insights_facts.refresh` (`services/insights_facts.py` ~904; the row says ~745) calls
     `insights_groups.place_seed_case_types(session)` first (~921). It then builds up to `INSIGHTS_REFRESH_BATCH`
     (5,000) dirty cases in the same transaction. `refresh_if_free` (~950) wraps it under `REFRESH_LOCK`. The Celery
     task `aslms.insights_refresh` (`jobs/celery_app.py` ~350) and `aslms insights refresh` (`cli/insights.py` ~70)
     commit only at the end.
   - `place_seed_case_types` (`services/insights_groups.py` ~1152) inserts with `ON CONFLICT (case_type_id) DO
     NOTHING`. That is deviation 7 of row 267: a save that commits first wins.
   - `set_case_types` (~906) reads the line with a plain `SELECT` and, when it finds none, adds an ORM row (a plain
     `INSERT`). If the refresh has placed that type's line but not committed, the save's insert waits on the unique
     index `insight_case_type_groups.case_type_id` for as long as the build runs (the full rebuild did 84,668 cases in
     133 s, so 5,000 cases take some seconds). When the refresh commits, the insert fails with a unique violation.
     `put_case_types` (`api/routers/insights.py` ~371) catches only `Forbidden` and `GroupsError`, so the answer is
     500 and the choice is lost.
   - The same plain insert fails the same way when two Super Administrators save the same new line at once.
   - `rebuild` (~958) already places the lines in a short transaction of their own under the lock (~984), so it is not
     part of the fault.
2. **The Compliance click** (`components/insights/InsightsCharts.tsx` ~470, the Compliance With Court Directions card
   and its table). In the State scope a click calls `bandToggled(params, dept, "claimed")` and then sets
   `compliance`. If that department and Claimed are already selected (for example from By Department),
   `bandToggled` reads the click as "the same pair again" and removes `dept` and `band`. The compliance filter is then
   applied to every department. The cell's pressed state (`on`) does not check the band either.
3. **Shared links.** `InsightsPage.tsx` sends the URL's parameters as they are.
   - `scope=state` for a viewer without a State-wide membership answers 403 `state_scope_not_state_wide`.
   - Another department, for a viewer who is not State-wide, answers 403 `department_not_yours`.
   - `dept`/`band` in a department view answer 400 `bad_filter`, and so does `unit` in the State view.
   - Each case shows only the error banner, with no way back to the viewer's own view except editing the address.
   - A link with no `scope` opens the viewer's default view. So a link made in the sender's default view can carry
     filters of the other kind of view (a department head's `unit` opened by a State viewer, a State viewer's `dept`
     opened by a department head).
4. **The State Cases figure.** It is gone. Row 286 (`filter-loading`, decision 4, done 1 Dec 2026) removed the tile:
   `HEADLINE_ORDER` has five figures, and `HEADLINE_FILTERS` has no `state_cases`. The tests
   `lib/insights.test.ts` ("the headline has five figures, State Cases left out") and `insights.test.tsx` ("shows five
   figures in order, no State Cases …") hold it.
5. **The chart grid at 768 px** (`components/insights/insights.module.css` ~149 to 170). `.grid` is a size container
   with two columns from 680 px and three from 1,100 px. At 768 px the shell has no sidebar (the drawer layout is
   below 820 px, `components/shell/shell.module.css` ~499), and the content box is about 736 px wide, so two columns
   show. At 1,024 px the sidebar (248 px) and the 32 px paddings leave about 712 px. **The 768 px container is wider
   than the 1,024 px one.** No container threshold alone can give one column at 768 and two at 1,024, which is what
   decision 32 of state-insights asks for.
6. **`next`.** `frontend/package.json` pins `next` and `eslint-config-next` exactly at 16.4.6 (row 269, deployed
   24 Nov 2026). That release fixes the advisory of deviation 30.

**Not covered.**
- A shared link whose filter value no longer exists, for example a kind group turned off since. It still answers
  400 `bad_filter` with the banner. The owner's rule is about views the viewer may not see.
- Row 269's backlog line has one cell too many (status `review`, then `done` in the design column). It is outside
  this note; the scribe can tidy it.

## Decisions

### A. The case-type save race (row 268)

1. **The save never fails on a line placed at the same moment. It waits for that line, then applies the person's
   choice over it.** In `set_case_types`, for each type:
   1. read the line with `SELECT … FOR UPDATE`, with `populate_existing`;
   2. when there is none, insert with `ON CONFLICT (case_type_id) DO NOTHING RETURNING id`;
   3. when the insert returns nothing (another transaction placed or saved the line and has now committed), read
      the line again with `SELECT … FOR UPDATE` and take the update path.

   Under READ COMMITTED each statement sees the newest committed line. So:
   - the audit row's `before` names the group actually replaced (the seed group, not "other");
   - a choice equal to the line just placed is no change (no audit row, not in the answer), as today.

   Two Super Administrators saving one line at once both succeed. The later commit wins, and each audit row names its
   own `before`.

   *Alternatives:* `ON CONFLICT DO UPDATE`, as the row suggests (rejected: it cannot tell an insert from an update
   without the `xmax` trick, so the audit `before` would read "other" for a seed line it replaced, and an unchanged
   choice would still be written and audited). Catching `IntegrityError` and answering 409 (rejected: the person's
   choice would still be lost, and they would have to save again).
2. **The refresh places the lines in its own short transaction, committed before the build** (the row's first fix,
   kept as well as decision 1). Decision 1 alone removes the 500, but a save would still wait for a build of up to
   5,000 cases.
   - **The new entry point** `insights_facts.run_refresh(session_factory, *, batch) -> RunReport | None`:
     1. one transaction takes `pg_try_advisory_xact_lock(REFRESH_LOCK)`. When the lock is taken it returns None and
        places nothing (one writer at a time, as today). Otherwise it calls `place_seed_case_types` and commits;
     2. a second transaction calls `refresh_if_free(s, batch=batch, case_type_lines=n)` and commits. When another
        run took the lock in between, it answers None, and the lines placed in step 1 stay placed (reference data).
   - **The Celery task** `aslms.insights_refresh` and **`aslms insights refresh`** (without `--all`) call `run_refresh`
     in place of their own `session_scope` and `refresh_if_free`. The rescore drain after them is unchanged.
   - **`refresh()` no longer places lines.** It takes `case_type_lines: int = 0` and records it in the report and the
     `job_runs` counters, so the counter `case_type_lines` keeps its meaning. `refresh_if_free` passes the argument
     through. The dry run is unchanged: it still counts with `count_seed_case_types_missing` and writes nothing.
   - **Every placement is now a short transaction of its own.** That is `run_refresh`, `rebuild` (unchanged), `seed()`
     at `init` and `groups check` (read-only), so no long transaction ever holds an uncommitted line.
3. **Writers take the lines' locks in one order, case-type id ascending, so the two never deadlock.**
   - `place_seed_case_types` sorts the rows it inserts by `case_types.id`. The listing for `groups check` keeps its
     code order.
   - `set_case_types` handles its changes in `case_type_id` order and answers the changed lines in the request's
     order (the answer's order is unchanged).
   - Without this, a batch save of two types in the other order than a concurrent placement could deadlock, and
     PostgreSQL would end one transaction with an error.
4. **The same kind of fault on categories, fixed while here.** `set_categories` never inserts, so it cannot meet a
   unique violation. But it locks rows code by code, while the end step of the 04:45 IST rebuild
   (`discover_categories`) updates every category row in primary-key order, and that pair can deadlock. Before
   changing anything, `set_categories` now locks every row of the batch in one
   `SELECT … WHERE category_code IN (…) ORDER BY id FOR UPDATE`. It writes nothing else and its answer is unchanged.
5. **No new error code, and no change to the endpoints' shapes or texts.** `PUT /admin/insights/case-types` and
   `PUT /admin/insights/categories` keep their `apidocs` entries (`api/apidocs/ops_dates_insights.py`). The entries
   stay true, because the fix only removes a 500 the entries never promised. So `docs/api/*` and
   `frontend/openapi.json` are not regenerated. The router's `except` list is unchanged.

### B. The portal (row 271)

6. **Point 1: a Compliance click keeps the department.** A new pure function in `lib/insights.ts`:
   `complianceToggled(params, dept, which, state: boolean) -> Params`.
   - **State scope, the cell not selected:** it sets `dept=<dept>`, `band=claimed` and `compliance=<which>`, keeping
     every other filter and dropping `page`. This also covers a cell clicked while the same department and Claimed
     are already selected: they stay.
   - **State scope, the selected cell** (`compliance` equal, `dept` equal, `band` `claimed`): it removes `compliance`
     only. `dept` and `band` stay as their own chips. This follows the holder click of decision 23 of
     state-insights, where the second click removes the holder and the overdue chip stays until removed.
   - **A different band selected** for the same department (for example Likely): `band` becomes `claimed`, because
     compliance is counted by owning department.
   - **Department scope:** `toggled(params, "compliance", which)`, as today.

   The chart's bars and its View As Table buttons both use it. A cell shows as pressed (`aria-pressed`, the tick)
   exactly when the function would remove it: in the State scope that needs `compliance`, `dept` **and**
   `band=claimed`.
7. **Point 2 (owner, 7 Dec 2026): a shared link to a view the viewer may not see opens the viewer's own view, with a
   short note and a Clear Filters button.**
   - **The fit.** A pure function in `lib/insights.ts`, `fittedToViewer(params, scopes)`, returns
     `{ params, viewReplaced: boolean, filtersDropped: boolean }`. It is decided from `GET /insights/scopes`, which
     the page already reads, before any count is asked for:
     - **The view.** `scope=state` when `scopes.state` is false is dropped, with `department`. A `department` not
       among `scopes.departments`, for a viewer who is not State-wide, is dropped, with `scope`. A State-wide viewer
       may open any department (decision 18), so their `department` is kept. Either drop sets `viewReplaced`, and the
       viewer's default view applies (the URL then carries no `scope` or `department`).
     - **The filters.** The view that results is read as `currentView` reads it. In a department view `dept` and
       `band` are dropped (the State's filters, row 267 decision 3). In the State view `unit` is dropped (a
       department's filter). Either sets `filtersDropped`.
     - **Everything else is kept:** status, the toggles, the dates and the other dimension filters. The numbers are
       the viewer's own, because the server applies the scope and visibility to every count (decision 20). Nothing
       of another view's counts reaches the browser.
     - When nothing changes, the function returns the params as they are, with both flags false.
   - **The page.**
     - The overview request (and with it the case list, which is drawn only once the overview has answered) waits
       until `GET /insights/scopes` has answered. On a scopes error it goes ahead as today.
     - When the fit changed anything, the page shows the fitted params and replaces the address with them
       (`router.replace`, so Back does not return to the unfitted link). It never sends the unfitted request.
   - **The note.** A kit `Notice` (info tone) above the chips, in a polite live region, with one or both sentences:
     - "The view in this link is not open to you, so your own view is shown: {view name}." The name is the view
       select's own label: "Whole State" or the department's name from the scopes answer.
     - "Filters in this link that do not apply to this view were left out."

     Beside them is the button **Clear Filters**. It does `clearedAll(params)`: every dimension filter and the dates
     are cleared, and the view, status and toggles stay, as Clear All. It also removes the note. Any other change of
     view or filter also removes the note. The note is held in page state, not in the URL, so a reload of the fitted
     address shows no note.
   - **The fallback when scopes is out of date.** If the overview still answers 403 `state_scope_not_state_wide` or
     `department_not_yours`, the page drops `scope` and `department`, shows the view sentence and asks again, once.
     That covers a membership changed within the scopes cache's five minutes, or a department code that is not a
     department, opened by a State-wide viewer. If the request was already in the viewer's default view, the error
     banner shows as today.

   *Alternatives:* the server quietly answering the default view for a view not open (rejected: the API would then
   answer something other than what was asked, and the other API readers and the export rely on the refusal).
   Reacting only to the error answers (rejected: every such link would first flash an error and cost a refused
   request).
8. **Point 3: nothing to build.** The State Cases figure no longer exists (row 286, decision 4). The cycle confirms
   it with the two existing tests named in the Context, and the tester records them in the report.
9. **Point 4: one chart column whenever the shell is in its phone layout.** In `insights.module.css`, after the
   container rules, add `@media (max-width: 819px) { .gridInner { grid-template-columns: minmax(0, 1fr); } }`. Its
   comment names the shell's breakpoint (`shell.module.css`, the drawer below 820 px). The container rules stay for
   the sidebar layout. The result is one column at 375 and 768 px and two at 1,024 and 1,280 px (968 px of content,
   below the three-column 1,100 px), which is decision 32 exactly. A static test keeps the two breakpoints equal.

   *Alternatives:* raising the container threshold above 736 px (rejected: 1,024 px would then show one column,
   against decision 32). A viewport rule alone (rejected: it would ignore the sidebar, which the container counts).
10. **Point 5: done by row 269.** `next` and `eslint-config-next` are pinned at 16.4.6. The tester runs
    `npm audit --omit=dev` and records the result. Any new advisory becomes a new row, not part of this cycle.

## Data
No table, column, constraint, index or reference code changes. **No migration.** `docs/schema/schema.md` is
unchanged.

## Services
- **`services/insights_groups.py`:**
  - `set_case_types` as decisions 1 and 3. A private helper, `_line_for_update(session, type_id)`, does the locked
    read; the insert path is a Core `pg_insert(...).on_conflict_do_nothing(index_elements=["case_type_id"])
    .returning(InsightCaseTypeGroup.id)`. The audit row (`insights.case_type_grouped`, entity
    `insight_case_type_group`, with the line's id) is written as today, once per changed line, with the true `before`.
    `created_by` and `updated_by` are the actor's, as today.
  - `place_seed_case_types` inserts in `case_types.id` order (decision 3). It is otherwise unchanged and still writes
    no audit row.
  - `set_categories` locks the batch's rows first, in id order (decision 4).
- **`services/insights_facts.py`:**
  - `run_refresh(session_factory, *, batch)` (decision 2).
  - `refresh(..., case_type_lines: int = 0)` no longer calls `place_seed_case_types`; `refresh_if_free(..., case_type_lines=0)`
    passes the argument through.
  - The docstrings of the module, `refresh` and `run_refresh` say where the lines are placed.
- **`jobs/celery_app.py`:** `insights_refresh` calls `insights_facts.run_refresh(get_sessionmaker(),
  batch=settings.insights_refresh_batch)`.
- **`cli/insights.py`:** `refresh` (without `--all` or `--dry-run`) calls `run_refresh`. The exit code is 1 when
  another refresh runs, as today.
- Visibility, audit and the no-AI rule are unchanged. These writers read no note, draft, remark or document, and the
  static scan `backend/tests/unit/test_insights_static.py` still covers every Insights module.

## API
No new endpoint, no new field, no new error code.

| Endpoint | Function required | Change |
|---|---|---|
| `PUT /admin/insights/case-types` | `admin.insights_groups` (reserved, Super Administrator) | A save made while the refresh places the same type's seed line (or while another save of it is open) waits for it and answers 200 with the person's choice, in place of 500. The answer's lines stay in the request's order. |
| `PUT /admin/insights/categories` | `admin.insights_groups` | No visible change; the rows are locked in id order first (decision 4). |
| `GET /insights`, `GET /insights/cases`, `GET /insights/export`, `GET /insights/scopes` | `insights.state` or `insights.department`, scope rules of decisions 18 and 19 | Unchanged. The portal fits a shared link to the viewer before asking (decision 7); the server's refusals stay as they are. |

The `apidocs` entries of the two `PUT` endpoints stay as written (decision 5). `test_api_reference` stays green with no
change to `docs/api/`.

## Frontend
- **`lib/insights.ts`:** `complianceToggled` (decision 6) and `fittedToViewer` (decision 7), both pure, with their types.
- **`components/insights/InsightsCharts.tsx`:** the Compliance card's `select` and `on` use `complianceToggled` and
  its pressed rule. No other chart changes.
- **`components/insights/InsightsPage.tsx`:**
  - the overview query is `enabled` once scopes has settled;
  - the fit is applied once per address, then `router.replace`;
  - the note with Clear Filters (`Notice` plus a secondary `Button`) sits between the date bar and the chips;
  - the one refit on the two 403 codes;
  - any `go` clears the note.

  The derived-state pattern that follows the address must not clear the note on the page's own replace.
- **`lib/messages.ts`:** `T.insights.linkFit = { viewNote(name), filtersNote, clearButton: "Clear Filters" }`. The
  texts are as in decision 7, in Title Case only for the button. The wording guards hold.
- **`components/insights/insights.module.css`:** the phone-layout rule of decision 9.
- **The kit, the shell and other routes are unchanged.** Recharts stays loaded only by `/insights`, and First Load JS
  of other routes is unchanged.

## Jobs
No new job and no new schedule. `insights-refresh` (every 10 minutes) now places the seed case-type lines in a short
committed transaction under the refresh lock, then builds in a second transaction. `insights-rebuild` (04:45 IST) is
unchanged. The `job_runs` counter `case_type_lines` keeps its meaning.

## Tests

**Database: the race** (`backend/tests/db/test_insights_groups.py`, using the second-connection pattern
`_open_writer` of `test_insights_facts.py`, which keeps a transaction open under `SET LOCAL ROLE aslms_app`, and a
`threading.Thread` for the waiting side with a join timeout):
- `test_case_type_save_waits_for_uncommitted_placement_and_wins`, the regression of row 268:
  1. a second connection places the seed line of a new type T (`place_seed_case_types`) and does not commit;
  2. a thread runs `set_case_types` for T to a group other than its seed group and is still waiting after 0.5 s;
  3. the second connection commits;
  4. the thread ends with no exception;
  5. the line is the person's group; exactly one `insights.case_type_grouped` row, with `before.group` the seed
     group.

  Run against the old code, it fails with a unique violation.
- `test_case_type_save_equal_to_placed_line_is_no_change`: as above with the seed group as the choice. The answer is
  empty, with no audit row.
- `test_placement_waits_for_uncommitted_save_and_leaves_it`: the reverse order. The placement returns 0 for T, and
  the person's line stays.
- `test_two_saves_of_one_new_line_at_once`: two connections save T to two groups. Both succeed, the later commit's
  group stands, there are two audit rows, and the second's `before` is the first's group.
- `test_case_type_save_answer_keeps_request_order`: a batch of three types given in an order other than id order
  answers in the request's order.
- `test_place_seed_case_types_inserts_in_id_order`: the statement's rows are in ascending `case_types.id` (the
  compiled statement or a recorded `before_cursor_execute`).
- `test_category_save_locks_batch_first`: a second connection holds one category row of a two-code batch `FOR
  UPDATE`. The save waits, then succeeds after that commit, and both codes are changed.

**Database: the refresh** (`backend/tests/db/test_insights_facts.py`):
- `test_run_refresh_commits_placement_before_the_build`: `build` is wrapped so that, when called, it reads the
  placed line from another connection. The line is there, committed. The `job_runs` row's `case_type_lines` equals
  the number placed.
- `test_run_refresh_skips_when_locked`: while another connection holds `REFRESH_LOCK`, `run_refresh` returns None
  and places nothing.
- `test_refresh_places_no_lines`: `refresh(s)` on its own leaves a missing seed line missing.
- `test_place_seed_case_types_after_masters_sync` now runs through `run_refresh`, with its five checks unchanged.
- `test_refresh_dry_run_counts_case_type_lines` is unchanged and green.

**Database: the API** (`backend/tests/db/test_insights_api.py`):
- `test_put_case_types_during_open_placement_answers_200`: a second connection holds an uncommitted placement of T.
  `PUT /admin/insights/case-types` runs in a thread through the test client and commits after the placement commits.
  The answer is 200 with T's line and the person's group, never 500.

**CLI and task:** the existing `aslms insights refresh` tests pass through `run_refresh` (exit 1 when locked, as
today). The task tests in `test_cause_title_signal.py` (`insights_refresh` with its rescore drain, and
`test_refresh_task_drains_when_another_refresh_holds_the_lock`) stay green through `run_refresh`; they already patch
`get_sessionmaker`.

**Frontend unit** (`frontend/src/lib/insights.test.ts`):
- `complianceToggled`:
  - with `dept=EDU&band=claimed`, a click on EDU Overdue keeps `dept` and `band` and adds `compliance` (the
    regression);
  - the second click removes `compliance` only;
  - another department replaces `dept` and sets `band=claimed`;
  - `band=likely` becomes `claimed`;
  - the department scope toggles `compliance` only;
  - `page` is dropped every time.
- `fittedToViewer`:
  - `scope=state` for a viewer who is not State-wide is dropped (`viewReplaced`);
  - another `department` for a department-only viewer is dropped, but kept for a State-wide viewer;
  - `dept` and `band` are dropped in a department view (`filtersDropped`), whether `scope` is given or default;
  - `unit` is dropped in the State view;
  - every other filter is kept;
  - an own-view link comes back unchanged with both flags false;
  - with a scopes default of null, nothing changes.
- A static test: the phone breakpoint in `insights.module.css` equals the shell's (819 px).

**Frontend component** (`frontend/src/components/insights/insights.test.tsx`):
- **A department-only viewer opening `?scope=state&kind=contempt`:**
  - no request with `scope=state` is ever sent;
  - the overview is asked as `?kind=contempt`, and `router.replace` gets `/insights?kind=contempt`;
  - the note shows the view sentence with the department's name;
  - Clear Filters replaces with `/insights` and the note goes.
- **`?dept=HEALTH&band=claimed` for the same viewer:** the filters sentence only.
- **A State-wide viewer opening `?scope=department&department=NOPE`:** the 403 `department_not_yours` answer leads
  to one refit to the default view with the view sentence. A second 403 shows the banner, with no loop.
- **View As Table of Compliance in the State scope with `dept=EDU&band=claimed`:** clicking EDU Overdue leaves the
  department chip in the next request.
- **The existing five-figures test** ("no State Cases") stays, for point 3.

**Screen check** (`frontend/e2e/uicheck.spec.ts`, fixtures `e2e/fixtures/insights.ts`, all four widths 375, 768,
1,024 and 1,280 px, 0 findings):
- A fixture variant `insights-department-viewer`: scopes `state: false`, one department, EDU, default
  `{scope: "department", department: "EDU"}`. The State-only parts of the overview are absent, as the server answers
  in a department scope.
- **New states:**
  - `/insights?scope=state&kind=contempt` (variant `insights-department-viewer`): the note with the view sentence,
    Clear Filters, the Kind: Contempt chip, the By Unit heading;
  - `/insights?dept=HEALTH&band=claimed` (same variant): the filters sentence;
  - `/insights?dept=EDU&band=claimed&compliance=overdue` (State): the Compliance card scrolled into view, its EDU
    Overdue cell pressed, the department chip present.
- **The existing state `/insights (State, default)`** adds a column check on the chart grid's direct children: one
  distinct left edge at 375 and 768 px, two at 1,024 and 1,280 px.

`ruff check .` clean, `pytest -q` green, `npm run lint`, `npm run typecheck`, `npm test` and `npm run build` green,
`npm audit --omit=dev` recorded (decision 10). The uicheck runs on its private network against temporary images, as
runbook section 16 says.

## Verification
The integrator, after the merge and the deploy (a rebuild of `api`, `worker`, `worker2`, `scheduler` and `web` from
`main`, recreated with `--no-deps --force-recreate` and the court-data switch on; no migration):
1. `docker compose exec api aslms insights refresh`. It prints a report (or "another refresh is running"), and
   `aslms insights status` shows the last run's `case_type_lines`. `aslms insights groups check` gives
   `case_types_seed_would_place` 0.
2. The job's log after the next 10-minute run shows `insights-refresh` succeeded, with the counters as before.
3. **The race on dev is not reproduced by hand** (the shared stack is never held open). It is proved by the two-session
   tests above, which the integrator names in the report with their pass.
4. **The owner's browser check** at http://localhost:3000, signed in as a Department Head who holds
   `insights.department` only:
   - open a link the Super Administrator copied from `/insights?kind=contempt` (State view): the page shows the
     department's view, the note and Clear Filters, and no error;
   - Clear Filters leaves the department view with no chip.
5. **As the Super Administrator:**
   - select By Department, Education, Claimed;
   - click Education's Overdue in Compliance: the Education chip stays and the Compliance chip is added;
   - click it again: only the Compliance chip goes.
6. **Narrow the browser to 768 px wide:** the charts are in one column. At 1,024 px they are in two.
7. `npm audit --omit=dev` in `frontend/`: the result is recorded in the report.

## Open questions
None. Point 2's behaviour is the owner's decision of 7 Dec 2026; points 3 and 5 are confirmed done by rows 286 and 269.

## Deviations
Recorded by the developer, 13 Dec 2026. None changes a decision, an endpoint, a field or a text the owner approved.

1. **The pressed rule is its own helper.** `lib/insights.ts` exports `complianceSelected(params, dept, which, state)`
   beside `complianceToggled`; the Compliance card's cells and the chart's selected row both read it, so the pressed
   state and the second click can never disagree (decision 6).
2. **`set_case_types` checks the whole batch first.** Every change is checked (the case type exists, the group is an
   active kind of case) in the request's order before any line is written; the lines are then written in case-type id
   order (decision 3). The first error named is still the request's first, and no line is written before an error.
3. **`set_categories` reads each code afresh after the lock** (`populate_existing`), so a row loaded earlier in the
   same session never shows a group older than the one the lock waited for (decision 4).
4. **The overview waits for fitted filters, not only for scopes.** The overview request is enabled once
   `GET /insights/scopes` has settled *and* the debounced filters it would send are already fitted to the viewer
   (`fittedToViewer` changes nothing on them). Without the second condition the 300 ms debounce would still hold the
   unfitted address for one request after the fit (decision 7, "It never sends the unfitted request").
5. **No flash of the refusal during the one refit.** While the fallback's refit waits for its debounced request, the
   first 403's banner is not shown; a second refusal shows it as today (decision 7).
6. **The fit keeps `page` and `sort`** with every other parameter ("everything else is kept"); only the view pair and
   the filters of the other kind of view are dropped.
7. **The note's layout.** The `Notice` and Clear Filters sit in one wrapping row (`.linkFit` in
   `insights.module.css`), the button beside the sentences on wide screens and below them on a phone.
8. **The layout signature snapshot** (`components/ui/layout-signature.json`, design portal-navy-cream, decision 14) is
   regenerated for the two layout changes of this row: the phone-layout grid rule (decision 9) and `.linkFit`.
9. **Screen check plumbing.** The chart grid carries `data-insights-grid="charts"` so the column check of the existing
   state `/insights (State, default)` finds it; in the fixtures the `dept` chip names its band in the server's words
   and a `compliance` chip is answered, as the server does.
10. **Test helpers.** The two-session helpers (`open_writer`, `new_case_type`, `in_thread`) live in
    `tests/db/insights_support.py`; `test_insights_facts.py` uses them under its old names.
11. **The guides are unchanged.** The Software Documentation's Insights paragraph (section 4.12: "another person
    opening it sees only the counts of their own view") stays true; the note and Clear Filters are a refinement the
    guides' next catch-up can name (row 314 holds the guides' follow-ups).
