# Design: The NAPIX quota window per court family (High Court and District Court)

```
slug: napix-window-per-family
status: approved
author: architect
date: 2026-12-05
approved_by: owner on 2026-12-05 (as written; decision 2: an 11th call, one Overview call between two District Court calls, added to manual-case-entry round 1; decision 7: the runner's District Court branch in manual-case-entry round 2)
```

## Context

**The backlog row.** Row 224 (owner, 3 Nov 2026: direction approved, "before any District Court collection is
built"). The High Court quota window (`services/napix_window.py`, design `napix-window`) treats every
`napix_call_log` row that has `rate_limit_remaining` as a High Court reading, whatever the API. The District Court
APIs have their own allowance of 1,000 calls an hour. That allowance is separate and is ASLMS's alone (row 222, and
the owner on 5 Nov 2026). So one District Court call would be read as a High Court reading. That would cause:
- a false reset in `detect`;
- a wrong anchor, next reset and `remaining` in `assess`, through the unfiltered `readings` query;
- the runner acting on those numbers (`runner.py`: `seed_remaining`, `read_share`, `_blocked`). The load lane would
  spend the daily cycle's reserve, or the worker would wait for a reset that is not coming;
- the court-search guard acting on them too (`court_search.guard`).

`calls_since`, `by_user` and `data_load.hourly_limit` also count every API. Row 222's live check worked around this
with an owner-approved one-off: its 17 `dc-*` rows were written with `rate_limit_remaining` NULL.

**Where row 224 sits.** The approved design `manual-case-entry` (5 Dec 2026) makes row 224 its round 0, built
before rows 293 to 298. Those rounds expect four things from it:
- a High Court window and a District Court window;
- `court_search.guard` applied per family (decision 30), with `NAPIX_DC_SEARCH_FLOOR` 50;
- queue work counted in its family's window (decision 53);
- tests showing that a District Court call never moves the High Court window, and the reverse (decision 53 and
  `test_dc_call_never_moves_hc_window`).

Round 1 (row 293, the DC client live check) runs only after row 224 is merged, so that District Court rate headers
are recorded in their own window and no NULL workaround is needed. Its verification reads both windows with
`aslms system-health`.

**New evidence: Overview no longer counts against the High Court allowance (read-only queries on the dev database,
5 Dec 2026).** The row asked this design to "settle which allowance Overview counts against from the row 222
findings". Row 222 did not call Overview (notes §10.2), but the call log does settle the High Court side. The
runner's window probe is Overview (napix-window decision 4). The call log holds 722,515 `hc-*` rows, 2,008
`overview/overview` rows (1,662 with a reading) and 17 `dc-*` rows (none with a reading), from 1 Oct to 5 Dec 2026.

| | Up to 3 Nov 2026, 14:17 IST | From 3 Nov 2026, 15:36 IST |
|---|---|---|
| High Court readings right after an Overview reading | 403 | 412 |
| … equal to the Overview's count minus one (the same allowance) | **403** | **11** |
| … equal to it within 5 s (both just after a reset, at 999) | 0 | 206 |
| … at least 50 below it (Overview reading near 999, High Court near 97) | 0 | **51** |

- Up to 14:17:48 IST on 3 Nov, every Overview call took one call from the High Court count. For example, on 2 Nov
  the probes read 98, 97, 96 and so on down to 85, carrying on from the High Court's 99.
- From 15:36:54 IST on 3 Nov, an Overview reading of 999 is followed by a High Court reading of 999. Since 9 Nov,
  probes read 996 to 998 while the High Court count stands at 96 to 99.
- The change came in the afternoon of the District Court live check (16:02 IST). The District Court count's first
  reading was 998. The only ASLMS call in between that the High Court count did not take was the Overview probe at
  15:36:54, which read 999. This fits Overview now counting against the District Court allowance (the owner says no
  one else uses it). It is one data point, though, not proof.

**This is a live defect in the High Court window, not only a future risk.** Since 3 Nov, 51 probes read about 900
calls above the High Court reading taken less than 300 s earlier. `detect` counts each one as a precise reset, so
each one became the anchor. In 43 of the 51, the first High Court call of the next window came 59 to 63 minutes
after the probe. The worker had slept until the false expected reset plus the margin, past the real reset at about
HH:31 to HH:35 IST, and lost the start of that window. Decision 3 fixes this.

