# Design: System Health in page tabs (Overview, High Court APIs, District Court APIs, ASLMS Services, Court Calls), the District Court request console, and the Data Collection tab "AI and Search"

```
slug: system-health-tabs
status: approved
author: architect
date: 2026-12-23
approved_by: owner on 2026-12-23 (High Court cards all visible, Connection Check on the High Court tab, precedent notes list record only, the District Court console with Send in this row)
```

## Context
Backlog row 325 brings together four requests from the owner. Points 1 to 3 are from 18 Dec 2026 and point 4 from 21 Dec 2026, which the owner asked to be designed with this row. The row is placed after row 324 (guides, done).

1. **ASLMS service checks as tabs.** Show the checks in groups, each group a tab with its working count and a mark when one
   of its checks needs attention. They should be as compact as the court section.
2. **The District Court APIs as their own section.** Use the same card style as the High Court cards, kept apart because
   they are different APIs. The owner also asked whether the court groups should get the same tab treatment.
3. **The whole page in page tabs,** the way Data Collection is split: tabs in the address and old anchors redirecting.
   The owner gave an example set (Overview, High Court APIs, District Court APIs, ASLMS Services, Court Calls). The
   architect proposes the final set, each tab's attention mark and what Check Again refreshes.
4. **A Data Collection tab "AI and Search"** holding the Research Index, AI Summaries and Precedent Notes sections:
   - Each section compact: a status line, one row of figure tiles, Show Details, and one line when switched off.
   - Side by side: three columns on wide screens, two on a tablet, stacked on a phone. The details in two or three
     columns, with the progress bar inside the card.
   - The space below used for lists: the latest summaries with a case link (written or withheld, and the reason), the
     items that could not be written and why, the latest precedent notes, and the research chunks not yet indexed.
   - uicheck at 375, 768, 1024 and 1280 px.

**Owner decisions (23 Dec 2026).** The owner approved the design and answered the four choices it flagged:
- **The High Court cards stay all visible** in their four groups on one tab, with no inner tabs (decision 11).
- **The Connection Check card stays on the High Court tab** with its line about the District Court allowance
  (decision 12).
- **Latest Precedent Notes shows each version's own record only,** never the issue, the officer or the cases
  (decision 28).
- **Changed: the District Court request console with Send is built in this row.** It is no longer a follow-up row
  `dc-console`. It works as the High Court console does for the 17 cards (row 123): the editable request with the full
  request shown, one live Send per click, the same guards, an audit row, the call log (decisions 14 to 14h).

**The plan.** The plan has "Prometheus and Grafana for system health" and "Data collection health: status of the daily
data cycle, and any failed API calls or SourceTrace ingestions". It sets no layout. Phase 3 of the plan brings the
District Court APIs; the console is an operator's check of those APIs, not a collection path. This row changes no rule
of the plan and has no deviation from it.

**What is in place (read in the code and the dev database on 23 Dec 2026).**
- **`/system`** (`components/system/SystemHealth.tsx`, function `admin.service_health`) is one long page, in this order:
  - The Overview card: a ring with the court cards' 24 h answered rate, the server's overall sentence, and four figures
    (Answered, Typical Response, Calls Left from the High Court window, Services Working).
  - **Court APIs** (`#court`): the Access Token card, the District Court Allowance card (row 224), and the 17 High Court
    cards in four groups (`system_health.GROUPS`).
  - **ASLMS Services** (`#services`): 13 checks in one long list (`service_checks.ORDER` and the three AI checks that
    appear only when switched on).
  - **Court Calls** (`#calls`): shown only to holders of a health-reader function (`showsCourtCalls`). It holds the
    recent quota resets, the e-mail outbox figures and today's court call log.
  - The menu children (`SYSTEM_SECTIONS`) are those anchors plus the Access Token modal (`?api=token`). A court card
    opens its request console at `?api=<key>&tab=…`.
- **The District Court APIs.** The client `integration/napix/dc.py` holds 11 APIs (`dc-*`, `dc.API`). Application paths
  call them: the masters sync, dossier, Current Status and Show Business (rows 294 to 296) and the case-entry lookups.
  Every call is in `napix_call_log` under its `dc-…` path, but no card reads those rows. Today's call log names a
  District Court path raw (`COURT_SERVICES` in `lib/dataCollection.ts` knows only `hc-` paths and Overview).
- **District Court data held** (dev database, 23 Dec 2026): Assam's District Court state code 18
  (`states.dc_state_code`), 33 districts with a District Court code (`districts.dc_dist_code`), 206 District Court
  establishments (`courts.napix_family = 'dc'`), each with its case types. **No District Court case, order or hearing
  is held yet.** In the last 7 days the call log has District Court calls only from the weekly masters sync (206 Case
  Types, 34 Court Complex, 1 District, 1 State).
- **Overview (`overview/overview`)** counts against the District Court allowance since row 302. Its card, "Connection
  check", sits in the High Court group "Connection and masters".
- **The request console** exists for the 17 High Court cards only (row 123, design `system-health-inspector`):
  - `napix_inspect` (the form, validation, last send, latest answer, full answer), `napix_samples` (one chooser per
    API), `napix_reference` (inputs, statuses, outputs, documents and pages), `integration/napix/preview.py` (the
    request built from the code that sends it) and `napix_api_check` (the guard and the one Send);
  - the routes `/admin/system-health/napix/{api}` and `…/{api}/console`, `/preview`, `/postman`, `/response`,
    `/reference` and `/test`, all behind `admin.service_health`;
  - the portal's `ConsoleModal` (`components/system/Console.tsx`), keyed only by the API key.
  - The Send's guard already takes the quota window of the API's family (`ApiEntry.family`): the Connection Check's
    Send is refused on the District Court window and `NAPIX_DC_SEARCH_FLOOR` (row 224).
- **Found while designing: the High Court console's held data is not limited to the High Court.** Since row 294 put the
  District Court establishments in `courts`:
  - `napix_inspect.HeldMasters.est_codes()` reads every `courts.est_code`. A District Court code (for example `ASKM01`)
    therefore passes the High Court Case Types, Search by Case Number and Search by Filing Number checks. An unknown
    code's error message lists all 210 codes.
  - The case choosers (`napix_samples`) read every case. Once a District Court case is held they could offer its CNR on
    a High Court card. The order chooser can also pick an uploaded order (`orders.source = 'upload'`), which has no
    `order_no`. Decision 14f fixes both.
- **Data Collection** has four route tabs (`DATA_TABS`, `/data/<tab>`). Old addresses redirect through
  `OLD_DATA_REDIRECTS`. The Research Index, AI Summaries and Precedent Notes sections sit at the foot of Overview
  (`#research-index`, `#ai-summaries`, `#precedent-notes`), shown to `HEALTH_READERS` only. They read the `research_index`,
  `summaries` and `precedent_notes` blocks of `GET /admin/data-health`. These blocks hold counts only, and each section
  is a long column of headings and key-value lists.

**Not covered.**
- Any District Court API outside the 11 of `dc.py` (cause lists, advocate cause list, caveat, party, advocate and FIR
  searches): no card and no console until the client holds them.
- How the District Court client reads the court statuses 624 (state code) and 625 (district code) in an HTTP 400
  answer. Today they become a protocol error (`HTTP_ERROR_INPUT_CODES` holds neither). The console's own checks keep a
  typed state or district code to held values, so a Send rarely meets them. **Follow-up row proposed** (scribe):
  `dc-status-codes`, to read 624 and 625 as input errors, as 603 to 608 are.
- Any change to a status rule, a threshold, a probe or the application's court calls.
- Any start, stop or retry button for the AI work: that stays the CLI's (`aslms research-index`, `aslms summaries`,
  `aslms precedent-notes`).
- The guides: the Software Documentation sections on System Health and Data Collection go to the next guides catch-up
  (decision 37).

## Decisions

### A. System Health in page tabs