**What this design does not cover.**
- The District Court client (`integration/napix/dc.py`, round 1).
- Courts with a NAPIX family (round 2).
- District Court queue work, and the runner's District Court branch (decision 7: the first round that queues
  District Court work designs it).
- Any District Court screen beyond the allowance figures.
- No NAPIX call is made by this design or its tests.

**Plan.** The plan names the NAPIX High Court API as the primary source and the District Court API as a later
phase. It says nothing about how quotas are counted, so this item does not deviate from the plan. Decisions 1 and 3
change an approved design and the row's own suggestion. They are marked below.

## Decisions

1. **Two families, told apart by the API path. Overview belongs to neither window.**
   - `hc`: the path starts with `hc-`.
   - `dc`: the path starts with `dc-`, for example `dc-cnr-api/cnr` and `dc-oreder-api/order` (notes §10.1).
   - No family: any other path. Today that is `overview/overview` only. The call log holds no other kind of path.
     Rows with no family are logged and counted as calls as today. Neither window reads them.
   - One definition, in the new `integration/napix/families.py`: `FAMILIES = ("hc", "dc")`,
     `napix_family(api_path) -> "hc" | "dc" | None`, and the two prefixes. The codes are the same as the
     `napix_family` values `hc` and `dc` of manual-case-entry decision 23, so round 2's enum matches.
   - **Deviation from the row's suggestion** (High Court = every path not starting `dc-`). That rule was written so
     that Overview, the probe, would count as High Court. The evidence above shows it has not been High Court since
     3 Nov. Classing it as High Court would keep the false resets.
   - Rejected: a stored column (`napix_call_log.napix_family`). It needs a migration on a 720,000-row table for a
     value the path already fixes.
   - Rejected: a configurable map. A second source could disagree with the code.

2. **Which allowance Overview counts against.**
   - Settled now: not the High Court's (see the table above).
   - Most likely the District Court's, but this is not proven. Until it is, Overview readings stay out of both
     windows. That is safe whichever count Overview uses: nothing is lost, because ASLMS no longer relies on Overview
     for a reading (decision 3).
   - Round 1's live check can settle it with one Overview call between two District Court calls. If the District
     Court count falls across it, Overview joins `dc` (a one-line change in `families.py`, with its test).
   - **Flagged for the owner, approved together with this note:** this adds one call to manual-case-entry
     decision 56's budget of "at most 10" (11 calls, or Overview in place of call 10, the Majuli case-type master).

3. **The runner's window probe becomes the High Court Bench Master.**
   - The call is `hc-bench-master-api/bench` with the configured state code: an answer of about 470 bytes (sample
     `bench_master_2026-09-03.json`), costing one High Court call, as Overview did until 3 Nov. It is logged as
     today: lane NULL, user NULL, the pass's `job_run_id`. Its answer is stored deduplicated like any answer and
     applied to nothing.
   - **This changes napix-window decision 4** ("the probe is a single Overview call"). The reason: an Overview
     reading no longer reads the High Court window.
   - `probes_since` counts probe-API rows (Overview or Bench Master, so older probes still count) with lane NULL
     whose `job_run_id` belongs to a queue pass (`job_runs.job` in `queue-run` or `queue-run-second`). A masters-sync
     Bench Master call, which has a lane or its own job, is never counted as a probe.
   - `aslms napix-probe-rate` measures the High Court window with the same Bench Master call.
   - Rejected: the State master (2.4 KB, about five times larger, otherwise equal).
   - Rejected: running the next queue item as the probe. napix-window already rejected this: a cause-list day is
     many calls.

4. **One window per family, from the same code.**
   - The database functions of `napix_window` take a required keyword `family`: `readings`, `current`,
     `calls_since`, `by_user` and `probes_since` (High Court only). So does `data_load.hourly_limit`.
   - Making it required means every caller names its family, and a forgotten one fails at once.
   - The pure functions `detect` and `assess` do not change.
   - Both families use the same settings: window length `NAPIX_RATE_WINDOW_SECONDS`, margin, probe interval and
     reset jump. The District Court reset has never been observed. Until a precise reset is seen in the District
     Court readings, that window stays `unknown`, where a reading counts only while younger than the probe interval.
     So nothing is assumed about its phase.
   - **No District Court hourly allowance setting.** `hourly_limit(family="dc")` reads the allowance from the District
     Court readings, as the High Court one does (the headers say `name=default,1000;`). A setting of 1,000 would be a
     second source that could disagree with the court. A setting is added only if the headers ever stop carrying it.

5. **Every caller of today names `hc`, and the guards are per family.**
   - These callers read the High Court window: the runner, the court-search guard, the connectivity check, System
     Health's Test Now, the token check, Collect Now (`collect.plan`, `collect` collector state), discovery's share,
     the Data Collection reads, the data-health and System Health blocks, the operations metric and the CLI lines.
   - `court_search.guard(session, user, settings, now, *, family)`:
     - `hc` uses `NAPIX_SEARCH_FLOOR` (50);
     - `dc` uses the new `NAPIX_DC_SEARCH_FLOOR` (50).
     - Each refusal's `retry_after` comes from its own window.
     - The per-user hourly search limit is one count across both families (manual-case-entry decision 53).
   - The connectivity check, Test Now and the token check keep the High Court floor, so their behaviour does not
     change. They test High Court APIs or the shared token. Whether the Overview connectivity check should be guarded
     at all is looked at again once decision 2 is confirmed. It is not part of this item.
   - `NAPIX_DC_SEARCH_FLOOR` is introduced here, so manual-case-entry's settings list now points to it rather than
     adding it.

6. **Rate state inside each process is kept per family.**
   - **The client's `RateLimiter`** keeps the header state (`limit`, `remaining`) per family. Overview's answers go to
     a slot of their own. So a District Court count near zero never slows a High Court call, and the reverse holds
     too. The per-minute pacing (`NAPIX_RATE_LIMIT_PER_MIN`) stays one per client. It is ASLMS's own pacing, and
     splitting it would be a guess about the gateway.
   - **`NapixRecorder`** gains `remaining_of(family)`, set per family by `on_call`. `last_remaining` keeps its meaning:
     the count on the last attempt, whatever the API. The connectivity check and Test Now report that count as the
     answer's own figure.
   - The runner reads and seeds `remaining_of("hc")` in place of `last_remaining`.

7. **The runner stays High Court only, by name. Its District Court branch comes with the first District Court queue
   work.**
   - `QueueRunner` reads only the High Court window, for its seed, re-reads, discovery share, bands and probe. A
     District Court answer inside a pass cannot move its budget (decision 6). No such answer can happen yet.
   - Claiming District Court rows needs several things that do not exist yet:
     - District Court bands;
     - a District Court probe, which needs the round-1 client;
     - District Court reserves;
     - a way to tell a queue row's family.
   - The first round that queues District Court work is manual-case-entry round 2: the weekly `masters` refs `dc_*`,
     "daily lane, District Court window".
   - **Flagged: manual-case-entry must carry the runner's District Court branch in round 2** (or in whichever round
     first queues District Court work), with its migration 0045 if a queue column is chosen. Its build-round table
     names only "the window, its readers, the guard and the console figures" for round 0, which agrees with this
     note. Its decision 53 ("queue work in their family's window") is met by round 2 building on this.

8. **The figures follow their family. API changes are additive only.**
   - Every existing window figure keeps its field and now means the High Court only:
     - `NapixWindowOut`, `AllowanceOut`, `PulseWindowOut`, `CollectWindowOut` and `DiscoveryWindowOut`;
     - `by_user.window`, `calls`, `failed`, `used`, `hourly_limit`.
   - The District Court window is added beside it (API section).
   - Day totals stay "all court calls", with an added split by family. `NapixTodayOut.by_family` already means
     *error* families, so the new split is named `by_court`.
   - Lane counts (load estimate and calls in the last hour) count High Court calls only, so later District Court
     queue work cannot distort the High Court load estimate.
   - The operations metric `aslms_napix_window_remaining` gains a `family` label (`hc`, `dc`). The Grafana panel
     reads `{family="hc"}`. `aslms_napix_calls_last_hour` stays all calls: its alert is about gateway errors as a
     whole.