1. **Five page tabs, one route each:**

   | Tab | Address | Shown to |
   |---|---|---|
   | Overview | `/system/overview` | `admin.service_health` |
   | High Court APIs | `/system/high-court` | `admin.service_health` |
   | District Court APIs | `/system/district-court` | `admin.service_health` |
   | ASLMS Services | `/system/services` | `admin.service_health` |
   | Court Calls | `/system/calls` | `showsCourtCalls` (unchanged: `admin.service_health` plus a health-reader function) |

   The tab row is the kit's link `Tabs` under the one `PageHeader`, in a `SystemFrame` built like `DataFrame`
   (`app/(portal)/system/layout.tsx`).
   - Alternatives considered: one page with collapsible sections (still long, and nothing to link to); a separate Token
     tab (the token is the High Court gateway's and belongs beside its cards).
   - Reason: this is the Data Collection pattern the owner named, and each tab has a shareable address.
2. **`/system` opens Overview, and old addresses redirect.** All redirects run on the client through `SystemIndex`
   (`replace`, no new history entry), because the hash never reaches the server:

   | Old address | New address |
   |---|---|
   | `/system` | `/system/overview` |
   | `/system#court` | `/system/high-court` |
   | `/system#services` | `/system/services` |
   | `/system#calls` | `/system/calls`, or Overview for a login without the Court Calls tab |
   | `/system?api=<key>&tab=…` with a High Court key, or `api=token` | `/system/high-court` with the query kept |
   | `/system?api=dc_<key>&tab=…` | `/system/district-court` with the query kept |

   The table lives in `OLD_SYSTEM_REDIRECTS` (`lib/routes.ts`), next to `OLD_DATA_REDIRECTS`.
3. **The menu children follow the tabs.** `SYSTEM_SECTIONS` becomes Overview, High Court APIs, District Court APIs, ASLMS
   Services, Court Calls (with `show: showsCourtCalls`) and Access Token (`/system/high-court?api=token&tab=token`). Each
   child matches by path, so `NavTree` no longer needs the hash for `/system`.
4. **Each tab's attention mark.** The mark is drawn from the statuses the server already gives; the portal decides no
   status.
   - The mark is **danger** when an item on the tab is `down`, **warning** when one is `warn`, and absent otherwise.
     `unknown` ("No Recent Calls", "Not Known") never marks.

   | Tab | What it reads |
   |---|---|
   | High Court APIs | The 17 cards' `status` and the Access Token's `status` (`napix_token.status_of`) |
   | District Court APIs | The 11 District Court cards' `status` |
   | ASLMS Services | The checks' `status` |
   | Court Calls | Warning only, when the oldest queued e-mail is over 30 minutes old (`email_oldest_queued_at`, the MailFailing alert's number in `infra/prometheus/rules.yml`) |
   | Overview | No mark (it summarises the others) |

   - A Failing court card marks its tab red, as its own card is red. The overall sentence still caps court cards at
     `warn` (api-health-checker, decision 10, unchanged).
   - The Court Calls tab is not marked for failed e-mails, because failed rows are kept for ever and the mark would
     never clear. The figure stays on the tab.
   - **The kit change.** The kit's `TabItem` gains `mark?: { tone: "warning" | "danger"; label: string }`. It is drawn as
     a `StatusDot` after the label, with the label in visually hidden text ("Needs Attention" or "Not Working"), so the
     meaning is never carried by colour alone. Data Collection does not use it.
5. **The `?api=` overlays stay with their tab.**
   - The High Court console and the token modal open on High Court APIs. `useUrlOverlay` takes the tab's path as its
     base, and `selectTab` writes `/system/high-court?api=…&tab=…`.
   - The District Court console opens on District Court APIs at `/system/district-court?api=dc_<key>&tab=…`
     (decision 14).
   - Closing an overlay returns to the same tab.
6. **No tab repeats the page or tab name as its first heading** (the uicheck `doubled-heading` rule). A tab's sections
   keep their own headings (for example "Connection and Masters" or "Recent Resets").
7. **The "court calls switched off" notice** (`NAPIX_ENABLED` false) stays one notice above the tab row, so it shows on
   every tab.

### B. Overview tab

8. **The headline card is kept, with the District Court added.**
   - **The ring** is the 24 h answered rate of every court card, High Court and District Court together. Its label
     becomes "Court Calls Answered".
     - Alternative considered: High Court only, as today.
     - Reason: the question this tab answers is "are the court's answers coming back". The High Court carries nearly
       all the calls, so the figure hardly moves, and the two families are kept apart on their own tabs and lines.
   - **Answered** and **Typical Response** are computed over the same cards.
   - **Calls Left** becomes two figures:
     - "High Court Calls Left", with the next reset as today.
     - "District Court Calls Left", from `dc_window.remaining`, its next reset or "Not Known Yet".
   - **Services Working** is kept, still tone `danger` when a check is not working.
   - So there are five figures. At 375 px they wrap two to a row.
9. **What Needs Attention: one line per other tab,** each with that tab's mark and a link to the tab. The lines are worded
   in the portal from the same data:
   - **High Court APIs:** "All 17 Working", or the counts by status ("1 Failing, 2 Unsteady, 14 Working"), followed by
     "Access Token Needs Attention" when the token is `warn` or `down`.
   - **District Court APIs:** the same form. When none of the 11 has a call in 7 days: "No District Court Calls in the
     Last 7 Days" (no mark).
   - **ASLMS Services:** "All 13 Working", or the names of the checks not `ok` and not `unknown`, worst first: up to
     three, then "and n More".
   - **Court Calls** (only when that tab is shown): "Nothing Needs Attention", or "The Oldest E-mail Has Waited Over 30
     Minutes".

   The overall sentence (`overall.sentence_key`) stays above the figures, unchanged except that it now counts the
   District Court cards (decision 15).

### C. High Court APIs tab

10. **The content.** The Access Token card, then the 17 High Court cards in their four groups, unchanged. Each group
    heading carries "n of m Working" and the group's mark (the decision 4 rule over its cards).
11. **No inner tabs for the court groups** (owner, 23 Dec 2026: all cards visible).
    - Alternative considered: inner tabs, as for the services.
    - Reason: on a tab of their own the 17 cards fit in four short rows at 1280 px. A tab would hide a failing card
      behind a click, and comparing cards side by side is what the tab is for. The group heading's count and mark give
      the same at-a-glance reading.
    - The services get inner tabs because the owner asked for them (point 1) and their facts are taller (decision 18).
12. **The Connection Check card stays on this tab** (owner, 23 Dec 2026), as the owner's count of 17 has it. It gets one
    muted line: "Its calls count against the District Court allowance."
    - Alternative considered: moving it to District Court APIs.
    - Reason: Overview is a gateway call, not a District Court API. Its console, Send and the connectivity check are
      High Court screens, and it is in the High Court specification (5.1).
    - The District Court Allowance card says the same in its own help line (decision 13). Its console's Send line
      already names the District Court allowance (decision 14d), because its Send spends that window.

### D. District Court APIs tab

13. **The content.** The District Court Allowance card (unchanged, moved here from the court section), then the 11
    District Court cards, in the High Court card style (`CourtCard`: status badge, last call, 24 bars, 24 h and 7-day
    rates), in three groups:

    | Group | Cards |
    |---|---|
    | Masters | States List (`state`), Districts List (`district`), Court Complexes (`court_complex`), Courts in a Complex (`court_list`), Case Types List (`case_type`) |
    | Case Details | Case Details by CNR (`cnr`), Case Status (`current_status`), Hearing Business (`show_business`), Order PDF (`order`) |
    | Searches | Search by Case Number (`case_number`), Search by Filing Number (`filing_number`) |

    - Card keys carry the prefix `dc_` (`dc_cnr`, `dc_order`, …), so they never collide with the High Court keys in
      `?api=`. The part after the prefix is the key of `dc.API`.
    - Status rules, the "answered" rule (`NapixNotFound`, `NapixInputError`) and the 20 s slow p95 are those of
      api-health-checker, decision 4, unchanged. A District Court "no record" (HTTP 400 with the encrypted status 628,
      notes §10.1) is `NapixNotFound`, so it counts as answered.
    - Each card carries its Send state (`test`) and its last send (`last_test`) by the High Court cards' rules
      (decision 14d).
    - The allowance card's help line names Overview as counted against this allowance.
14. **A District Court card opens the request console, as a High Court card does (owner, 23 Dec 2026).**
    - The console is the same modal (`ConsoleModal`) at `?api=dc_<key>&tab=request|response|history|docs`, with the
      same four tabs: Request (the pre-filled, editable form and the full request built from the code that sends it),
      Response (this Send or the last one), History (row 109's `ApiHistory`) and Documentation.
    - "Send · 1 Court Call" is the modal's one primary button and makes exactly one call (decision 14d).
    - Every rule of design `system-health-inspector` holds unchanged for a District Court key. That covers secrets never
      shown, the masked `dept_id`, the cURL and Postman templates with placeholders, the last send with values hidden
      from a viewer who may not see the case, and the full decrypted answer only with `cases.view_all`, audited as
      `napix.response_viewed`.
    - Alternative considered: History only, with the console as a follow-up row (the note's first version).
    - Reason: the owner's answer. The console's parts are per-API tables and choosers keyed by the API, so a second
      family is new entries in the same tables, not a second console.

    **14a. One catalogue for both families** (`services/system_health.py`).
    - `ApiEntry` gains `court: Literal["hc", "dc"]` (default `hc`) and `client_key` (the key in `dc.API`; for a High
      Court entry the card key, as today).
    - `path` and `method` are read from `hc.API` or `dc.API`, never retyped. `family` stays derived from the path (`dc`
      for every District Court entry and for Overview).
    - `DC_CATALOGUE` holds the 11 entries of decision 13, each with its `invoke` on `NapixDistrictCourt`:

      | Key | Kind | Invoke (the `dc.py` method) |
      |---|---|---|
      | `dc_state` | rows | `state_master()` |
      | `dc_district` | rows | `district_master()` |
      | `dc_court_complex` | record | `court_complexes(dist_code)` |
      | `dc_court_list` | rows | `court_list(est_code)` |
      | `dc_case_type` | rows | `case_type_master(est_code)` |
      | `dc_cnr` | record | `case_by_cnr(cnr)` |
      | `dc_current_status` | record | `current_status([cnr])`, one CNR |
      | `dc_show_business` | record | `show_business(cnr, business_date)` |
      | `dc_order` | pdf | `show_order(cnr, order_no, order_date)` |
      | `dc_case_number` | rows | `search_case_number(est_code, case_type, reg_no, reg_year)` |
      | `dc_filing_number` | rows | `search_filing(est_code, case_type, fil_no, fil_year)` |

    - `ALL_BY_KEY` holds both catalogues, and `entry(key)` looks a key up there, so every console route accepts either
      family. `CATALOGUE`, `BY_KEY`, `BY_PATH` and `PATHS` stay the High Court's (the 17 cards and their figures).
      `DC_BY_KEY` and `DC_PATHS` are the District Court's.
    - **The target of a call.** One helper, `system_health.target(entry, client, settings, values)`, builds what the
      `invoke` runs on:
      - a High Court entry gets `NapixHighCourt(...).for_codes(est_code, state_code)`, as today;
      - a District Court entry gets `NapixDistrictCourt(client, state_code)`, where `state_code` is the form's checked
        value, else `NAPIX_DC_STATE_CODE`.

      The preview and the Send both use it, so what the preview shows is what the Send sends. `dc.py` itself does not
      change.

    **14b. The request built from the code that sends it** (`integration/napix/preview.py`).
    - `preview()` gains `court="hc"|"dc"`. For `dc` it runs the `invoke` on a `NapixDistrictCourt` over the
      `CaptureClient`, which records the path, the parameters and the method and stops before any network, as for the
      High Court.
    - The URL is the same base URL plus the District Court path (notes §10.1: the same gateway, `dept_id`, token,
      envelope and `version`). For example `dc-cnr-api/cnr` in lower case, and `dc-oreder-api/order` as the gateway
      spells it.
    - Current Status is a POST with the parameters in the query string, and gets the same method note as for the High
      Court (notes §10.1).

    **14c. The inputs, from the eCourts specification v1.3** (`napix_reference.INPUTS`, one entry per `dc_` key). These
    are the parameters in the order `dc.py` sends them, with the specification's "Request String" table (mandatory or
    optional, format, meaning), ASLMS's notes from `docs/napix_integration_notes.md` §10, and the console's rule. A test
    keeps names and order equal to the preview.

    | Key | Parameters (rule) | Notes shown |
    |---|---|---|
    | `dc_state` | none | "This API takes no input." |
    | `dc_district` | `state_code` (`dc_state_code`) | "18 is Assam in the District Court state master (notes §10.3); the High Court master's 18 is the Gauhati High Court." |
    | `dc_court_complex` | `state_code` (`dc_state_code`), `dist_code` (`dc_dist_code`) | `dist_code`: "The specification says 2 digits; Assam's codes have 3 (300 to 739, notes §10.3)." |
    | `dc_court_list` | `est_code` (`dc_est_code`) | |
    | `dc_case_type` | `est_code` (`dc_est_code`) | |
    | `dc_cnr` | `cino` (`cnr`) | |
    | `dc_current_status` | `cino` (`cnr`) | "The specification allows several CNRs, comma separated; the console sends one." |
    | `dc_show_business` | `cino` (`cnr`), `business_date` (`date`) | |
    | `dc_order` | `cino` (`cnr`), `order_no` (`digits5`), `order_date` (`date`) | |
    | `dc_case_number` | `est_code` (`dc_est_code`), `case_type` (`case_type`), `reg_no` (`digits7`), `reg_year` (`year`) | `case_type`: "Codes are per establishment (notes §10.3); an unknown type answers 628 'no record', not 604." `reg_no`: optional in the specification, required by the console (as for the High Court). |
    | `dc_filing_number` | `est_code` (`dc_est_code`), `case_type` (`case_type`), `fil_no` (`digits7`), `fil_year` (`year`) | as above |

    The new rules, all checked against data ASLMS holds (`HeldMasters`), so a typed code is never an invented one:
    - `dc_state_code`: a held `states.dc_state_code`.
    - `dc_dist_code`: 1 to 3 digits, held as a `districts.dc_dist_code` or a District Court establishment's
      `courts.dc_dist_code` (the set `masters.dc_plan` reads).
    - `dc_est_code`: a held establishment with `courts.napix_family = 'dc'`. The message does not list the 206 codes:
      "Not a District Court establishment code ASLMS holds (Administration, Courts and Forums lists them)".
    - `case_type`: unchanged. It is held for the typed `est_code` (`case_types` by court). For a District Court key
      there is no configured fallback, so the establishment must be typed first.

    No parameter is added that the specification and the live samples do not show.

    **14d. Send: one call per click, through the integration layer, with the High Court Send's guards**
    (`napix_api_check`).
    - `guard()` accepts a key of `ALL_BY_KEY` and refuses, before any call and writing nothing, in today's order:
      1. 404 `not_found` for an unknown key;
      2. 409 `napix_off` with the same text as for the High Court ("Court calls are switched off on this server
         (NAPIX_ENABLED is false)");
      3. 422 `invalid_input` for the form's values (decision 14c);
      4. 409 `no_sample` or `sample_hidden` for a Send without values;
      5. 429 `test_too_soon` (the per-API interval `HEALTH_TEST_API_MIN_SECONDS`, per key);
      6. 429 `test_limit` (`HEALTH_TEST_PER_USER_HOUR`, one count per person across both families, sends and token
         checks together, as today);
      7. 429 `napix_budget` when the **District Court** window's remaining calls are below `NAPIX_DC_SEARCH_FLOOR`
         (`napix_window.search_floor(settings, "dc")`). An unknown remaining allows the Send, as today. The High Court
         window is not read for a District Court Send.
    - `run()` then takes the person's lock first (409 `user_test_running`: one test at a time per person, whichever
      family) and the API's lock (409 `test_running`), checks the interval and the count again, and makes **one call**:
      - on the request's `NapixClient` from `napix_request` (one of `NAPIX_REQUEST_SLOTS`, 503 `napix_busy` when none
        frees);
      - wrapped by `NapixDistrictCourt` (decision 14a);
      - with `max_attempts = 1` and `HEALTH_TEST_TIMEOUT_SECONDS`. The only possible second attempt is the client's
        token renewal after an HTTP 401, logged as its own step.
    - **Logged and counted in the right window.** The `NapixRecorder` writes one `napix_call_log` row per attempt under
      the `dc-…` path, with the caller's `user_id` and the real `rate_limit_remaining`. `families.napix_family` reads
      the row into the `dc` window, never the High Court one. A JSON answer goes to `napix_responses`. A PDF is hashed
      and dropped. The rows are committed in a session of their own as soon as the call ends.
    - **Audited.** One `audit_log` row `napix.api_tested` for every Send, written in its own session in a `finally`,
      with today's `after` keys (`api` = `dc_<key>`, `path`, `params`, `params_sha256`, `edited`, `sample`, outcome,
      `rate_limit`, `structure`, `summary`) and one additive key, `family` (`hc` or `dc`), on both families' rows.
    - **Nothing applied.** A Send writes no case, order, hearing, master, case-type or queue row. The masters sync stays
      the only writer of District Court masters.
    - The card's and the console's Send state (`_test_states`, `send_state`) use the same rules, so a disabled button
      always gives the reason the server would give.
    - In the console, the line under Send names the allowance the call spends, from `family`: "Counts against the
      District Court allowance" for every `dc_` key and for the Connection Check, "Counts against the High Court
      allowance" for the other 16.

    **14e. The default request is filled from held data, never invented** (`napix_samples`, one chooser per `dc_` key).
    Each chooser is one deterministic query (newest first, ties by `id`) over held rows. A District Court case is a
    live case (not merged, with a CNR) whose court has `napix_family = 'dc'`. A case value (CNR, registration or filing
    number) is shown only when the caller may see the case (`visibility.access_basis`). Otherwise the field is empty
    with today's hint ("Type a CNR (the held sample belongs to a case you cannot see)").

    | Key | Default | When nothing is held |
    |---|---|---|
    | `dc_state` | no input | |
    | `dc_district` | `state_code` from `NAPIX_DC_STATE_CODE` (source "settings") | |
    | `dc_court_complex` | `state_code` as above; `dist_code` of the held district with the lowest District Court code, labelled with its name | empty, hint "No District Court district is held yet; the weekly masters sync fills it" |
    | `dc_court_list`, `dc_case_type` | `est_code` of the active District Court establishment first by code, labelled with its name | empty, hint "No District Court establishment is held yet; the weekly masters sync fills it" |
    | `dc_cnr`, `dc_current_status` | the CNR of the District Court case fetched most recently | empty, hint "No District Court case has been fetched from the court yet: type a CNR" |
    | `dc_order` | CNR, order number and date of the latest court order (`orders.source = 'napix'`) of a District Court case with a stored PDF (also "Same as the stored copy" after a Send) | each empty, hint "No District Court order is stored yet: type a CNR, an order number and its date" |
    | `dc_show_business` | CNR and business date of the latest District Court hearing with a business date on or before today | empty, hint "No District Court hearing is held yet: type a CNR and a business date" |
    | `dc_case_number` | the court's `est_code`, case type, registration number and year of the latest fetched District Court case that has them | all four empty, hint "No fetched District Court case has a registration number yet: type an establishment code, a case type of it, a number and a year" |
    | `dc_filing_number` | the same with the filing number and year | all four empty, the same hint with the filing number |

    - A District Court form never falls back to the High Court's `NAPIX_EST_CODE` or `NAPIX_STATE_CODE`.
    - On 23 Dec 2026 no District Court case is held, so the six case and search cards open with their fields empty and
      the hint. The five masters cards open filled.
    - A card's `test.available` is false with the chooser's reason when nothing is held, as for a High Court card.
      The console still sends typed values (system-health-inspector, decision 8).

    **14f. Each family's held data stays its own (fix of what was found while designing).**
    - The High Court rule `est_code` reads only `courts.napix_family = 'hc'` (GAHC01 to GAHC04 today). A District Court
      code is refused on a High Court card, and the message lists the four High Court codes again.
    - The High Court case choosers and their existence checks read only cases whose court has `napix_family = 'hc'`.
    - Both families' order choosers read only `orders.source = 'napix'`.
    - Nothing changes on the screen today, because no District Court case is held and the High Court's latest order is a
      court order. The fix keeps it so once manual entries and District Court cases arrive.
    - Alternative considered: leaving the High Court checks as they are. Rejected because they already accept the 206
      District Court codes.

    **14g. The Documentation tab and the in-app reference** (`napix_reference`).
    - **The document.** `doc_link(key)` gives the pinned eCourts specification v1.3 (`ecourts_spec`, already in `DOCS`
      with its SHA-256) at the API's section. The pages are the PDF page index, equal to the printed number, verified on
      the PDF on 23 Dec 2026:

      | Key | Page | Section |
      |---|---|---|
      | `dc_cnr` | 14 | 5.2 Search by CNR API |
      | `dc_show_business` | 24 | 5.3 Show Business API |
      | `dc_order` | 26 | 5.4 Show Orders API |
      | `dc_current_status` | 28 | 5.5 Search by CNR (Current Case Status) API |
      | `dc_case_number` | 31 | 5.6 Search by Case Number API |
      | `dc_filing_number` | 33 | 5.7 Search by Filing Number API |
      | `dc_state` | 77 | 9.1 State Master API |
      | `dc_district` | 78 | 9.2 District Master API |
      | `dc_court_complex` | 81 | 9.3 Court Complex API |
      | `dc_case_type` | 85 | 10.2 Case Type Master API |
      | `dc_court_list` | 90 | 10.4 Court List API |

    - **General links** (`DC_GENERAL_LINKS`): List of eCourt APIs (page 5), Annexure A on encryption and hash (133),
      Annexure B on the response (136), Annexure C on using Postman (145) and Annexure E on HTTP status codes (152).
      The Subscriber Manual links are as for the High Court.
    - **Status codes:** each API's "Errors/Status" table from the specification (`SPEC_CODES`):

      | Keys | Codes |
      |---|---|
      | `dc_state` | 626, 627, 628, 629, 632 |
      | `dc_district` | 624, 626, 627, 628, 629, 632 |
      | `dc_court_complex` | 624, 625, 626, 627, 628, 629, 632 |
      | `dc_court_list`, `dc_case_type` | 603, 626, 627, 628, 629, 632 |
      | `dc_cnr`, `dc_current_status` | 600, 626, 627, 628, 629, 632 |
      | `dc_show_business` | 600, 601, 626, 627, 628, 629, 632 |
      | `dc_order` | 600, 601, 602, 626, 627, 628, 629, 632 |
      | `dc_case_number` | 603, 604, 605, 606, 626, 627, 628, 629, 632 |
      | `dc_filing_number` | 603, 604, 607, 608, 626, 627, 628, 629, 632 |

      `NAPIX_MEANINGS` gains 625 `INVALID_DIST_CODE` ("The district code is not valid"). `HTTP_ROWS` gains the row
      "HTTP 400 with an encrypted status": "The District Court's way of giving a court status (628 'no record' is the
      common one); ASLMS decrypts it (notes §10.1)". `http_meaning(400)` gives that meaning.
    - **Outputs:** `DC_OUTPUTS`, the paths and types (never the examples) of `docs/specs/napix_dc_field_inventory.md`,
      by section (`state`, `district`, `court_complex`, `court_list`, `casetype`, `cnr`, `current_status`,
      `show_business`, `case_number`, `filing`). `dc_order` is a PDF. A test keeps the block equal to the file, as for
      the High Court inventory. "Paths not in the field inventory" on the Response tab reads the same block, so a new
      District Court field shows as a field without a home.
    - **The signature.** The District Court's `response_token` has never matched (notes §10.1). The reference gives a
      `family_note` for a `dc_` key: "The District Court answers have never matched their signature in the live checks
      (notes §10.1). ASLMS keeps the answer and records the signature as not matching." On the Response tab the
      signature reads "Does Not Match (Expected for the District Court APIs)" for a `dc_` key.
    - The build and read steps (`BUILD_STEPS`, `READ_STEPS`) are the same for both families (notes §10.1).

    **14h. The summary of a Send** (`napix_api_check`). Only computed facts are given, never a value from a name field,
    as for the High Court:
    - **Masters:** the row count. Court Complexes gives the complexes and the establishments, read by the masters
      sync's `complex_establishments`. Each master also gives "ASLMS holds":
      - States List: the states with a District Court code;
      - Districts List: the districts with a District Court code;
      - Court Complexes: the District Court establishments of that district;
      - Case Types List: the case types held for that establishment.

      Courts in a Complex has no held count (ASLMS does not keep the court list).
    - **Searches:** "Distinct cases (CNR)", "The source case is among the rows" (with a held sample) and "Of them held
      by ASLMS".
    - **Case Details by CNR:** the High Court's five facts (the CNR matches, case status, a next date present, orders,
      hearings). The District Court record uses the same field names (`pend_disp`, `date_next_list`, `interimorder`,
      `finalorder`, `historyofcasehearing`).
    - **Case Status:** blocks returned and whether the CNR matches (`dc.status_rows`).
    - **Hearing Business:** the business date matches; business text is present.
    - **Order PDF:** size, pages, and whether it is the same as the stored copy.