9. **Portal: the High Court label on today's figures, and a small District Court block.**
   - System Health's "Court Calls Left" becomes "High Court Calls Left". The Court Calls section's resets card
     becomes "High Court Window Resets".
   - A new card, "District Court Allowance", shows calls left (or Not Known Yet), next reset (or Not Known Yet),
     calls since the last reset and its recent resets. With no reading it says "No District Court Calls in the Last
     6 Hours".
   - Data Collection, Automatic Collection: the allowance panel becomes "High Court Allowance", with one line added:
     "District Court: N calls left, resets about HH:MM" or "District Court: Not Known Yet".
   - The Overview tile's calls bar is relabelled for the High Court.
   - These are the console figures manual-case-entry expects. Its round 5 adds nothing to them.

10. **No migration and no index.**
    - The family is derived from `api`, so no column or enum is added.
    - Each family's readings in the 6-hour lookback are at most about 6,000 rows, at 1,000 an hour. They are already
      selected by the `called_at` range on `ix_napix_call_log_called_at`, and the prefix test runs on those rows only.
    - `hourly_limit` reads 24 hours (about 11,000 rows a day measured) on the same index.
    - `schema.md` gains one sentence on the `napix_call_log` row (Data). No table changes.

11. **History stays as written.**
    - The 17 `dc-*` rows of 3 Nov keep `rate_limit_remaining` NULL. The record is not rewritten, and the real values
      are in `docs/specs/samples/dc/dc_probe_calls_2026-11-03.json`.
    - Past windows are not repaired. The window reads 6 hours back, so the false Overview resets stop counting the
      moment the new code reads the log.
    - The NULL workaround is never needed again. From round 1 on, District Court rows carry their real counts.

## Data

No migration. No `ref_*` codes.

`docs/schema/schema.md`, `napix_call_log` row: add one sentence to the notes column.

> `rate_limit_remaining` is a reading of the allowance of the API's court family, told from the path in `api`:
> `hc-…` High Court, `dc-…` District Court. Any other path, Overview included, is in neither quota window (design
> `napix-window-per-family`, decision 1). The 17 `dc-*` rows of 3 Nov 2026 hold NULL by an owner-approved one-off.

## Services

- **`integration/napix/families.py`** (new):
  - `FAMILIES`, `HC_PREFIX = "hc-"`, `DC_PREFIX = "dc-"`;
  - `napix_family(api_path: str) -> Literal["hc", "dc"] | None`, which strips a leading `/`.
- **`integration/napix/client.py`:**
  - `RateLimiter.observe(headers, family)` and `wait(family)` keep the header state per family (None has its own
    slot). The per-minute deque stays shared.
  - `NapixClient._attempt` passes `napix_family(api_path)`.
  - `NapixResult` is unchanged.
- **`integration/napix/hc.py`:** no change. `bench_master()` already exists.
- **`services/napix_store.py`:**
  - `NapixRecorder` keeps a `remaining` value per family, read with `remaining_of(family)` and written with
    `set_remaining(family, value)`;
  - `on_call` sets the slot for the result's family, and also `last_remaining`, as today.
- **`services/napix_window.py`:**
  - `family_condition(family)`, the SQL form of `napix_family`: `api LIKE 'hc-%'` or `api LIKE 'dc-%'`;
  - `readings(session, now, *, family)` and `current(session, settings, now, *, family)`;
  - `calls_since(session, start, *, family, lane_split=False)` and `by_user(session, start, *, family, limit=10)`;
  - `probes_since(session, start)`: decision 3;
  - module docstring updated: two windows, the probe API, Overview in neither window.
- **`services/runner.py`:**
  - `FAMILY = "hc"`, used for the window, the share and the bands;
  - `probe()` calls `self.hc.bench_master()`;
  - `budget_lanes`, `_claim_now`, `seed_remaining` and `_blocked` use `recorder.remaining_of("hc")`;
  - docstring updated.
- **`services/court_search.py`:** `guard(..., *, family)` (decision 5). Its callers today pass `"hc"`.
- **`services/data_load.py`:**
  - `hourly_limit(session, now, *, family)`, filtered by `family_condition`;
  - `allowance` adds the `dc` block;
  - `pulse` adds `dc_window`;
  - the `measure_all` and `measure` lane counts (calls in the last 24 hours and last hour) add
    `family_condition("hc")`.
- **`services/collect.py`, `discovery.py`, `napix_admin.py`, `napix_api_check.py`, `napix_inspect.py`,
  `napix_token.py`:** each passes `family="hc"`. There is no change of behaviour.
- **`services/data_health.py`:**
  - `window_block(session, settings, now, window, *, family)`: the `dc` variant carries
    `search_floor = NAPIX_DC_SEARCH_FLOOR` and no reserves;
  - `napix_health` adds `dc_window`, `today.by_court` and `by_user.dc_window`.
- **`services/system_health.py`:** `napix_cards` adds `dc_window`.
- **`services/ops_metrics.py`:** `aslms_napix_window_remaining{family}`.
- **CLI:**
  - `aslms data-health` and `aslms system-health` print a High Court window line and a District Court window line;
  - `aslms data-load status` names the High Court on its allowance line;
  - `aslms napix-probe-rate` uses the Bench Master call (decision 3).
- **Audit:** nothing new. No new action. Configuration does not change from the application (one new `.env`
  setting).
- **Settings** (`config.py`, `.env.example`): `NAPIX_DC_SEARCH_FLOOR` (default 50, from 0 to 500). No secret.

## API

Every change is a read-only, additive field on an existing endpoint. Functions are unchanged. No field is renamed
or removed. The entries in `backend/aslms/api/apidocs/` are updated and `docs/api/` is regenerated
(`backend/tools/export_openapi.py`).

| Endpoint | Function (unchanged) | Addition |
|---|---|---|
| `GET /admin/napix/health` | `reports.state`, `admin.napix_refetch` or `admin.masters_sync` | `dc_window: NapixDcWindowOut`; `today.by_court: {hc, dc, none}`; `by_user.dc_window` (operators only, as `by_user` today) |
| `GET /admin/data-health` | as today | its `napix` block, as above |
| `GET /admin/system-health` | `admin.service_health` | `dc_window: NapixDcWindowOut` |
| `GET /admin/data-load` | `data_load.READERS` | `allowance.dc: {window_status, remaining, used, next_reset_at, seconds_to_next_reset, hourly_limit, search_floor}` |
| `GET /admin/data-load/pulse` | `data_load.READERS` | `dc_window: PulseWindowOut` |

- `NapixDcWindowOut` has the fields of `NapixWindowOut` without `reserve` and `live_reserve`. Those come with the
  runner's District Court branch (decision 7). `search_floor` holds `NAPIX_DC_SEARCH_FLOOR`.
- `NapixWindowOut` and the other existing window models gain `family: "hc"` (a constant, so a reader can tell the
  two apart).
- Visibility: system figures only, with no case data, under the same functions as today.
- Court searches (`POST /cases/search-court`) are unchanged. Their `napix_budget` refusal now reads the High Court
  window only.

## Jobs

No new or changed job.
- The queue worker slots (`queue-run`, `queue-run-second`) keep their schedule. Only the probe's API and the
  window's family change.
- The 03:45 call-log purge covers every family, as today.

## Tests

Unit:
- `test_napix_family_of_every_path`:
  - every `hc.API` value except Overview gives `hc`;
  - every `dc-*` path of the stubs in `docs/specs/napix/dc/` and notes §10.3 gives `dc`;
  - `overview/overview`, `/overview/overview` and an unknown path give None.
- `test_rate_limiter_state_per_family`: a District Court header of 3 remaining adds no delay before a High Court
  call; a High Court 0 delays a High Court call only; an Overview header changes neither.
- `test_recorder_remaining_per_family`: a District Court result leaves `remaining_of("hc")` as it was;
  `last_remaining` is the latest of any API.