15. **The District Court cards join the overall line.**
    - `court_statuses` reads both catalogues, with District Court cards capped at `warn` like the High Court cards.
    - `OverallCountsOut` gains `dc_working` and `dc_total` (additive). `court_working` and `court_total` stay the High
      Court's 17.

### E. ASLMS Services tab

16. **Four service groups, defined on the server** (`service_checks.GROUPS`, in this order):

    | Group (key) | Label | Checks |
    |---|---|---|
    | `core` | Portal and Database | `api`, `web`, `db_pool`, `db_direct`, `redis` |
    | `background` | Background Work | `worker`, `scheduler` |
    | `documents` | Documents and Backups | `store`, `clamav`, `backups` |
    | `ai` | AI Services | `assistant_model`, `research_model`, `ai_writer`, each present only when switched on, as today |

    - Each check in `GET /admin/system-health/services` gains `group`. The answer gains `groups`: `[{key, label, working,
      total, status}]`, where `status` is the worst known status of its checks (`unknown` when none is known).
    - A group with no check today (AI Services when all three are off) is left out of `groups`.
    - A future check missing from `GROUPS` goes to a trailing group `other`, "Other Services". A test keeps every
      `LABELS` key grouped.
    - Reason for these groups: they follow what an operator restarts together, and match the runbook's sections.