- `test_evidence_sequence_overview_after_3_nov`, the 9 Nov 15:46 to 15:52 sequence (High Court 99, Overview 998,
  High Court 98 and so on):
  - with every row read, `detect` returns the false precise reset, which is the old behaviour, kept as a record;
  - with the High Court family's readings, there is no reset.
- The existing `test_napix_window.py` tests stay green unchanged (the pure part does not change).

Database:
- `test_family_condition_matches_python`: rows of every known path, and a made-up one, are selected by
  `family_condition` exactly as `napix_family` classes them.
- `test_dc_reading_never_moves_hc_window`, also named `test_dc_call_never_moves_hc_window` for manual-case-entry:
  - a High Court sequence with a precise anchor, plus District Court readings at 999 and 998 between its readings;
  - `current(family="hc")` gives the same status, anchor, next reset, remaining and recent resets as without them.
- `test_hc_reading_never_moves_dc_window`: the reverse; the District Court window stays `unknown` with its own fresh
  remaining.
- `test_overview_reading_in_no_window`: an Overview reading of 998 between High Court readings of 99 and 98 moves
  neither window.
- `test_calls_since_and_by_user_per_family`: a person's District Court calls are counted in `dc` and not in `hc`,
  and the reverse; `outside_queue` counts only the family asked for.
- `test_hourly_limit_per_family`: the High Court limit comes from High Court readings only, the District Court limit
  from District Court readings only, and is None without readings.
- `test_guard_per_family`:
  - High Court remaining 10 refuses `family="hc"` with its `retry_after` and allows `family="dc"`;
  - District Court remaining 10 refuses `dc` at `NAPIX_DC_SEARCH_FLOOR` and allows `hc`;
  - the per-user limit counts both families.
- `test_runner_seed_ignores_dc_and_overview` (`test_queue_lanes.py`): a High Court reading of 90, then a District
  Court reading and an Overview reading at 999, means the pass still claims no load-lane row, and `resume_at` is the
  High Court reset.
- `test_runner_probe_is_hc_bench_master`: the probe row has the Bench Master path, lane NULL and the pass's
  `job_run_id`. `probes_since` counts it. It does not count a masters-sync Bench Master call or a connectivity-check
  Overview.
- `test_allowance_pulse_health_figures_per_family`: `GET /admin/data-load`, `/pulse`, `/admin/napix/health` and
  `/admin/system-health`:
  - High Court figures are equal with and without District Court rows;
  - the District Court block counts its own;
  - `today.calls` is the total, and `by_court` adds up to it.
- `test_ops_metrics_window_remaining_family_label`.
- `test_napix_probe_rate_uses_bench_master` (the gateway is scripted, with no real call).
- The API reference coverage test passes with the updated entries.

Frontend (Vitest):
- System Health shows "High Court Calls Left", and the District Court Allowance card with figures and with its empty
  state;
- Automatic Collection's allowance panel has the District Court line, in both its known and Not Known Yet forms;
- both wording suites pass (Title Case, no agency names);
- uicheck states for both screens with District Court fixtures, at 375, 768, 1024 and 1280 px.

No test sets `NAPIX_ENABLED`. Every gateway is the scripted one in `tests/db/conftest.py`.

## Verification

Before the merge (tester, integrator):
- `ruff check`, `pytest -q`, and the frontend suites, build and uicheck, per the definition of done.

Before the deploy (integrator, read only):
- Record the evidence query below, to compare against after the deploy:
  ```sql
  -- High Court readings right after an Overview reading: equal to its count minus one, or 50+ below it
  WITH r AS (SELECT called_at, api, rate_limit_remaining rem,
                    lag(rate_limit_remaining) OVER (ORDER BY called_at, id) prev,
                    lag(api) OVER (ORDER BY called_at, id) prev_api
             FROM napix_call_log WHERE rate_limit_remaining IS NOT NULL AND called_at >= now() - interval '7 days')
  SELECT count(*) FILTER (WHERE rem = prev - 1) AS same_count, count(*) FILTER (WHERE prev - rem >= 50) AS far_below
  FROM r WHERE api LIKE 'hc-%' AND prev_api = 'overview/overview';
  ```

The deploy:
- There is no migration.
- `docker compose build` from a clean worktree of `main`.
- Recreate `api worker worker2 scheduler web` with `--no-deps --force-recreate` and the court-data switch on.
- Check the web build ID.