17. **The groups are inner tabs.**
    - Built from the kit's new `PanelTabs`: in-page tabs with `role="tablist"`, buttons, arrow keys, `aria-controls`,
      and each tab with a count and a mark. It is extracted from the console's private `ModalTabs`, which the console
      then uses, with the same DOM ids.
    - Each tab shows its label, the count "n/m" (accessible name "n of m Working") and the decision 4 mark.
    - The group is in the address (`?group=core`), written with `replaceState`.
    - With no `group`, the tab opens on the first group marked danger, else the first marked warning, else the first
      group, so a failing check is never hidden behind a tab.
18. **Each check is a compact card,** in the same grid as the court cards (`s.grid`):
    - the label as the title and the status badge at the top right (portal-ui-kit-fixes, decision 12);
    - the headline as one muted line;
    - the duration;
    - "Show Details" (the kit `Collapsible`) with the facts in a `KvList`.

    This replaces today's one-column `ListRow` list. Nothing on the server's checks changes.

### F. Court Calls tab

19. **Today's Court Calls section,** unchanged: Recent Resets and E-mail side by side from 900 px, and the call log in its
    `ScrollBox` with More. The call log query runs only while this tab is open. The e-mail figures are also read for the
    tab's mark and Overview's line (decision 20).
20. **District Court services named in the call log.** `COURT_SERVICES` gains the 11 `dc-…` path prefixes, named with the
    District Court card names and a "District Court:" prefix (for example "District Court: Case Details by CNR"). A
    District Court row is never shown as a raw path or under a High Court name.

### G. Check Again and reading