After the deploy:
1. `aslms data-health` prints the High Court window line. Within about an hour of the worker reaching the live
   reserve, the probe rows carry `api = 'hc-bench-master-api/bench'`, lane NULL and a `queue-run` job. Each probe
   reading is the previous High Court reading minus one, or a real reset.
2. No reset in the High Court window's `recent_resets` comes from a row that is not `hc-` (checked by query over the
   first 24 hours).
3. On a stop at the live reserve, the worker log says "waiting for the window reset at about HH:3x IST". The next
   High Court call comes within a few minutes after the real reset, not about 61 minutes after a probe.
4. `aslms system-health` prints both windows. The District Court window is `unknown` with no reading, because no
   District Court call is made until round 1.
5. On System Health and Data Collection, Automatic Collection, the portal shows "High Court Calls Left" and the
   District Court block's empty state. The owner checks both screens in the browser at 375 and 1280 px.
6. Later, in round 1 (row 293): every District Court call is logged with its real count. The District Court window
   fills, and the High Court window is unchanged before and after. If the owner approves decision 2's extra call,
   the Overview call settles which allowance Overview counts against.

Documents, in the same change:
- `docs/napix_integration_notes.md` §6: the probe is the Bench Master; Overview has been off the High Court count
  since 3 Nov 2026, with the evidence table.
- Notes §10.2: Overview's allowance, as in decision 2.
- `docs/napix_integration_design.md`: the window per family.
- The decisions log, with the change to napix-window decision 4 and the deviation from the row's suggestion.
- `docs/operations.md`: the probe in the window section.
- `.env.example`: `NAPIX_DC_SEARCH_FLOOR`.
- The scribe checks whether the two Word guides mention the Overview probe.

## Open questions

None. The owner settled the two flagged items on 5 Dec 2026 (an 11th call allowed; the District Court branch in round 2):
- Decision 2: one Overview call added to round 1's live check budget, making 11 calls, or replacing call 10.
- Decision 7: the runner's District Court branch belongs in manual-case-entry round 2, the first District Court
  queue work. That note should say so when round 2 is designed.

## Deviations

Choices made while building where the note was silent or did not match the code (developer, 6 Dec 2026):

1. System Health's headline figure read "Calls Left This Hour", not "Court Calls Left"; it now reads "High Court Calls
   Left". The resets card "Recent Resets" became "High Court Window Resets", and the calls bar "Calls This Hour" (on
   the Overview tile and the allowance panel) became "High Court Calls This Hour" with "… High Court calls made this
   hour". `aslms data-load status` says "High Court calls an hour of the N the High Court allows".
2. The District Court Allowance card sits in System Health's Court Connections section after the Access token card. It
   reads `dc_window` of `GET /admin/system-health`, so every `admin.service_health` holder sees it, not only the
   readers of the Court Calls section. "Calls Since the Last Reset" reads Not Known Yet while no reset has been seen.
   The card's recent resets table is captioned "District Court Window Resets".
3. On Automatic Collection, a known remaining count with no expected reset gives "District Court: N calls left"
   (without the reset part), besides the two forms of decision 9.
4. `RateLimiter.observe`, `wait` and `state_of` take the family with a default of `hc`. The client always passes it;
   only the old unit tests call them without one. `RateLimiter.limit` and `.remaining` keep "the last values seen,
   whatever the API", like `last_remaining`.
5. `collect.hourly_limit` keeps a default of `hc` (Collect Now spends the High Court allowance). The District Court
   `napix_budget` refusal names "the District Court gateway's hourly quota" and never names a Collect Now bulk request
   (that request spends the High Court allowance).
6. `NapixByUserOut.dc_window` defaults to an empty list. Each window model's `family` is a constant with a default.
7. The Grafana panel's title became "High Court window remaining".
8. `napix_probe.run` takes `state_code` (default `NAPIX_STATE_CODE`).
9. uicheck: four states with fixture variants `dc-figures` and `dc-none` (System Health's card with figures and with
   no District Court call, Automatic Collection's line known and Not Known Yet). The run itself is the integrator's.