21. **Check Again** stays the page's one primary button, on every tab, and re-reads everything the page shows:
    - `GET /admin/system-health` (both families' cards and windows);
    - `GET /admin/system-health/token`;
    - `GET /admin/system-health/services` (runs the service probes);
    - for Court Calls readers, `GET /admin/napix/health`, `GET /admin/data-health`, and the call log when its tab is
      open.

    Every one is a read: no court call, nothing audited. The button is busy while any of them is in flight. While a
    console is open, its own Send is the modal's primary button, as today.
    - Alternative considered: re-reading the open tab only.
    - Reason: the tab marks and Overview's lines come from every source, so a partial refresh would leave a stale mark
      beside a fresh tab.
22. **Polling, as today:**
    - the summary every 60 s while visible, and after each Send (either family);
    - the services on page open, on Check Again and on window focus;
    - the token on open and on Check Again;
    - the Court Calls reads on open and on Check Again.

    These reads load on every tab, because the marks need them. The page reads the same sources it reads today: no new
    query on open, and the call log's query only on its tab.

### H. Data Collection: the "AI and Search" tab

23. **A fifth Data Collection tab, "AI and Search",** at `/data/ai-search`, after Problems and Fixes.
    - It is shown to `HEALTH_READERS`, the guard of `GET /admin/data-health` and of the new lists (decision 29).
    - `DATA_TABS` and the menu children gain it.
    - The three sections leave Overview, which ends with Month by Month.
24. **Old anchors redirect.** `/data/overview#research-index`, `#ai-summaries` and `#precedent-notes` are replaced, on the
    client, by `/data/ai-search#research-index`, `#ai-summaries` and `#precedent-notes`. The tab scrolls to the anchor
    once drawn (row 173's deviation 6 pattern). The ids stay on the cards.
25. **Three compact cards,** in a grid that is a size container:
    - three columns from 900 px of content width, two from 560 px, one below;
    - so 3 columns at 1280, 2 at 1024 and 768, and 1 at 375.

    Each card has:
    - **Status line:** the title, the On or Off badge, and one status:
      - Research Index: the Model badge from `readiness` and the live model key.
      - AI Summaries: the Summary Writer badge (`WriterBadge`).
      - Precedent Notes: "n Queued, m Writing".
    - **One row of three figure tiles,** with the kit `Kpi` in a new `compact` size:

      | Card | Tiles |
      |---|---|
      | Research Index | Indexed (`vectors_live`), Waiting (`waiting`), Refused (`failures_open`) |
      | AI Summaries | Written (24 h), Withheld (24 h), Not Written (`failures_open`) |
      | Precedent Notes | Written, No Match, Failed (`versions_7d`, 7 days) |

    - **The progress bar inside the card:** Research Index coverage, with success from 99% (`READY_COVERAGE`); AI
      Summaries' claimed cases (current, out of date, none). Precedent Notes has no bar.
    - **Show Details** (the kit `Collapsible`): everything today's section shows, as `KvList`s in two columns inside the
      card, three where the card is wider than 560 px. This covers the last run, the last full check, earlier models'
      vectors, Cases Ready for Similar Cases, requests waiting, median time, cut-short counts, entries by state and table
      sizes.
    - **Unknown values:** "Not Known Right Now" for a part in `timed_out`, never 0, as today.
    - **When switched off,** the card is the title, the Off badge and one line ("Meaning Search Is Switched Off on This
      Server", "AI Summaries Are Switched Off on This Server" or "Precedent Notes Are Switched Off on This Server"), with
      no tiles, no bar, no details and none of its lists.
26. **The lists, below the cards.** The area is two columns from 1100 px of content width and one below.
    - Each list is a `DataTable` in a `ScrollBox`, with 20 rows and More, stacking as cards on phones (`portal-ui-polish`).
    - Each list has a count where the server gives one, and the kit's empty state.
    - In this order:
      - **Latest AI Summaries:**

        | Column | Content |
        |---|---|
        | When | |
        | Case | The case number, linked to its AI Summary tab (`casePath(ref, "summary")` in `lib/refs.ts`), or to the Orders tab for an order summary |
        | What | "Case Summary", or "Order Summary of ‹date›" |
        | Result | Written or Withheld, as a badge |
        | Reason | Words for the `checks.withheld` code (`first_sentence`, `majority`, `none_cited`, `no_decision`, `too_long`), "Withheld by the Checks" for any other; for a written summary that was shortened, "n Earlier Orders Left Out" |
        | Took | Seconds |

      - **Summaries Not Written:** the open `ai_summary` failures, with Case (linked as above), What, Reason, Attempts and
        Last Tried. Reason is words for the failure family: `timeout`, `unavailable`, `invalid_reply`, `error`, others
        "Could Not Be Written".
      - **Latest Precedent Notes:** When Asked, State, Orders Read (done of planned), Entries (written, withheld), Cut
        Short (the stop reason in words) and Took. There is no issue, no officer and no link (decision 28).
      - **Research Index: Chunks Not Yet Indexed:** Since, From (the case number linked to the case page, and "Order of
        ‹date›" or "Case Sheet"), State (Waiting, or Refused with the reason: `too_long` "Too Long for the Model",
        `rejected`, `protocol`) and Attempts. A filter switch chooses Waiting, Refused or All, default All. The heading
        figures are the snapshot's `waiting` and `failures_open`.
    - A list of a switched-off feature is not shown (decision 25).
27. **Reading and Refresh.**
    - One `TabToolbar` with the updated time and **Refresh**, which re-reads `GET /admin/data-health` and the four lists.
    - The snapshot polls every 120 s while visible (`POLL.months`, as today). The lists are read on open, on Refresh and
      with each poll; More keeps the rows already loaded.
    - A list answering 503 `search_timeout` shows "Not Known Right Now" with Try Again in its place. The rest of the tab
      stays.
28. **Precedent notes stay private** (owner, 23 Dec 2026: record only).
    - A precedent note has one reader, its officer (`precedent_notes.user_id`, schema). So the list shows only the
      version's own record: times, state, counts, stop reason and failure family.
    - It never shows the issue, the filters, the cases or orders read, the officer, or a link to the note.
    - This applies the existing rule; it is not a new one. The data-health block already gives these as counts.
29. **Visibility on the server for the summary and chunk lists.**
    - A row names a case only when the caller may see that case (`visibility.visible_case_condition`).
    - Rows of other cases are left out of the list and of its `total`. The heading figures from the snapshot stay
      system-wide.
    - When the two differ, one muted line says "Only cases you can open are listed." State-wide readers see every row.
    - The chunk list names, for an order chunk, the case of the reading the set was cut from (`first_reading_id` →
      `order_sections` → `orders.case_id`), and for a case sheet its case.
30. **The new tab and lists have no action.** Nothing starts, retries, rewrites or rebuilds; that stays the CLI's
    (runbooks 28, 32 and 33). No raw error text is sent: reasons are codes, worded in the portal.

### I. Records and rounds

31. **One cycle,** frontend and backend. There is no table, column, migration, setting or job. The only new court calls
    are the District Court console's Sends: one per click, by a person, behind the guards of decision 14d.
    - **Estimate.** The District Court console makes the cycle about one and a half times the size of the History-only
      design. The backend part grows from small (read-only cards and four lists) to medium: the second catalogue, eleven
      choosers, inputs, rules, reference tables, preview and Send generalised to a family, with their tests. The portal
      part grows a little, because the History modal gives way to the existing console.
    - If the build runs long, decisions 14 to 14h can be delivered as a second round of the same row without changing
      this design. Until then the District Court cards would open the console's History tab only.
32. **Additive API changes** (section API). No existing field changes meaning, except as follows:
    - `SystemHealthOut.groups` keeps the High Court groups only.
    - The overall line counts the District Court cards (decision 15).
    - The console routes accept `dc_` keys (decision 14).
    - The High Court `est_code` check refuses a District Court code (decision 14f).
33. **Every new or changed endpoint gets its `apidocs` entry**, and `docs/api/openapi.json`, the HTML and the Word copy are
    regenerated (`backend/tools/export_openapi.py`). The console routes' descriptions say "a court API of either family"
    and name the District Court window and `NAPIX_DC_SEARCH_FLOOR` for a `dc_` key. `x-aslms-court-call` stays on
    `POST …/test` only.
34. **The uicheck states,** at 375, 768, 1024 and 1280 px:
    - `/system/overview`, also with the switch off;
    - `/system/high-court`, also with `?api=cnr` and `?api=token&tab=token`;
    - `/system/district-court`:
      - with no District Court call, and with calls;
      - `?api=dc_case_type&tab=request` (filled from held masters);
      - `?api=dc_cnr&tab=request` (no held case: empty fields with the hint);
      - `?api=dc_case_number&tab=request` with an invalid typed value (the field errors);
      - `?api=dc_cnr&tab=response` after a scripted Send (signature "Does Not Match");
      - `?api=dc_cnr&tab=history`;
      - `?api=dc_cnr&tab=docs`;
    - `/system/services`, on each group, and with a check `down`;
    - `/system/calls`;
    - `/data/ai-search`: all on, all off, the lists empty, and a list timed out;
    - `/data/overview` without the three sections.

    The old `/system#calls` state is replaced by `/system/calls`.
35. **The layout signature test** (`layout-signature.json`) is updated for `TabItem.mark`, `PanelTabs` and the compact
    `Kpi`, and for nothing else. The console is the existing component.
36. **Wording.** Title Case labels through the label helper, and every server code shown through a label set
    (`labelFor`). The wording guards of both suites cover the new strings.
37. **Guides and runbook.** The decisions log entry is written by the scribe. The Software Documentation sections on
    System Health and Data Collection, and `docs/ASLMS_Process_Workflows.md` where it names `/system#…`, go to the next
    guides catch-up (row proposed by the scribe). That catch-up also names the District Court console. The runbook
    section on System Health (16 for the screen check, and the NAPIX section) gains one line: a District Court Send
    spends the District Court allowance and is refused below `NAPIX_DC_SEARCH_FLOOR`.

**Follow-up rows proposed** (scribe): the guides catch-up (decision 37) and `dc-status-codes` (Not covered). The earlier
proposal `dc-console` is withdrawn: the console is built here.

## Data
No table, column, constraint, index or reference code is added or changed, and **there is no migration**.
- The District Court console writes only to tables the High Court console writes today: `napix_call_log` (one row per
  attempt), `napix_responses` (a JSON answer) and `audit_log` (`napix.api_tested`, an action that exists; `after`
  gains the key `family`, which is JSON, not a column).
- It reads masters and cases already held: `states.dc_state_code`, `districts.dc_dist_code`, `courts` with
  `napix_family`, `est_code` and `dc_dist_code`, `case_types`, `cases`, `orders`, `case_hearings` and `documents`.
- No setting is added. The console uses `NAPIX_ENABLED`, `NAPIX_DC_STATE_CODE`, `NAPIX_DC_SEARCH_FLOOR`,
  `HEALTH_TEST_API_MIN_SECONDS`, `HEALTH_TEST_PER_USER_HOUR`, `HEALTH_TEST_TIMEOUT_SECONDS`, `HEALTH_RAW_MAX_BYTES`
  and `NAPIX_REQUEST_SLOTS`.

The new lists read existing indexes:
- `ix_case_summaries_created_at`;
- `source_failures`, by kind and open state, as `failure_rows` does;
- `ix_precedent_note_versions_created`;
- for the chunks, the embedding job's own anti-join (`research_embed`'s waiting query, `ix_research_chunks_embed_sha256`
  and `ix_research_embeddings_current`).

`schema.md` is not changed.

## Services
- **`services/system_health.py`**
  - **`ApiEntry`** gains `court` and `client_key`. **`DC_CATALOGUE`** holds the 11 entries of decision 14a, with
    `DC_GROUPS` (`masters`, `cases`, `searches`), `DC_BY_KEY`, `DC_PATHS` and `ALL_BY_KEY`. `entry(key)` resolves
    either family, and `target(entry, client, settings, values)` builds the client wrapper (decision 14a).
  - **`_figures`** reads `PATHS + DC_PATHS` in the same three grouped queries, under the report statement timeout.
  - **`napix_cards`** returns `dc_groups` and `dc_summary` beside `groups` and `summary`. Each group in both lists gains
    `working`, `total` and `status` (the worst known card status, `unknown` when none is known). `_test_states` is
    called once for the 28 keys.
  - **`api_detail(key)`** answers a `dc_` key like a High Court key: the card, `days`, `recent`, the chooser's
    `sample`, and `technical` (name, path, method and `input_fields` from `INPUTS`).
  - **`court_statuses`** returns `(hc, dc)`.
  - **`overall(court, services, dc=())`** caps `dc` like `court`, counts its `warn` in `attention`, and adds
    `dc_working` and `dc_total`.
- **`integration/napix/preview.py`**: `preview(..., court="hc")` builds a `NapixDistrictCourt` on the `CaptureClient`
  for `court="dc"` (decision 14b). Nothing else in the integration layer changes. `dc.py` is unchanged.
- **`services/napix_reference.py`**
  - `INPUTS` gains the 11 `dc_` entries (decision 14c). The new `InputSpec`s are `_DC_STATE`, `_DC_DIST` and `_DC_EST`;
    `_CINO`, the date, `case_type`, number and year specs are reused, with the District Court notes where they differ.
  - The decision 14g additions: `DOC_PAGES` (each entry with its document), `DC_GENERAL_LINKS`, `SPEC_CODES`, 625 in
    `NAPIX_MEANINGS`, the HTTP 400 row, `DC_OUTPUTS` and `DC_INVENTORY_SECTION`, and `PDF_APIS` with `dc_order`.
  - `doc_link`, `reference` and `outputs` read by family, and `reference` adds `family` and `family_note`.
- **`services/napix_samples.py`**
  - The 11 `dc_` choosers and existence checks (decision 14e) over `_dc_case()` (a live case whose court has
    `napix_family = 'dc'`).
  - The High Court case queries are narrowed to `napix_family = 'hc'`, and both order queries to
    `orders.source = 'napix'` (decision 14f).
  - `REASONS` gains the District Court reasons. The module docstring names `NAPIX_DC_STATE_CODE` as configuration.
- **`services/napix_inspect.py`**
  - `HeldMasters.est_codes(family)`, `state_codes(family)` (`high_courts.napix_state_code` or
    `states.dc_state_code`) and `dc_dist_codes()`.
  - `_check` gains the rules `dc_state_code`, `dc_dist_code` and `dc_est_code`. `est_code` reads the High Court
    family only (decision 14f).
  - `form()` takes defaults by family: a District Court form never takes `NAPIX_EST_CODE` or `NAPIX_STATE_CODE`, and
    takes `state_code` from `NAPIX_DC_STATE_CODE`.
  - `validate`, `preview_values`, `request_part` and `console` pass `entry.court` to `preview`. `console` adds `family`.
  - `latest_answer`, `last_send` and `stored_response` already read by `entry.path`, so they need no other change.
  - `postman_collection` names a District Court API "ASLMS NAPIX: District Court: ‹label›".
- **`services/napix_api_check.py`**
  - `guard` checks `ALL_BY_KEY` and keeps its order and the family window of decision 14d. `run` builds its target with
    `system_health.target` and adds `family` to the audit `after`.
  - `summarise_payload` and `held_facts` gain the District Court facts of decision 14h, with `DC_MASTER_KEYS` and
    `DC_SEARCH_KEYS`.
- **`api/routers/system_health.py`**: no new route. `test_api` passes the request's client to `run`, which wraps it per
  family. The other console routes already go through `entry()`.
- **`services/service_checks.py`**: `GROUPS: tuple[(key, label, keys)]` (decision 16), and `group_of(key)` (with `other`
  as the fallback). `Check.to_dict` adds `group`. `groups(checks)` returns the non-empty groups in order, each with
  `working`, `total` and `status`.
- **`services/ai_activity.py`** (new, read-only, never audited). Each function runs under `isolated(...)` with the
  readings' status timeout (`ORDER_SECTIONS_STATUS_TIMEOUT_SECONDS`, as the data-health blocks) and raises
  `ReadTimedOut` when cancelled.
  - `latest_summaries(session, user, limit, offset)`: `case_summaries` newest first (`created_at DESC, id DESC`),
    joined to cases under `visibility.visible_case_condition(session, user)` and to `orders` for the date. Items:
    `{id, created_at, subject, case: collect.brief(case), order_id, order_date, outcome, withheld_reason
    (checks->>'withheld' or null), shortened (checks->>'shortened' as int, 0 when absent), trigger, seconds
    (model_info->>'seconds'), prompt_version}`. Fetches `limit + 1` rows to give `next_offset`.
  - `summary_failures(session, user, limit, offset)`: open `source_failures` of kind `summaries.FAILURE_KIND`. The ref is
    parsed (`case:<uuid>` or `order:<uuid>`), the case resolved and filtered by visibility. Items: `{id, subject, case,
    order_id, order_date, family (error_family), attempts, first_seen, last_seen}`, plus `total` over the visible open
    rows. Never `error`.
  - `latest_precedent_versions(session, limit, offset)`: `precedent_note_versions` by `created_at DESC, id DESC`. Items:
    `{id, version, queued_at, started_at, finished_at, state, orders_planned, orders_done, entries: {state: n}
    (grouped from precedent_note_entries for the page's versions in one query), cut_short, stop_reason, error_family,
    duration_ms, retrieval_kind (retrieval->>'kind')}`. No `note_id`, issue, filters, candidates, user or case.
  - `unindexed_chunks(session, user, settings, state, limit, offset)`: current chunks with no current vector of the
    live key, by the embedding job's condition (one function shared with `research_embed`, extracted, not copied). With
    `state`:
    - `waiting`: no open `research_embed` failure;
    - `refused`: an open failure;
    - `all`: both.

    Newest first. The case is resolved as decision 29 says and filtered by visibility. Items: `{chunk_id, kind
    (order_body or case_sheet), created_at, case, order_id, order_date, state (waiting or refused), family, attempts}`.
    With no live model key (`readiness` not ready), every current chunk is waiting, as `counts` says.
- **The portal** (named for the developer):
  - `components/system/`: `SystemFrame`, `OverviewTab`, `HighCourtTab`, `DistrictCourtTab`, `ServicesTab`, `CallsTab`.
    The District Court tab opens the existing `ConsoleModal`; `DocsView` and the signature word read `family`, and the
    Send line names the allowance (decisions 14d and 14g).
  - `lib/systemHealth.ts`: `markOf(statuses)`, `tabLines(...)`, `groupDefault(groups, param)`, `allowanceLine(family)`
    and `signatureWord(verified, family)`, all pure and tested;
  - the kit: `TabItem.mark`, `PanelTabs` and `Kpi compact`;
  - `components/data/AiSearch.tsx` with the three compact cards (`ResearchIndexBody`, `SummariesBody` and
    `PrecedentBody` re-laid out, their figures unchanged) and the four list components;
  - `lib/routes.ts`: the tabs, `OLD_SYSTEM_REDIRECTS` and the Data Collection anchor redirects;
  - `lib/dataCollection.ts`: the `dc-` names in `COURT_SERVICES`.

## API
Every route below needs a signed-in session. Every time is in IST. Only `POST /admin/system-health/napix/{api}/test`
calls NAPIX (one call, either family) and writes (the call rows and one audit row). Every other route is a read, not
audited, except the full answer's `napix.response_viewed` as today.

**Changed (additive)**
- **`GET /admin/system-health`**, `Permission.ADMIN_SERVICE_HEALTH`.
  - `SystemHealthOut` gains:
    - `dc_groups: list[ApiGroupOut]`: three groups, 11 `ApiCardOut` with keys `dc_<k>`, each with its real `test` and
      `last_test`;
    - `dc_summary: CourtSummaryOut`.
  - `ApiGroupOut` gains `working: int`, `total: int` and `status: HealthStatus`.
  - `groups` and `summary` keep the 17 High Court cards.
- **The console routes accept `dc_<k>` keys**, with the same responses, errors and permission
  (`Permission.ADMIN_SERVICE_HEALTH`; the full answer also needs `Permission.CASES_VIEW_ALL`). A key in neither
  catalogue answers 404 `not_found`.
  - **`GET /admin/system-health/napix/{api}`** answers `ApiDetailOut`. `technical` gains `family: "hc" | "dc"`.
  - **`GET …/napix/{api}/console`** answers `ConsoleOut`, which gains `family: "hc" | "dc"`.
  - **`POST …/napix/{api}/preview`** and **`POST …/napix/{api}/postman`**: `{values}` in, the request out, no call;
    422 `invalid_input` names each bad field.
  - **`GET …/napix/{api}/response?source=send|latest`**: the stored answer. 403 `forbidden` without `cases.view_all`;
    404 `no_response`; 413 `too_large`.
  - **`GET …/napix/{api}/reference`** answers `ReferenceOut`, which gains `family: "hc" | "dc"` and
    `family_note: str | null`.
  - **`POST …/napix/{api}/test`** (Send): `ConsoleValuesIn` or no body; `ApiTestOut`. Refusals before any call:
    404 `not_found`; 409 `napix_off`, `no_sample`, `sample_hidden`, `test_running`, `user_test_running`;
    422 `invalid_input`; 429 `test_too_soon`, `test_limit`, `napix_budget` (the API's family window and floor);
    503 `napix_busy`. The court's own failure is a 200 with `ok: false`.
- **`GET /admin/system-health/services`**, `Permission.ADMIN_SERVICE_HEALTH`.
  - `ServiceCheckOut` gains `group: str`.
  - `ServicesOut` gains `groups: list[ServiceGroupOut{key, label, working, total, status}]`.
  - `OverallCountsOut` gains `dc_working: int` and `dc_total: int`.
  - `overall.status`, `sentence_key` and `attention` now count the District Court cards, capped at `warn`.

**New.** All four are under the `/admin` router of `napix_admin.py` with its `health_reader`:
`require_any(Permission.REPORTS_STATE, Permission.ADMIN_NAPIX_REFETCH, Permission.ADMIN_MASTERS_SYNC)`. None calls
NAPIX, none writes, none is audited.
- **Parameters:** `limit` 1–50 (default 20) and `offset` 0–1000. A value outside these bounds answers 422.
- **Errors:** a read cancelled by the readings' timeout answers 503 `search_timeout` (row 191's code); 403 `forbidden`
  without a reader function.
- **Response type:** `AiCaseBriefOut` reuses `CaseBriefOut` (`id`, `ref_no`, `cnr`, `case_no_text`).

| Method and path | Response | Visibility |
|---|---|---|
| `GET /admin/data-health/ai/summaries` | `AiSummaryListOut {items: [AiSummaryRowOut], next_offset: int \| null}` | Rows of cases the caller may see |
| `GET /admin/data-health/ai/summary-failures` | `AiSummaryFailureListOut {total: int, items: [...], next_offset}` | Rows of cases the caller may see; `total` likewise |
| `GET /admin/data-health/ai/precedent-versions` | `PrecedentVersionListOut {items: [...], next_offset}` | No case, user or text in any row (decision 28) |
| `GET /admin/data-health/ai/research-unindexed?state=all\|waiting\|refused` | `UnindexedChunkListOut {items: [...], next_offset}` | Rows of cases the caller may see; a bad `state` answers 422 |

## Jobs
None.

## Tests
**Backend (database tests unless marked unit)**

*District Court cards*
- `test_dc_cards_read_dc_rows_only`: call-log rows on `dc-cnr-api/cnr` and `hc-cnr-api/cnr` give `dc_cnr` and `cnr`
  their own figures. `overview/overview` stays on the High Court card.
- `test_dc_catalogue_matches_dc_client` (unit): the 11 `DC_CATALOGUE` paths and methods equal `dc.API`'s, every key
  starts `dc_`, no key is in `BY_KEY`, and `entry()` resolves both families.
- `test_dc_card_status_rules`: a District Court card follows decision 4's rules (down, warn, ok, unknown), from scripted
  rows. An HTTP 400 with the encrypted 628 counts as answered.
- `test_dc_detail_history`: `GET /napix/dc_cnr` gives `days`, `recent` (who in words, never a name), the chooser's
  sample and `technical.family` `dc`.
- `test_group_counts_and_status`: `ApiGroupOut.working`, `total` and `status`, for both families.
- `test_overall_counts_dc_capped`: a Failing District Court card makes `overall.status` `warn`, not `down`, and is
  counted in `attention`, `dc_working` and `dc_total`.

*District Court console*
- `test_dc_inputs_match_preview` (unit): for each `dc_` key, the `INPUTS` names and order equal the parameters of the
  preview of `dc.py`. No network is opened.
- `test_dc_preview_request` (unit): the URL is the base URL plus the `dc.API` path. Current Status is POST with the
  method note. The plain string is as notes §10.3 gives it (for example
  `est_code=ASKM01|case_type=44|reg_no=49|reg_year=2023`).
- `test_dc_doc_pages_headings` (unit, skipped when the pinned PDF is absent, as the High Court test is): each
  `DOC_PAGES` heading of a `dc_` key and each `DC_GENERAL_LINKS` heading is on its page of the eCourts specification.
- `test_dc_outputs_equal_inventory` (unit): `DC_OUTPUTS` equals the paths and types of
  `docs/specs/napix_dc_field_inventory.md`, and holds no example value.
- `test_dc_spec_codes_and_meanings` (unit): `SPEC_CODES` per decision 14g. 625 has a meaning, and
  `http_meaning(400)` is the District Court status row.
- `test_dc_samples`:
  - each chooser picks only District Court data;
  - with no District Court case, the six case and search choosers give `NoSample` with their reason, and the form's
    fields are empty with the hint;
  - the masters choosers fill from `states`, `districts` and `courts`;
  - a District Court form never holds `NAPIX_EST_CODE` or `NAPIX_STATE_CODE`.
- `test_dc_form_hides_case_values`: a District Court sample of a case the caller cannot see leaves the CNR or number
  empty with the hint. `public_values` and the audit `sample` carry no hidden value.
- `test_dc_validation`:
  - `dc_est_code` refuses a High Court code and an unknown code, with the message that lists none;
  - `dc_dist_code` and `dc_state_code` accept only held codes;
  - `case_type` must be held for the typed establishment;
  - one CNR only on Case Status.
- `test_family_held_data` (decision 14f):
  - the High Court `est_code` check refuses `ASKM01` and lists GAHC01 to GAHC04 only;
  - the High Court CNR chooser never picks a District Court case;
  - neither order chooser picks an uploaded order.
- `test_dc_send_one_call_logged_and_audited` (scripted gateway):
  - one Send of `dc_case_type` makes one gateway call on `dc-casetype-master-api/casetypeMaster`;
  - it writes one `napix_call_log` row with the caller's `user_id` and its `rate_limit_remaining`, read into the `dc`
    window while the `hc` window is unchanged;
  - it writes one `napix_responses` row and one `audit_log` row `napix.api_tested` with `api` `dc_case_type`,
    `family` `dc` and `params`;
  - it writes no case, master, case-type, master-run or queue row.
- `test_dc_send_guards`: each refusal makes no gateway call and writes nothing:
  - `napix_off` with the High Court's text;
  - `napix_budget` when the District Court window is below `NAPIX_DC_SEARCH_FLOOR` while the High Court window is
    full, and a High Court Send allowed while the District Court window is low;
  - `test_too_soon` per key;
  - `test_limit` counting both families;
  - `user_test_running` when the same person has a High Court test in flight;
  - `test_running`;
  - `invalid_input`.
- `test_dc_send_court_status_400`: a scripted HTTP 400 with the encrypted 628 gives `ok: false`, `answered: true` and
  the reason "no record found for this input". The call row and the audit row are written.
- `test_dc_send_order_pdf`: the PDF is hashed and dropped. The summary gives size and pages, and "Same as the stored
  copy" with a held order. No `napix_responses` row is written.
- `test_dc_console_reference`: `ConsoleOut.family` and `ReferenceOut.family` are `dc`, with `family_note`. The doc is
  `ecourts_spec` at the decision 14g page. The Postman name carries "District Court".
- `test_dc_last_send_hides_values`: another person's typed District Court CNR reads `‹not shown›` to a viewer without
  `cases.view_all`, as for the High Court.

*Services and AI lists*
- `test_service_groups_cover_labels` (unit): every `LABELS` key is in `GROUPS`, and an unknown key goes to `other`.
- `test_services_groups_answer`: `groups` in order with counts and worst status. AI Services is absent when the three AI
  checks are off, and present with only the switched-on ones otherwise.
- `test_latest_summaries_visible_only`: a department reader sees its visible cases' summaries only. A State-wide reader
  sees all. Withheld reason, `shortened` and `next_offset` are right.
- `test_summary_failures_no_error_text`: items carry `family`, never `error`. Refs `case:` and `order:` are resolved, and
  `total` counts visible rows only.
- `test_precedent_versions_private`: the response has no `note_id`, `issue`, `user`, `filters`, `candidates`, case or
  order field (the schema's keys are asserted). Entries are counted by state.
- `test_unindexed_chunks_states`: waiting, refused (with `too_long`) and all. A retired chunk is never listed. The
  order chunk's case comes from its first reading. Rows are filtered by visibility.
- `test_ai_lists_need_health_reader`: 403 without `reports.state`, `admin.napix_refetch` or `admin.masters_sync`.
- `test_ai_lists_timeout_503`: a cancelled read answers 503 `search_timeout`.
- `test_ai_lists_never_audited`: no `audit_log` row after the four reads.

*Whole suite*
- The apidocs gap test and the `before_gate` test pass with the four new operations and the changed console routes.
- The court-call call-graph test still finds the same seven court-call operations. If the walk names a new reacher (the
  console's District Court target), it joins the reviewed list with this design as its reason.
- The existing High Court console tests pass unchanged, except where decision 14f narrows a sample or a check.

**Frontend (vitest)**
- `systemHealth.test.ts`:
  - `markOf` (down→danger, warn→warning, unknown and ok→none);
  - `tabLines` for each tab's wording, including "No District Court Calls in the Last 7 Days" and the "and n More" cut;
  - `groupDefault` (the address first, then danger, then warning, then first);
  - `allowanceLine` (the District Court for `dc` and for the Connection Check, the High Court otherwise);
  - `signatureWord` with `dc`.
- `system.test.tsx`:
  - five tabs, with Court Calls only with `showsCourtCalls`;
  - the redirects of `/system`, `#court`, `#services`, `#calls` (also without the Court Calls function),
    `?api=cnr&tab=request` and `?api=dc_cnr&tab=request`;
  - each tab's mark from fixtures, with the hidden label text;
  - Check Again re-reads the four sources (five with the call log open) and is busy while any is in flight;
  - the Connection Check card's District Court allowance line;
  - the services' inner tabs with counts and marks, arrow keys and `?group=`;
  - the console still works through `PanelTabs`.
- `console.test.tsx`:
  - a District Court card opens the console at `?api=dc_cnr&tab=request` on the District Court tab, with Send;
  - an empty field shows its hint, and Send stays possible once every value is typed;
  - one Send posts once to `/napix/dc_cnr/test` and refreshes the summary;
  - the allowance line names the District Court;
  - the signature reads "Does Not Match (Expected for the District Court APIs)";
  - the Documentation tab opens `ecourts_spec` at the API's page;
  - closing returns to `/system/district-court`.
- `dataCollection` tests:
  - District Court paths named in the call log.
- `data.test.tsx` and `collection.test.tsx`:
  - the AI and Search tab is shown to health readers only;
  - Overview no longer has the three sections;
  - the anchor redirects;
  - each card on, off (one line, no tiles, no lists) and timed out ("Not Known Right Now");
  - the tiles' values, and the bar inside the card;
  - the four lists, including the summary case link to the AI Summary tab, an order summary's link to Orders,
    withheld reason words, no link or issue in the precedent list, the chunk state filter, More and the 503 Try Again.
- Kit:
  - `Tabs` with `mark` (dot plus hidden text);
  - `PanelTabs` keyboard and ARIA;
  - `Kpi compact`;
  - the layout signature updated (decision 35).
- Existing research, summaries and precedent tests that render the sections are pointed at the new tab, with the same
  assertions on figures.

## Verification
1. `ruff check` clean and `pytest -q` green, with the new tests above. Then `npm run lint`, `npm test` and
   `npm run build` in `frontend/`.
2. `backend/tools/export_openapi.py`: `docs/api/openapi.json` shows the four new operations, the additive fields and
   the console routes' District Court wording, and the HTML and Word copies are regenerated.
3. On the dev stack after the deploy (rebuild `api` and `web` from `main`, then recreate `api worker worker2 scheduler
   web ai-writer` with `--no-deps --force-recreate` and the court-data switch on; check the web build ID), `curl` with
   a super administrator's session, reads only:
   - `GET /admin/system-health`: 4 `groups` with 17 cards and 3 `dc_groups` with 11 cards. The masters cards
     (`dc_state`, `dc_district`, `dc_court_complex`, `dc_case_type`) show calls from the weekly sync, and the case and
     search cards show No Recent Calls while no District Court case is held.
   - `GET /admin/system-health/napix/dc_case_type`: `recent` rows.
   - `GET /admin/system-health/napix/dc_case_type/console`: `family` `dc`, `est_code` filled from a held
     establishment, the URL on `dc-casetype-master-api/casetypeMaster`.
   - `GET /admin/system-health/napix/dc_cnr/console`: the CNR field empty with the hint.
   - `GET /admin/system-health/services`: 4 `groups` covering 13 checks on the dev stack (AI on), and `dc_total` 11.
   - The four AI lists answer within the readings' timeout:
     - `research-unindexed?state=refused` lists the 58 `too_long` chunks of row 277, if still open, or the current
       count;
     - `summaries` shows the 8 summaries of prompt version 4 (row 330);
     - `precedent-versions` gives versions or an empty list, with no issue field.
4. **The integrator's live check of District Court Sends** on the real stack after the deploy. It makes at most 4
   District Court calls, one at a time, from the console in the browser or `POST …/test` with a super administrator's
   session. Before and after, record the count of `napix_call_log` rows on `dc-%` paths, the `dc` window's remaining
   and the High Court window's remaining.
   1. `dc_state` with no input: `ok`, 36 rows, "ASLMS holds" 1.
   2. `dc_case_type` with the filled establishment: `ok`, the rows equal to "ASLMS holds" for it.
   3. `dc_case_number` with the values of the 6 Dec live sample (`ASKM01`, type 44, 49, 2023, from
      `docs/specs/samples/dc/dc_case_number_ASKM01_44_49_2023_2026-12-06.json`): `ok`, 1 row, CNR `ASKM010024792023`.
      Typed values, so `edited` is true.
   4. A second Send of `dc_case_number` within 60 s: 429 `test_too_soon`, and no new call row.

   Expected:
   - 3 new `dc-…` rows in `napix_call_log` with the integrator's `user_id`;
   - the District Court window down by 3, and no High Court window reading moved by these Sends;
   - 3 `audit_log` rows `napix.api_tested` with `family` `dc`;
   - no new row in `cases`, `courts`, `case_types` or `master_sync_runs`.

   The results go into the design note's Verification after deploy.
5. The integrator's uicheck run on a private network (runbook section 16), with the states of decision 34 at four
   widths: 0 findings.
6. **The owner's browser check** at 375, 768, 1024 and 1280 px:
   - `/system` opens Overview, with five figures and a line per tab;
   - an old `/system#services` link opens ASLMS Services;
   - the High Court tab looks as today, with group counts;
   - the District Court tab shows 11 cards. A card opens its console with Request, Response, History and
     Documentation. A masters card is filled, and a case card is empty with its hint;
   - the services' inner tabs open on a marked group when one needs attention;
   - Check Again refreshes the marks;
   - `/data/ai-search` shows three cards side by side at 1280, two at 768 and 1024, and stacked at 375, with the lists
     below. An old `/data/overview#ai-summaries` link lands there.

## Open questions
None. The owner approved the design and answered the four flagged choices on 23 Dec 2026 (see "Owner decisions" in
Context): no inner tabs for the court groups (decision 11), the Connection Check card on High Court APIs (decision 12),
the District Court console with Send in this row (decisions 14 to 14h), and the precedent notes list with each
version's own record only (decision 28).

## Deviations

Choices the developer made where the design was silent (developer, 23 Dec 2026):

1. **625 `INVALID_DIST_CODE` has no name in the client yet.** The reference table names it from the eCourts
   specification (decision 14g), but `NAPIX_STATUS` in the client does not. The test that keeps the two equal leaves
   625 out until the follow-up row `dc-status-codes`.
2. **District Court API labels.** The server's labels stay in sentence case, as for the High Court catalogue. The
   portal shows its own Title Case names from `T.system.apis` (the `dc_` keys), as it does for the High Court cards.
3. **`napix_api_check.run()` keeps its `hc` parameter,** now `NapixHighCourt | None`. The target client is chosen by
   family through `system_health.target`. Callers and tests did not change.
4. **The held-case samples need a case-type code.** The sample and inspect queries for a case search need a held
   case-type code and, for the District Court, the case's establishment code. A case without them is not offered as a
   sample.
5. **"Check Again"** is the button's name on every tab (decision 21). The old screen called it "Check Services Again".
6. **The console footer's allowance line** ("District Court allowance" or "High Court allowance") is plain text next
   to Send. It is not in Send's `aria-describedby`, which keeps Send's reason as the only description, as today.
7. **The layout signature** (decision 35) also changed for the new class names in `system.module.css` and
   `data.module.css` (the service cards, the group headings, the AI and Search grid and lists), not only for
   `TabItem.mark`, `PanelTabs` and the compact `Kpi`.
8. **The three Data Collection `*Section` wrappers are removed.** Overview no longer shows them, and AI and Search
   builds its cards from the same `*Body` parts with a `details` prop. The parts' header comments still name the old
   Overview sections.
9. **Unread banners on AI and Search.** A block gets its own "could not be read" banner only when the server answered
   it as `null`. A block that is present with `timed_out` parts shows "Not Known Right Now" in place of those figures,
   as decision 27 has it.
10. **"Only cases you can open are listed."** appears only under Summaries Not Written. It is the one list with a
    `total`, so it is the one place where the count could differ from a system-wide figure.
11. **uicheck states left out:** the console with a typed invalid value (`?api=dc_case_number&tab=request`) and the
    response after a scripted Send (`?api=dc_cnr&tab=response`). Both need a typed input or a POST, and the screen
    check never types into the console or sends. Both are covered by `console.test.tsx`. The states added are
    `system-on`, the High Court and District Court console states, the four service groups and the "check down"
    opening, `/system/calls`, and `ai-all-on`, `ai-all-off`, `ai-lists-empty` and `ai-list-timeout`. The research,
    summaries and precedent states moved to `/data/ai-search` and click Show Details where their figures are inside it.
    `/system` is in the screen check's redirect map as leading to `/system/overview`.

Fix round after the screen check and the review (developer, 24 Dec 2026):

12. **The compact tiles wrap to fewer in a row** (decision 25 said one row of three). The integrator's screen check
    found the figure ("1,23,456") broken over two lines in every state and at every width: a card in the three- or
    two-column grid is about 270 to 320 px wide inside, too narrow for three tiles with a 20 px figure. The compact
    figure now never wraps, and the tile row is a size query on the card (`ai-card`): one tile a row in a narrow card,
    two from 15.5rem of card width with the third across both, three from 27rem. The cards' own grid is unchanged (3
    columns from 900 px of content width, 2 from 560 px, 1 below). Nothing is hidden and the screen check's rules are
    unchanged.
13. **Try Again on AI and Search is the normal size.** Its banners stand alone, outside a row, so on a phone an `sm`
    button is too small to press (the `size` rule, followups-oct 14); the three `ErrorBanner`s there pass
    `retrySize="md"`.
14. **Check Again and `GET /admin/napix/health`** (decision 21: re-read for Court Calls readers on every tab). The
    code re-read it only while the Court Calls tab was open, and the portal's 30-second stale time could then show an
    older answer when that tab was opened just after. Check Again now invalidates it for a Court Calls reader on every
    tab: it is read at once where it is shown (the Court Calls tab) and read afresh when Court Calls is next opened,
    with no request on the other tabs, where nothing shows it. The e-mail figures (`GET /admin/data-health`), which
    the tab marks and Overview use, are re-read on every tab as before.
15. **District Court sample checks are driven from the court ids** (review advisory 1). The planner took the
    `court_id IN (SELECT id FROM courts WHERE napix_family = 'dc')` subquery as matching nearly every case (206 of the
    211 courts are District Courts) and scanned every order and hearing while no District Court case is held. The
    District Court checks and choosers now read the District Court court ids first and pass them as values, so the
    cases are read through `ix_cases_court_id`. Read-only `EXPLAIN ANALYZE` on the dev database (24 Dec 2026, 88,125
    cases, 414,292 orders, 496,204 hearings, no District Court case), the six District Court checks run by every
    System Health read and console open:

    | Check | Before | After |
    |---|---|---|
    | `dc_cnr` | 73.1 ms | 0.08 ms |
    | `dc_current_status` | 54.4 ms | 0.07 ms |
    | `dc_show_business` | 386.0 ms | 0.11 ms |
    | `dc_order` | 460.0 ms | 0.08 ms |
    | `dc_case_number` | 54.9 ms | 0.08 ms |
    | `dc_filing_number` | 52.9 ms | 0.08 ms |
    | Total | about 1,081 ms | under 1 ms (plus six reads of the 206 court ids) |

    The High Court checks keep the subquery; they stop at the first row.
16. **A District Court call on the Access Token card** (review advisory 2) is named from either catalogue through
    `system_health.path_label`, with "(District Court)" after the label, since both families have a "Case details by
    CNR".
