# Design: Similar cases and AI summaries in the portal (similar-and-summaries, round 2)

```
slug: similar-and-summaries-portal
status: approved
author: architect
date: 2026-12-15
approved_by: owner on 2026-12-15 (as written, with the five recommendations)
```

## Context
Backlog row 284, round 2 of row 252 `similar-and-summaries`. The parent note `docs/design/similar-and-summaries.md`
(approved by the owner on 26 Nov 2026) lists the round-2 screens in decision 3 as six bullets only. The developer
refused to build from those bullets because they give no layouts, states, wording, tests or Verification. This note
supplies them, as `docs/design/research-index-portal.md` (row 275) did for row 251. It changes no business rule of the
parent note.

**What the row asks for (parent decision 3, exactly):**
- the case page's Summary and Similar Cases tabs;
- the AI summary block under "What the Order Says" on the Orders tab;
- Find Cases Like This and Ask About These Cases on the Assistant's All Court Orders tab;
- the versions history;
- the Data Collection section;
- uicheck at 375, 768, 1024 and 1280 px.

**What round 1 built and deployed.** Row 252 was merged on 5 Dec 2026 as `6e7468f` and has been live since 6 Dec
2026. Read in the code on 15 Dec 2026, in `backend/aslms/api/routers/summaries.py`, `api/routers/assistant.py`,
`api/schemas.py`, `services/summaries.py`, `services/similar_cases.py` and `services/cited_writing.py`.
- **Similar Cases.**
  - `GET /cases/{ref}/similar` returns `SimilarCasesOut {state: ready | off | building | no_vector, items}`. Each
    `SimilarCaseOut` has `case_id`, `case_no`, `year`, `case_type`, `category`, `status`, `disposal_date`,
    `disposal_nature`, `outcome`, `outcome_against_state`, `similarity`, `matched_on: passage | case_details`,
    `passage`, `can_open` and `ref_no` (only when `can_open`). It never carries an office, owner, custody, stage,
    recommendation or next hearing.
  - `passage` is `SimilarPassageOut {order_id, order_date, form, part, page, excerpt, citation}`. `citation` holds
    row 251's fields (`reading_id`, `paragraphs`, `src`, `pdf_sha256`, `text_sha256`, …).
  - `GET /cases/{ref}/similar/{case_id}/passage` returns `AssistantPassageOut {order_id, document_id, page,
    page_count, page_text, highlights: [{start, end, kind: passage | quote, exact}], text_changed}`. It answers 404
    `not_found` unless the case is in the focus case's current list and its passage has `src`.
  - Both routes need the case read guard (`cases.view_scope` or `cases.view_all`, then the case page's rule) **and**
    `assistant.use`. They are not audited.
- **Find Cases Like This.**
  - `POST /assistant/similar-cases` (`assistant.use`) takes `SimilarSearchIn {description (10 to 2,000 characters),
    filters?}` and returns `SimilarSearchOut {items (SimilarCaseOut with similarity null), retrieval: {kind: hybrid |
    words_only, reason, lists, fused}, search_id}`.
  - Refusals:
    - 422 `bad_question`: the length, or "too broad";
    - 429 `assistant_limit` with `retry_after`: it counts in the hourly question limit (the parent note's "429
      `too_many_questions`" was built as `assistant_limit`, the Assistant's existing code);
    - 400 `bad_filter`, `filters_unavailable`;
    - 503 `similar_unavailable`.
  - It is audited `assistant.similar_searched`, keeping the description's digest, never its words. `search_id` is that
    audit row's id.
- **The `cases` filter.** `AssistantFiltersIn.cases` takes at most 10 case ids, on All Court Orders only:
  - 400 `filters_not_allowed` elsewhere;
  - 400 `bad_filter` above 10, or for an unknown or merged case.

  `AssistantFiltersOut.cases` returns them on each question message as id strings.
- **The court-record view** `GET /assistant/court-orders/{order_id}` and `/file` take the anchors `similar_of=<focus
  case ref>` or `search=<search_id>` beside `message` (and row 253's `precedent_version`). Each opening is audited
  `assistant.court_order_opened`.
- **Summaries.** `GET /cases/{ref}/summary` and `GET /cases/{ref}/orders/{order_id}/summary` return `SummaryOut`:
  - `state`: `none`, `writing`, `current`, `refreshing`, `out_of_date`, `withheld` or `paused`;
  - `label`: "AI Summary: Check Against the Orders", or "… the Order";
  - `summary: SummaryVersionOut | null`;
  - `versions`: n;
  - `request: {state: waiting | running | done | failed, created_at, message} | null`. `message` is the server's
    "The summary could not be written. ASLMS will try again." for `failed`.
- **`SummaryVersionOut`** has these fields:
  - `id`, `version`, `written_at`, `model`, `outcome: written | withheld` and `trigger` (a string: `claimed`,
    `new_order`, `source_changed`, `requested` or `rewrite`);
  - `parts: [{key, heading, items: [{text, labels, refs: [{label, page, src, exact}]}]}]`. The headings come from the
    server: "What the Case Is About", "What the Court Has Ordered", "Where It Stands", "Directions to the State"; or
    "What the Court Decided", "Main Reasons", "Directions to the State";
  - `removed_note`: the server's line "[Removed by ASLMS: n sentences whose quotes, dates, numbers, case numbers,
    names or outcomes were not found in the orders they cite.]";
  - `withheld_text`: "No summary supported by the orders could be written. Open the orders to read them.";
  - `citations`: per label `{label, kind: case_details | court_order, order_id, reading_id, document_id, order_date,
    form, part, paragraphs, page, page_to, src, …, text_changed}`;
  - `orders_given`, `orders_total`, `left_out: [{order_id, order_date, reason}]`.
- **The other summary routes:**
  - `POST …/summary/request` returns the same body. It answers 409 `summaries_off` when switched off and 429
    `too_many_requests` with `retry_after` (20 an hour per person). It is audited `summary.requested` only when a
    request row is made.
  - `GET …/summary/versions` returns `items: [{id, version, written_at, outcome, trigger, model, prompt_version,
    orders_given, orders_total, checks, current}]`, newest first.
  - `GET …/summary/versions/{id}` returns one version in full.
  - `GET …/summary/versions/{id}/sources/{label}/passage?ref=n` returns `AssistantPassageOut`. `ref` is the
    sentence's 0-based position among the version's items in part order (parent deviation 8).
  - An interim order answers 404 `not_summarised`.
  - The order routes add the "What the Order Says" rule (`documents.view` and the order's PDF openable).
- **`GET /assistant/status`** gains `summaries: {state: off | ready | unavailable}` and `similar: {state: off |
  building | ready}`.
- **`GET /admin/data-health`** gains `summaries: SummariesHealthOut` with these fields:
  - `enabled`;
  - `claimed_current`, `claimed_out_of_date`, `claimed_none`;
  - `requests_waiting`;
  - `written_24h`, `withheld_24h`;
  - `median_seconds`;
  - `failures_open`;
  - `last_heartbeat`;
  - `last_run {started_at, finished_at, status, counters}`;
  - `table_size`;
  - `timed_out ⊂ {queue, recent, size}`.

  The `research_index` block gains `case_vectors: {current, live_key, coverage}`, and `timed_out` may name
  `case_vectors`.
- **System Health** draws the `ai_writer` check ("Summary Writer") from the server's list. No portal change is needed.
- **Round 1's frontend changes** were only the generated `openapi.json`, `schema.d.ts`, `enumCodes.json`,
  `enumLabels.ts` (ten entries under `NOT_SHOWN` with "round 2" reasons) and the audit action names in `messages.ts`.

**What is switched on today (live stack).**
- `ASSISTANT_MODE=ollama` and `RESEARCH_INDEX_ENABLED=true`, so Similar Cases and Find Cases Like This work as soon
  as case vectors exist.
- Whether `aslms research-index run --case-vectors` was run after the 6 Dec deploy is not recorded in the decisions
  log. Verification 3 checks it.
- `SUMMARIES_ENABLED` is **off** by the owner's choice until these screens exist. Every summary read answers
  `paused` with no version, and every request answers 409 `summaries_off`. `ai-writer` runs idle.

**The screens it extends:**
- the case page (`components/case/CaseFrame.tsx`, `CASE_TABS` in `lib/routes.ts`);
- the Orders tab's "What the Order Says" (`components/case/OrderSays.tsx`, `Orders.tsx`);
- the Assistant page (`components/assistant/Assistant.tsx`, `ResearchFilters.tsx`, `lib/research.ts`,
  `lib/assistant.ts`);
- the passage view (`PassageView.tsx`) and the court-record view (`CourtOrderView.tsx`);
- Data Collection → Overview (`components/data/Overview.tsx`, `ResearchIndexSection.tsx`);
- Problems and Fixes' Recorded Problems.

**Not covered** (stated so nobody widens it):
- any change to how a summary is written, checked, queued or refreshed, or to how similar cases are found (row 252);
- the seven review advisories and the judged recipe check (row 300);
- the runbook section for `ai-writer` and the summaries (row 308);
- precedent notes in the portal (row 285; this note leaves room for its button, decision 16);
- Copy to Note for a summary (parent, "Not covered");
- a Write Again button (parent decision 18: at temperature 0 it would write the same text);
- turning `SUMMARIES_ENABLED` on. That is the owner's step; Verification 6 lists what it needs;
- the two Word guides (a follow-up row, as row 276 was for row 275);
- any NAPIX call, and anything sent to a model beyond what round 1 already sends. These screens only draw what the
  server returns. The one text a person types, the Find Cases Like This description, goes to the local embedding model
  exactly as round 1 built it.

## Decisions

### A. Scope

1. **Frontend only: no endpoint, field, table, migration, setting, job or `Permission` is added.**
   - Every screen below is built from the round-1 API as it is on `main`.
   - Two places where round 1 gives less than a screen could use are settled in the portal and flagged for the owner,
     not invented on the server:
     - **(a) Find Cases Like This has no passage route.** There is no `…/passage` for a search result. The result
       list shows the server's `excerpt` (at most 600 characters, court text) with "Order Dated …, Page n", and opens
       the order at that page. It does not show the highlighted page (decision 17).
       - *Alternative:* a read-only route `GET /assistant/similar-cases/{search_id}/cases/{case_id}/passage` anchored
         on the caller's own audit row, as the court-record view already is. It would be a server change for a
         second view of text the excerpt already shows.
     - **(b) The `cases` filter is stored as ids only.** After a reload, a question asked about chosen cases shows "10
       Chosen Cases", not their numbers, unless the numbers are still held in the browser tab (decision 20).
       - *Alternative:* returning case numbers with `AssistantFiltersOut.cases` (a server change).
   - *Alternative:* adding both server routes now (rejected: the owner asked for frontend-first, and both screens work
     without them).

2. **Who sees what. The portal mirrors the server's guards and never widens them.**
   - The **AI Summary** and **Similar Cases** tabs show to a login for whom `showsAssistant(me)` holds: `assistant.use`
     and `me.assistant_mode` not `off`. That is the Assistant tab's own rule. The case page is already the case read
     guard.
     - No `GET /assistant/status` call is made on the case page. Reading it can start the model loading, and every case
       page would trigger it.
     - Each tab reads its own state from its own route.
   - **The order summary block** shows under "What the Order Says" by the same `showsAssistant(me)` rule:
     - only for a reading whose `form` is `judgment` or `final`;
     - "What the Order Says" itself is only served to a caller who may open the PDF, so the block inherits that rule.
   - **Find Cases Like This** shows on All Court Orders when `status.similar.state` is `ready` or `building`
     (decision 15). Ask About These Cases follows the filters' own rule: `filtersServed(status, "research")`.
   - **The AI Summaries section on Data Collection** shows to `HEALTH_READERS` only, the guard of
     `GET /admin/data-health`, as the Research Index section does.
   - The server enforces every one of these again. A 403 or 404 from a route is drawn as "not available to you", never
     as an empty result.

### B. The AI Summary tab

3. **A tab of its own, "AI Summary", the second tab, after Overview.**
   - `CASE_TABS` gains `{key: "summary", label: "AI Summary", count: null, more: false}` after Overview. The route is
     `/cases/[ref]/summary`.
   - **"AI Summary", not "Summary":**
     - the case header is already the region "Case Summary" (`T.case.summary`), and two "Summary" names would read
       alike to a screen reader;
     - the tab's name then says at once that the text is written by AI.
   - **Second place:** an officer opening a case reads what it is about first.
   - Tabs that do not fit still move into More (portal-screen-fixes-work, decision 16), so the order costs nothing on a
     phone.
   - *Alternatives:*
     - the summary on Overview (rejected: Overview is the facts, and AI text beside the court's facts blurs the label
       the owner asked for);
     - under More (rejected: the owner asked for summaries of every claimed case so they are read).

4. **Opening the tab is the "first open" of the owner's rule: the portal asks for the summary itself.**
   - The tab reads `GET /cases/{ref}/summary`.
   - Then, **once per visit to the tab**, it sends `POST /cases/{ref}/summary/request` when all of these hold:
     - `state` is `none`, `out_of_date`, `refreshing` or `writing`;
     - `request` is null, or it is not `waiting` or `running`;
     - the last request did not end `failed` after the current version (decision 6 says why).
   - This is parent decision 24, "a request is a POST the portal sends when a person opens a Summary that is none, out
     of date or refreshing". It also includes `writing` without a request (a claimed case not yet written). Parent
     decision 19 puts a person's opened Summary first: "the person is waiting, so it goes first".
   - `paused`, `current` and `withheld` never send it.
   - The POST's answer replaces the GET's data, because it returns the same body.
   - **While `state` is `writing` or `refreshing`,** the tab reads the GET again every 15 s, only while the page is
     visible (`refetchIntervalInBackground: false`). It stops once the state settles.
   - Nothing else polls.

5. **The tab's layout:**
   - **The AI label strip, always first.**
     - It holds a `Badge` "AI" (info tone) and the server's `label` in bold: "AI Summary: Check Against the Orders".
     - Under it, the fixed line: "Written by the local model from the court's orders and case details only. Each
       sentence names its source; check them against the orders."
     - The strip uses the notice ground of the navy and cream palette. It is not a warning: it labels, it does not
       alarm.
   - **The facts line (muted):**
     - "Written {date and time} · From {orders_given} of {orders_total} Orders · Model {model}".
     - `model` is in mono (for example `qwen3.5:4b`).
     - When `orders_given < orders_total`, a disclosure "Orders Not Read for This Summary ({n})" lists each `left_out`
       entry: the date (`formatDate`, or "Date Not Known") and the reason in words. The reasons are in
       `T.summaries.leftOut`:
       - `procedural_left_out`: "A procedural order, left out to fit the rest";
       - `did_not_fit`: "Did not fit in what the model can read at once";
       - `no_text`: "No text could be read from the order";
       - `text_changed`: "Its text changed and has not been read again yet".
   - **The parts.**
     - Each part in the order the API gives, under its server heading as an `h3`.
     - Its items are a list, each item a `li` with its text.
     - The `[S#]` markers are drawn as citation buttons (decision 7). They are never left in the text as brackets.
   - **The removal block,** when `removed_note` is set.
     - It is the Assistant's `.removed` block of row 275 decision 16, with the title "ASLMS Removed {n} Sentence(s)".
       `n` is read from the server's line by its exact form.
     - The server's line follows as written, then the fixed line "These checks cannot catch a wrong reading of
       correctly quoted text: check the sources."
     - **Why the server's line as written:** `SummaryVersionOut` carries no per-reason counts. The version list's
       `checks` does, but reading a second route for a reason breakdown is not worth it.
   - **The head row.**
     - "Versions ({versions})" (secondary) opens the history (decision 8). It shows only when `versions > 1`.
     - There is no other button. Copy to Note and Write Again are out of scope.
   - **The tab has no primary.** The case page's one primary stays the header's workflow action.

6. **Every state in words.** These live in `T.summaries.states`. The state is never printed as its code.

   | `state` | What the tab shows |
   |---|---|
   | `current` | the label strip, the facts line, the parts, the removal block if any |
   | `refreshing` | a warning `Badge` "Out of Date, Refreshing" in the strip, the line "A new order has arrived or an order's text has changed since this summary was written. ASLMS is writing a new version; until it appears, this one may miss the latest order.", then the old version as for `current` |
   | `out_of_date` | the badge "Out of Date" and the line "An order has arrived or changed since this summary was written." (seen only when the request could not be made, for example over the hourly limit; the request's error says why), then the old version |
   | `writing` | the label strip without a facts line, an info `Notice` "ASLMS is writing this case's summary. It appears here when it is ready; you can leave this page and come back.", and three `Loading` lines |
   | `none` | the same as `writing` while the request is being sent; if the request fails, the error and the line "No summary has been written for this case yet." |
   | `withheld` | the label strip, the server's `withheld_text`, and a link "Open the Orders Tab" to `/cases/{ref}/orders` |
   | `paused`, a version held | the strip with a neutral `Badge` "Switched Off", the line "AI summaries are switched off. This is the last summary written; it is not brought up to date while they are off.", then the version |
   | `paused`, no version | an `EmptyState` titled "AI Summaries Are Switched Off": "When the administrator switches them on, ASLMS writes a summary of each claimed case from its court orders, and of any other case the first time it is opened here." |

   - **`request.state = failed`:** a warning `Notice` with the server's `request.message`. It is shown above whatever the
     state draws.
     - The tab does not send a new request on later visits, so a failing subject does not use the person's hourly
       requests. The writer's own retries carry on (parent decision 22).
     - A request made after a newer version starts the rule afresh.
   - **Errors of the request:**
     - 429 `too_many_requests`: "You have asked for the most summaries allowed in an hour. Try again in {wait}." (with
       `retry_after`).
     - 409 `summaries_off`: refetch the GET, which then shows `paused`.

     They go in a new `SUMMARY_ERRORS` map. The tab keeps whatever version it holds.
   - **Errors of the GET:**
     - a 404 is "no such case", which the case page already handles;
     - any other error is an `ErrorBanner` with Try Again.

7. **Citations: a button for each source, with a passage dialog.**
   - **The markers.** Each item's text is cut by `markers()` from `lib/assistant.ts`. Each `[S#]` becomes a small ghost
     citation button after the words it closes. Its words:
     - **a court order:** "{order date}, Page {page}". The page is the item's own `refs` entry for that label, else the
       citation's `page`. For the order summary, whose sources are one order's passages, it is "Page {page}" alone.
     - **`case_details` (S1):** "Case Details".
     - A marker whose label has no citation shows as plain muted text "[S#]". The server removes such markers, so this
       is a guard, not a path.
   - **Accessible name:** "Source {label}: {words}", plus ", Text Has Changed" when the citation's `text_changed` is
     true. The button also carries the warning dot of row 275's `TextChangedNote`.
   - **Case Details** opens nothing. It is a link to `/cases/{ref}/details`, the court facts the summary was given.
   - **A court-order button opens the Source dialog** (the kit `Dialog`):
     - **Title:** "Source {label}: Order Dated {date}".
     - **A `KvList`:**
       - Kind: Judgment, Final Order or Interim Order, from `form` through `T.assistant.filters.forms`;
       - Part: `part` through `T.os.parts`;
       - Paragraphs: "{first} to {last}" from `paragraphs`;
       - Pages: "{page} to {page_to}", or "{page}".
     - **The passage view.** `GET …/summary/versions/{id}/sources/{label}/passage?ref={n}` is drawn by `PassageView`.
       - `n` is the item's position among all items of the version, in the order the API lists `parts` and their
         `items`.
       - It is fetched once per version, label and `n`.
       - It is the generalised `CitedPassage` (decision 22), headed "The Passage This Sentence Cites".
     - **`text_changed`:** the "Text Has Changed" note in place of the page, as row 275 decision 15 has it.
     - **A 404:** the line "The passage cannot be shown for this source." (an interim order's source carries no `src`).
     - **The dialog's primary is "Open the Order":** the case's own file route at the page
       (`fileUrl(ref, order_id, "inline")#page={page}`) in a new tab.
       - It shows only with `documents.view`, the Orders tab's own rule. The file route checks again.
       - Without `documents.view` there is no open link, and the page text above is the court text.
   - **Not audited**, as the server has it: a read of court-derived text.

8. **The versions history.**
   - "Versions ({n})" opens the kit `Modal` titled "Versions of This AI Summary".
   - **The data** is `GET /cases/{ref}/summary/versions`, read when the modal opens.
   - **The modal holds a `DataTable`** with the caption "Versions":

     | column | value |
     |---|---|
     | Version (primary) | "Version {version}", with a success `Badge` "Current" when `current` |
     | Written | `formatDateTime(written_at)` |
     | Why Written | `trigger` in words (`T.summaries.triggers`): `claimed` "First Written", `new_order` "New Order", `source_changed` "Order Text Changed", `requested` "Asked For", `rewrite` "Rewritten by the Administrator" |
     | Orders Read | "{orders_given} of {orders_total}" |
     | Sentences Removed | the sum of `checks.removed`, or "None"; a neutral `Badge` "Withheld" when `outcome` is `withheld` |
     | Model | `model` in mono |
     |   | a ghost "Read" button |

   - **Why `claimed` reads "First Written":** round 1 records `claimed` for any first version written without a request,
     claimed or not (row 300, advisory 5). "First Written" is true in both cases. If row 300 changes the trigger, the
     words change with it.
   - **Read** closes the modal and opens that version in the tab, through the address `?version={id}` (shareable and
     reload-safe):
     - the tab reads `GET …/summary/versions/{id}`;
     - above the version, a neutral `Notice`: "You are reading version {n} of {total}, written {date}. It is not the
       current summary.";
     - beside it, the secondary link "Back to the Current Summary", which drops `version`;
     - its citations open their passages against that version's id;
     - an unknown `version` (404) shows "This version is not part of this case's summary." with the same link.
   - On a phone the table stacks as cards, as every `DataTable` does.
   - *Alternative:* the old version drawn inside the modal (rejected: the case page's own layout and citation dialog are
     the right place to read it, and the address keeps it).

### C. The AI summary under "What the Order Says"

9. **One block under the rule-read facts, for a judgment or a final order.**
   - **Where:** inside `OrderSaysView`, after the facts list (`dl`) and before the body text. This is "under the
     rule-extracted facts of row 250", as the owner placed it.
   - **When the block reads:** when the "What the Order Says" disclosure is opened. The disclosure already loads lazily,
     so `GET /cases/{ref}/orders/{order_id}/summary` is read only then.
   - **The block:**
     - the label strip as decision 5, with the server's `label` "AI Summary: Check Against the Order";
     - the facts line "Written {date and time} · Model {model}";
     - the parts under their server headings as `h4`;
     - the citations as decision 7 ("Page {page}" buttons);
     - the removal block;
     - "Versions ({n})" when `n > 1`.
   - **The order summary's versions** open in the same `Modal` with the same table, and **Read** shows that version
     **inside the modal** under the table, not on the Orders tab: the Orders tab is a paged list, and the address belongs
     to the list.
   - **`404 not_summarised`** (an order read again as interim): no block at all.
   - **States** (the order words in `T.summaries.orderStates`):
     - `current`, `refreshing`, `out_of_date`, `withheld` and failed requests as decision 6, with "this order" in place
       of "this case";
     - `writing`: "ASLMS is writing a short summary of this order." with one `Loading` line;
     - **`paused` with no version: nothing.** A block saying "switched off" under every judgment is noise while the
       Summary tab already says it once;
     - `paused` with a version: the version with the "Switched Off" badge.

10. **The order block asks only when nobody else will.**
    - It sends `POST …/orders/{order_id}/summary/request` once per opening of the disclosure, only when:
      - `state` is `none` or `out_of_date`;
      - no request is open;
      - the last request did not end `failed`.
    - **It does not send one for `writing` or `refreshing`.** Those orders are already in the writer's queue: the
      judgments and final orders of claimed cases (open question 2 (a) of the parent).
    - The person did not open the disclosure to wait for an AI summary. Each request counts in the person's 20 an
      hour, which an officer paging through judgments would otherwise use up.
    - This is narrower than the Summary tab (decision 4) on purpose, and flagged for the owner.
    - *Alternative:* the same rule as the Summary tab (rejected: above).

### D. The Similar Cases tab

11. **A tab under More, after Linked Cases.**
    - `CASE_TABS` gains `{key: "similar", label: "Similar Cases", count: null, more: true}` after `links`. The route is
      `/cases/[ref]/similar`.
    - **Beside Linked Cases** because both list other cases. The two lists never overlap: round 1 leaves out every linked
      case.
    - **Under More** because it is research, not the day's work.
    - *Alternative:* a main tab (rejected: the main row already moves tabs into More at narrower widths).

12. **What the tab shows** (words in `T.similar`):
    - **A heading line:**
      - `ListCount` "{n} Cases" and the line "Other cases whose orders and case details read most like this one's.
        Found by meaning, not by any record of who handles them.";
      - the secondary button "Ask About Similar Cases" (decision 14);
      - no primary.
    - **A `DataTable`** with the caption "Similar Cases", in the server's order (closest first). There is no sort and no
      search box: ten rows in a fixed order.

      | column | value |
      |---|---|
      | Case (primary) | `case_no` in `.cno`, or "{case_type} of {year}" when the number is null. A link to `/cases/{ref_no}` when `can_open`; plain text with a neutral `Badge` "Court Record Only" otherwise. Under it, muted: `case_type` · `category` |
      | Status | `status` through `T.inbox.statuses`; for a disposed case "Disposed {formatDate(disposal_date)}" with `disposal_nature` muted under it |
      | Outcome | `outcome` through `T.os.outcomes` (the labels of What the Order Says), with "(Read by Rule)" muted; a warning `Badge` "Against the State (Read by Rule)" when `outcome_against_state`; "—" for a pending case |
      | Closeness | `similarity` to two decimals, right-aligned, with the column hint "1.00 would be the same text. The list is ordered by it." |
      | Matching Passage | for `matched_on = passage`: "Order Dated {date} · {part in words} · Page {page}", the `excerpt` clamped to three lines, and a ghost "Show the Passage" button; for `case_details`: the muted line "Matched on Case Details" |

    - **On a phone** the table stacks as cards. The excerpt keeps its three-line clamp, and "Show the Passage" opens the
      whole page.
    - **No office, owner, custody, stage, recommendation or next hearing of another case appears.** The API carries none,
      and the table must not add any from another query.
    - **No `HearingDate` and no `OfficeName`,** for the same reason.

13. **The passage dialog and opening a similar case's order.**
    - **"Show the Passage"** opens the kit `Dialog` titled "Matching Passage: {case number}". It holds:
      - the `KvList` of decision 7 from `passage` (Kind, Part, Page);
      - the passage view from `GET /cases/{ref}/similar/{case_id}/passage`, headed "The Matching Passage", with the same
        404 and "Text Has Changed" handling.
    - **The dialog's primary opens the order:**
      - **`can_open` and `documents.view`:** "Open the Order", the case's own file route at the page,
        `fileUrl(ref_no, order_id, "inline")#page={page}`, in a new tab. Beside it, the secondary link "Open the Case".
      - **Otherwise:** "View the Court Record", the court-record view
        `/assistant/orders/{order_id}?similar_of={focus ref}` in the same tab (decision 18).
      - This is the Assistant's own `sourceLink` rule: a case the reader may open by its normal route, any other by the
        court-record view.
    - **States of the tab:**

      | `state` | shown |
      |---|---|
      | `off` | `EmptyState` "Similar Cases Are Not Available": "They need the meaning search, which is switched off." |
      | `building` | info `Notice`: "Similar Cases are still being prepared. Try again later." |
      | `no_vector` | `EmptyState` "Nothing to Compare Yet": "ASLMS has no court text of this case to compare: its case details or orders have not been read yet. Similar cases appear once they are." |
      | `ready`, no items | `EmptyState` "No Similar Cases Found" |
      | `ready` | the table |

      An error shows `ErrorBanner` with Try Again.

14. **Ask About Similar Cases.**
    - The secondary button shows when `state` is `ready` and there are items.
    - It goes to `/assistant?tab=court-orders&cases={id,id,…}` with the items' `case_id`s, at most 10 in the list's
      order. `SIMILAR_CASES_TOP` is 10 today; if it is raised, the first 10 are sent.
    - **The focus case is not included.** The owner's words are "Ask About Similar Cases", and 10 is the filter's
      server cap.
    - Before going, it writes the cases' numbers to the browser tab's store (decision 20) so the chips can name them.
    - The All Court Orders tab then opens a **new conversation** (decision 19).

### E. Find Cases Like This and Ask About These Cases

15. **A "Find Cases Like This" button on All Court Orders, in a research tools row.**
    - **The row:** above the composer, today's row holding "Search Filters" becomes the tab's research tools row
      (the existing filters row in `assistant.module.css`, made to wrap). It holds:
      - "Search Filters ({n})", as row 275 has it;
      - the secondary "Find Cases Like This".
      - Row 285 adds "Write a Precedent Note" to the same row. The row wraps on phones.
    - **When the button shows:**
      - when `status.similar.state` is `ready`;
      - or when it is `building`, with the hint "Similar cases are still being prepared; results may miss some cases."
        under the row. The server then searches by the order passages alone (list (b) of parent decision 8), so the
        search still works;
      - never for `off`, on any other tab, or on the case tab.
    - The page keeps its one primary, Ask.

16. **The Find Cases Like This dialog** (the kit `Modal`, titled "Find Cases Like This"):
    - **The description:**
      - a `TextArea` "Describe the Issue" (10 to 2,000 characters), with a live count "{n} of 2,000";
      - the hint "Describe it in the court's terms, for example the post, the scheme or the act. Do not paste notes or
        internal remarks." The words go to the local search model only. ASLMS records that you searched, not your
        words (the audit digest);
      - the line "Counts as one of your questions this hour ({left} left)." from `questionsLeft(status)`, shown when
        the status gives a limit.
    - **The filters.** When the tab's Search Filters are set, they apply and show as read-only chips (`components/filters/FilterChips.tsx`, without remove buttons) under the
      line "The Search Filters of this tab apply."
      - A `cases` filter in view is **not** sent with a search. Finding cases like a description within ten chosen cases
        is not what the officer means. The line says "Chosen cases are not used to find new ones." when it is set.
    - **"Find Cases"** is the dialog's primary until there are results. It is disabled under 10 characters or while
      sending. It sends `POST /assistant/similar-cases {description, filters}`, with `filters` built by `filtersBody`
      without `cases`.
    - **The results:**
      - `ListCount` "{n} Cases" and the same `DataTable` as decision 12, without the Closeness column (the server
        gives none);
      - the Matching Passage cell shows the excerpt **unclamped**: there is no passage route for a search result
        (decision 1 (a));
      - when `retrieval.kind` is `words_only`, the hint "Found by words only this time: the meaning search did not
        answer in time.", as row 275 decision 5;
      - no results: `EmptyState` "No Similar Cases Found" with "Try other words, or fewer filters.".
    - **Opening from the results:**
      - **`can_open`:** the case link opens `/cases/{ref_no}` in a **new tab**, and "Open the Order" (with
        `documents.view`) opens the PDF at its page in a new tab;
      - **otherwise:** "View the Court Record" opens `/assistant/orders/{order_id}?search={search_id}` in a new tab;
      - new tabs keep the dialog and its results where they are.
    - **Once there are results,** "Ask About These Cases" becomes the dialog's primary (decision 17), and "Search Again"
      the secondary.
      - Search Again keeps the description and shows the earlier results under the kit's updating state while the new
        search runs (row 286).
    - **The last results stay** while the page is open, so reopening the dialog shows them under "Your Last Search".
      They are not kept across a reload: the server keeps no copy to read back.
    - **Errors** (a new `SIMILAR_ERRORS` map; the description stays in the box):
      - `bad_question`: "The description could not be searched. Write 10 to 2,000 characters with specific words, such
        as the post, the scheme or the act.";
      - `assistant_limit`: the Assistant's existing sentence;
      - `similar_unavailable`: "Find Cases Like This is not available right now: the meaning search is switched off."
        The status is then read again, so the button hides;
      - `filters_unavailable` and `bad_filter`: the Assistant's existing sentences.

17. **Ask About These Cases.**
    - It sets the tab's `cases` filter to the results' `case_id`s (at most 10, in order), writes their numbers to the
      tab's store, closes the dialog, and opens a new conversation (decision 19).
    - The tab's other filters stay as they were. The officer sees them all as chips.

### F. The chosen cases on All Court Orders

18. **The court-record view takes the two new anchors.**
    - `/assistant/orders/[orderId]` reads `similar_of` and `search` from the address beside `m`.
    - It passes the one present to `GET /assistant/court-orders/{id}` and to the file links (`?similar_of=…` or
      `?search=…`), exactly one anchor at a time, in the order `m`, `search`, `similar_of`.
    - The "not cited" `EmptyState` shows when none is present or the API answers 404.
    - **"The Cited Passage" card shows only with `m` and `s`,** as today. A view opened from Similar Cases or Find Cases
      Like This shows no passage card: the person has just read the passage in the dialog, and the passage route needs
      the similar case's id, which the address does not carry.
    - The view's notice, facts and primary "Open the Order" are unchanged. The API audits each opening.

19. **The `cases` filter in the address and the thread.**
    - **`FILTER_PARAMS` gains `cases`:** comma-separated case ids, read only on `tab=court-orders`.
      - Values that are not UUIDs are dropped. More than 10 keeps the first 10. Duplicates count once.
      - On My Cases the parameter is dropped, because the server refuses `cases` there (`filters_not_allowed`).
      - Changing tab drops it, as every filter (row 275 decision 8).
    - **Arriving with `cases` in the address** (from decision 14 or 17) opens a new conversation (`picked = null`), so
      questions about the chosen cases do not run on in an older thread. The conversation list still offers the older
      ones.
    - **`filtersBody` sends `cases`** when set. `filtersCount` counts it as one field.
    - **It has no field in the Search Filters panel.** It is set only by decisions 14 and 17. It shows as one chip,
      "{n} Chosen Cases", removable with its ×, and Clear All clears it.
      - The chip's popover lists the case numbers, read from the store when present.
      - The chip line adds "Asking about these cases only."
    - **Example chips** while the thread is empty and `cases` is set (`A.suggested.cases`):
      - "What did the court decide in these cases, and why?"
      - "Which of these cases were decided against the State?"
      - "What directions were given to the State in these cases?"
    - **Each question's chips** (row 275 decision 9) show "{n} Chosen Cases" for a stored `filters.cases`, with the
      numbers when the store still holds them.
    - **The refusals:** `bad_filter` with a `cases` filter (a case merged since) reads "One of the chosen cases is no
      longer in ASLMS as it was. Remove the chosen cases and find them again." Other filter refusals are unchanged.
    - **The hidden-filters notice** of row 275 decision 8 covers `cases` too: it is one of `FILTER_PARAMS`.

20. **The case numbers of chosen cases are kept in the browser tab only.**
    - A `sessionStorage` key `aslms:chosen-cases` holds a map of case id to `{case_no, year}`, at most 200 entries,
      oldest dropped. It is written by decisions 14 and 17 and read by the chips.
    - These are court-public numbers the officer has just seen. Nothing else is stored, and nothing leaves the
      browser.
    - Without an entry (another tab or device, or after the browser closes), the chips say "{n} Chosen Cases" with no
      list.
    - *Alternative:* the server returning the numbers (decision 1 (b)).

### G. Data Collection

21. **An "AI Summaries" section on the Overview tab, after Research Index,** with the anchor `#ai-summaries`.
    - **Who sees it:** `HEALTH_READERS`, as the Research Index section (row 275 decision 18).
    - **The data:** the `summaries` block of the one `["data-health"]` query the Research Index section and Recorded
      Problems already share.
    - **Polling and refresh:** it polls with that query (`POLL.months`, 120 s), and the section's own Refresh button
      reads it again.
    - **`summaries: null`:** "The AI summaries status could not be read." with Try Again.
    - **What it shows** (words in `T.dc.summaries`; statistics only, and no button starts, rewrites or stops writing:
      that is `aslms summaries`, row 308's runbook section):
      - **Status line:**
        - "AI Summaries", a `Badge` On (success) or Off (neutral) from `enabled`;
        - "Summary Writer", "Last Seen {relative time}" from `last_heartbeat` against the snapshot's `as_of`. The badge
          is ok under 2 minutes, warn under 10 and down after that (the System Health thresholds of parent decision
          27), or "Not Seen" when null.
      - **When `enabled` is false:**
        - the line "AI summaries are switched off: nothing is written, and stored summaries stay readable. The counts
          below are what would be written when they are switched on.";
        - the claimed-case counts as below;
        - no writer badge.
      - **Claimed cases:**
        - the kit `ProgressBar` "Claimed Cases With a Current Summary": `claimed_current` done, `claimed_out_of_date`
          active and `claimed_none` waiting, over their sum;
        - the text "{current} current · {out_of_date} out of date · {none} not yet written";
        - a `KvList` with Requests Waiting (`requests_waiting`).
      - **Last 24 hours:** a `KvList` with:
        - Written (`written_24h`);
        - Withheld (`withheld_24h`);
        - Median Time per Summary: `median_seconds` as "{n} s", or "None Written".
      - **Not written:**
        - "{n} summaries could not be written", linking to `/data/problems#failed`, when `failures_open > 0`. Recorded
          Problems names the kind `ai_summary` "AI Summary Writing" (a new `recordedKinds` entry);
        - otherwise "None failed.".
      - **Last run:** the writer's latest 15-minute `job_runs` row. Its time and status in words, then "{written}
        written, {withheld} withheld, {yielded} gave way to a question, {failed} failed" from `counters`. "Not Yet"
        when there is none.
      - **Space:** `table_size` by `formatBytes`.
      - **`timed_out`** (`queue`, `recent`, `size`): the affected figures say "Not Known Right Now", never 0, with the
        muted line "Some counts took too long to read and are left out; press Refresh to try again." (row 264's rule).
    - **The Research Index section gains one line under its chunks:** "Cases Ready for Similar Cases: {current}
      ({coverage as a whole percent})" from `case_vectors`.
      - It says "Not Known Right Now" when `timed_out` names `case_vectors`.
      - It says "None Yet" when `current` is 0. On the live stack that means the case vectors were not built
        (Verification 3).
    - **System Health: no change.** The `ai_writer` check arrives with its own label when summaries are on.

### H. Shared pieces, labels and checks

22. **Components** (frontend only):
    - **`components/summaries/`:**
      - `SummaryBlock.tsx`: the label strip, facts line, parts with citation buttons, removal block and states, used by
        the tab and the order block;
      - `SummaryTab.tsx`;
      - `OrderSummary.tsx`;
      - `SummaryVersions.tsx`: the modal and table;
      - `SummarySource.tsx`: the citation dialog.
    - **`components/similar/`:**
      - `SimilarTable.tsx`, used by the tab and the dialog;
      - `SimilarTab.tsx`;
      - `SimilarPassage.tsx`;
      - `FindCasesDialog.tsx`.
    - **`lib/summaries.ts`** (pure):
      - the request rule of decisions 4 and 10;
      - the poll rule;
      - the marker words;
      - the item index `n` of decision 7;
      - the removal count read from the line.
    - **`lib/chosenCases.ts`:** the store of decision 20.
    - **`PassageView.tsx`:** `CitedPassage` becomes `PassageFrom({url, queryKey, heading, card, orderId})`.
      `CitedPassage` stays as the Assistant's wrapper over it, so row 275's screens are unchanged.
    - **`lib/api/types.ts`** gains the aliases:
      - `AiSummary` (`SummaryOut`);
      - `AiSummaryVersion`;
      - `AiSummaryVersionBrief`;
      - `SimilarCases`;
      - `SimilarCase`;
      - `SimilarSearch`;
      - `SummariesHealth`.

      `CaseSummary` is already the inbox's alias.
    - **New routes:** `app/(portal)/cases/[ref]/summary/page.tsx` and `…/similar/page.tsx`.

23. **Label registry** (`enumLabels.ts`).
    - **Moved to `LABELLED`:** `SummaryTrigger` (`T.summaries.triggers`, decision 8).
    - **Kept in `NOT_SHOWN`,** with the "round 2" wording replaced by the real reason:
      - `SummaryOut.state` and `SummaryRequestStateOut.state` choose the sentences of decision 6;
      - `SimilarCasesOut.state` chooses decision 13's notice;
      - `SimilarCaseOut.matched_on` chooses the "Matched on Case Details" line;
      - `SimilarRetrievalOut.kind` chooses the words-only hint;
      - `AssistantSimilarStateOut.state` and `AssistantSummariesStateOut.state` choose whether the button and the
        section show;
      - `SummaryVersionOut.outcome` and `SummaryVersionBriefOut.outcome` choose the withheld words and badge;
      - `SummariesHealthOut.timed_out`;
      - `AiRequestKind`, `AiRequestState`, `SummaryOutcome`, `SummarySubject`.
    - **`left_out` reasons** are strings in the API, mapped in `T.summaries.leftOut`. An unknown reason shows through the
      Title Case helper, never as a raw code.
    - **New text** follows the Title Case rule for labels and sentences for lines. The wording guards, the source-scan
      guard and the empty-state guard run as they are. Any sentence-cased chip or note is declared in
      `SENTENCE_EXCEPTIONS`, as row 275 did.

24. **The kit's rules hold:**
    - one primary per page: the case page's workflow action, Ask on the Assistant page, and each dialog's own;
    - every list is a `DataTable` that stacks as cards;
    - dates through `formatDate` and `formatDateTime`, which never break;
    - counts with plurals through the count helper;
    - no upper-case labels;
    - motion with its reduced-motion fallback (the dialogs and the disclosure use the kit's);
    - the toast for nothing here: no action of these screens changes a record, so none needs a confirmation.
    - The layout signature `frontend/src/components/ui/layout-signature.json` is regenerated for the new rules in
      `summaries.module.css` and `similar.module.css`.

25. **uicheck at 375, 768, 1024 and 1280 px:** seventeen new routes and states, with fixtures typed against
    `schema.d.ts` in a new `frontend/e2e/fixtures/summaries.ts`, chosen by `variant` (row 275 deviation 3):
    1. `/cases/{ref}/summary (current)`: four parts, citations to three orders and Case Details, one "Text Has Changed"
       citation, a removal block, two orders left out, Versions (3);
    2. `/cases/{ref}/summary (out of date, refreshing)`;
    3. `/cases/{ref}/summary (writing)`;
    4. `/cases/{ref}/summary (switched off, none)`: the live state today;
    5. `/cases/{ref}/summary (switched off, version held)`;
    6. `/cases/{ref}/summary (withheld)`, with a failed request's notice;
    7. `/cases/{ref}/summary (source dialog with passage)`: a pinpointed paragraph highlighted;
    8. `/cases/{ref}/summary (versions open)`;
    9. `/cases/{ref}/summary?version=… (older version)`;
    10. `/cases/{ref}/orders (AI summary under What the Order Says)`: the disclosure opened on a judgment;
    11. `/cases/{ref}/similar (ready)`: openable and court-record-only rows, an Against the State badge, a Matched on
        Case Details row;
    12. `/cases/{ref}/similar (passage dialog)`;
    13. `/cases/{ref}/similar (nothing to compare)`: `no_vector`;
    14. `/assistant?tab=court-orders (find cases like this results)`: the dialog with results and the words-only hint;
    15. `/assistant?tab=court-orders&cases=… (asking about chosen cases)`: the chip with its list, the example chips, a
        question's chips;
    16. `/assistant/orders/{id}?similar_of=… (court record from similar cases)`;
    17. `/data/overview#ai-summaries (ai summaries)` and `(switched off, counts timed out)` as one state with two
        variants. The Research Index section's new line shows in both.

    The existing kinds apply:
    - `overlap`, `text-overrun`, `tight-gap`, `split-group`, `card-row`, `date-wrap`, `caption-inset` and
      `broken-word`;
    - `primary`: one per page, and one in each open dialog.

    The excerpt's three-line clamp and the passage `ScrollBox` wrap their text, so they raise no `inner-scroll`
    finding.

26. **Documents** (the scribe):
    - **`docs/ASLMS_Process_Workflows.md`,** in the owner's plain words:
      - how an officer reads a case's AI summary and checks a sentence against its order;
      - what "Out of Date, Refreshing" and "Switched Off" mean;
      - how to find similar cases and ask about them.
    - **The decisions log:** an entry.
    - **The Word guides:** a follow-up row for chapter 6 and the user chapters, after deploy, as row 276 was for row 275.

## Data
No table, column, index, reference code or migration. The schema documents are unchanged.

## Services
No backend service changes. One backend unit test is added (Tests) to fix the item-index rule that the portal relies on
(decision 7). It changes no code.

Frontend modules are listed in decision 22.

## API
None added or changed. The screens read these round-1 routes as they are on `main`:

| Method and path | Function (`Permission`) | Used by |
|---|---|---|
| `GET /cases/{ref}/summary`, `POST …/summary/request`, `GET …/summary/versions`, `GET …/summary/versions/{id}`, `GET …/summary/versions/{id}/sources/{label}/passage?ref=` | case read guard (`cases.view_scope` or `cases.view_all`) and `assistant.use` | AI Summary tab (decisions 4 to 8) |
| the same five under `/cases/{ref}/orders/{order_id}/summary` | case read guard, `documents.view` and `assistant.use` | the order block (decisions 9 and 10) |
| `GET /cases/{ref}/similar`, `GET /cases/{ref}/similar/{case_id}/passage` | case read guard and `assistant.use` | Similar Cases tab (decisions 12 to 14) |
| `POST /assistant/similar-cases` | `assistant.use` | Find Cases Like This (decision 16) |
| `POST /assistant/ask` with `filters.cases` | `assistant.use` | Ask About These Cases (decisions 17 and 19) |
| `GET /assistant/court-orders/{id}` and `/file` with `similar_of` or `search` | `assistant.use` | the court-record view (decision 18) |
| `GET /assistant/status` (`similar.state`) | `assistant.use` | the button of decision 15 |
| `GET /admin/data-health` (`summaries`, `research_index.case_vectors`) | `reports.state`, `admin.napix_refetch` or `admin.masters_sync` | Data Collection (decision 21) |
| `GET /cases/{ref}/orders/{order_id}/file` | `documents.view` (unchanged) | "Open the Order" (decisions 7 and 13) |

`npm run gen:api` leaves no diff. The API reference (`docs/api/`) is unchanged.

## Jobs
None.

## Tests

**Backend (unit, no code change):**
- `test_summary_passage_ref_is_item_index_in_parts_order`: for a version with two parts of two items each, the
  passage route's `ref=3` pinpoints the fourth item of `SummaryVersionOut.parts` in the order the API returns them
  (decision 7). This fixes the rule the portal relies on.

**Frontend (Vitest):**
- `summary tab shown by the assistant rule`:
  - AI Summary and Similar Cases tabs with `assistant.use` and a mode not `off`;
  - none without `assistant.use` or with mode `off`;
  - AI Summary second, Similar Cases under More after Linked Cases.
- `summary request rule` (`lib/summaries.ts`, table-driven):
  - POST for `none`, `out_of_date`, `refreshing` and `writing` with no open request;
  - none for `paused`, `current` and `withheld`;
  - none with a `waiting` or `running` request;
  - none after a `failed` request newer than the version;
  - once per visit.
- `order block request rule`: POST only for `none` and `out_of_date`; never for `writing` or `refreshing`.
- `summary polling`: polls every 15 s for `writing` and `refreshing`, stops on `current`, and does not poll in the
  background.
- `summary states in words`: each row of decision 6's table, including both `paused` cases and the failed-request
  notice; the state code is never printed.
- `summary request errors`: 429 with `retry_after` in words; 409 refetches to `paused` and keeps the version.
- `label strip`: the server's `label` is always shown first; the AI badge and the fixed line.
- `markers become citation buttons`:
  - the words for a court order ("{date}, Page {page}" from the item's own ref, else the citation's page) and for the
    order summary ("Page {page}");
  - Case Details as a link to the Details tab;
  - an unknown label as muted text;
  - the accessible name with Text Has Changed.
- `item index`: `n` counts items across parts in API order (shared table with the backend unit test).
- `source dialog`:
  - the facts list;
  - the passage fetched once with `ref=n`;
  - the Text Has Changed note in place of the page;
  - the 404 line;
  - Open the Order only with `documents.view`, at `#page=`.
- `removal block`: the count read from the server's exact line; text that only resembles the line is left alone; the
  fixed limit line.
- `left out`: the disclosure only when fewer orders were given; the reasons in words; an unknown reason through Title
  Case.
- `versions`:
  - the modal's table and the trigger words, with `claimed` read as First Written;
  - Read sets `?version=`;
  - the older-version notice and Back to the Current Summary;
  - a 404 version's line;
  - order versions read inside the modal.
- `order block`:
  - only for `judgment` and `final` readings, after the facts and before the body;
  - nothing on `not_summarised`;
  - nothing for `paused` without a version.
- `similar table`:
  - the columns;
  - the case link only when `can_open` with `ref_no`, and the Court Record Only badge otherwise;
  - outcome words and the Against the State badge;
  - Closeness to two decimals;
  - the excerpt clamp;
  - Matched on Case Details;
  - no office, owner or hearing column in any variant.
- `similar states`: `off`, `building`, `no_vector`, empty `ready`, an error with Try Again.
- `similar passage dialog`: the route; Open the Order and Open the Case for an openable case with `documents.view`;
  View the Court Record with `similar_of` otherwise.
- `ask about similar cases`:
  - the address holds at most 10 ids in order, never the focus case;
  - the store is written;
  - a new conversation opens.
- `find button`: shown for `ready` and for `building` (with its hint); hidden for `off`, on My Cases, My Work and the
  case tab.
- `find dialog`:
  - the 10-character minimum and the count;
  - the filters in view sent without `cases`;
  - the questions-left line;
  - results unclamped;
  - the words-only hint;
  - the empty state;
  - links in new tabs with the right anchor;
  - Search Again under the updating state;
  - the last results kept while the page is open;
  - each error in words (`bad_question`, `assistant_limit`, `similar_unavailable` refetching the status,
    `filters_unavailable`, `bad_filter`).
- `cases filter`:
  - read only on `tab=court-orders`;
  - non-UUIDs dropped, the first 10 kept, duplicates once;
  - dropped on My Cases and on a tab change;
  - sent in `filtersBody`;
  - one chip with the numbers from the store, or without a list;
  - Clear All;
  - the example chips;
  - question chips after a reload;
  - the `bad_filter` sentence for chosen cases;
  - the hidden-filters notice covers it.
- `chosen cases store`: at most 200 entries, the oldest dropped, court-public numbers only, tolerant of a missing or
  broken store.
- `court record anchors`:
  - `m`, `search` or `similar_of` passed to both the view and the file links, one at a time in that order;
  - the not-cited state without any;
  - no passage card without `m` and `s`.
- `data collection ai summaries`:
  - hidden without a health-reader function;
  - the switched-off line with the counts;
  - the writer badge thresholds against `as_of`;
  - the progress bar;
  - "Not Known Right Now" for each `timed_out` part (never 0);
  - the failures link and "None failed.";
  - the last-run line;
  - the size;
  - the shared `["data-health"]` query;
  - the `ai_summary` label in Recorded Problems;
  - the Research Index section's case-vectors line, including None Yet and timed out.
- `PassageFrom`: the Assistant's `CitedPassage` behaves as before (row 275's tests pass unchanged).
- `enumLabels.test.ts` passes with the moves of decision 23. The wording, source-scan, empty-state, layout-signature
  and toast guards pass.

**uicheck:** the seventeen states of decision 25 at four widths, 0 findings.

## Verification
1. **The gates** (definition of done):
   - `ruff check`, and `pytest -q` with the new unit test;
   - `npm run lint`, `typecheck`, `test` and `build`;
   - `npm run gen:api` leaves no diff;
   - `docker compose build web` (a build only, never `up` on the shared stack);
   - `backend/tools/portal_smoke.py`.
2. **uicheck** on a private network against temporary images (runbook section 16). It exits 0 with `findings.json`
   empty. The report records:
   - the routes and states before, plus the seventeen;
   - the screenshots;
   - the run time.
3. **Case vectors on the live stack** (integrator, read-only, before the owner's check). If `GET /admin/data-health`
   shows `research_index.case_vectors.current` as 0, Similar Cases will say "still being prepared" on every case. Then:
   - run `docker compose exec api aslms research-index run --case-vectors` once (parent Verification 2, about a minute);
   - record the count and coverage;
   - record `aslms similar --case <ref>` answering in under 1 s.

   The judged recipe check stays with row 300.
4. **The owner's browser check with summaries still off** (the live state after deploy), at 375 px and 1280 px:
   - a. A claimed case: the AI Summary tab is second and shows "AI Summaries Are Switched Off". Nothing is requested;
     no `summary.requested` row appears in the audit log.
   - b. Open a judgment's "What the Order Says": no AI block appears.
   - c. More → Similar Cases lists up to ten cases with their matching passages. A case of another department shows
     "Court Record Only", and View the Court Record opens the court-record view. An own case opens its page.
   - d. Ask About Similar Cases opens All Court Orders in a new conversation with the "10 Chosen Cases" chip. A question
     about them cites only those cases' orders.
   - e. On All Court Orders, Find Cases Like This with "regularisation of contractual teachers" lists cases. Ask About
     These Cases sets the chip.
   - f. Data Collection → Overview shows the AI Summaries section as Off with the claimed-case counts, and the Research
     Index section's "Cases Ready for Similar Cases".
5. **Summaries switched on in a test database** (developer and integrator, scripted writer, never the live stack):
   - a request on first open of an unclaimed case moves `writing` to `current`;
   - a new order on a claimed case shows "Out of Date, Refreshing", then version 2, and the history lists both;
   - a withheld version shows the withheld words;
   - a citation's passage opens at its pinpointed paragraph;
   - a changed text shows "Text Has Changed".
6. **What turning summaries on needs (the owner's step, after this row is deployed and checked).** Listed here so the
   owner can decide; row 308 writes the runbook section.
   - **In `.env`:** `SUMMARIES_ENABLED=true`. `ASSISTANT_MODE=ollama` is already set; preflight warns otherwise.
   - **The chat model** (`ASSISTANT_OLLAMA_MODEL`, today `qwen3.5:4b`) is present in the host's Ollama. The writer uses
     the Assistant's model and context size, so nothing new is pulled.
   - **The defaults** are kept unless the owner says otherwise:
     - `SUMMARY_ORDER_BACKGROUND` (true: claimed cases' judgments and final orders too);
     - `SUMMARY_REQUESTS_PER_HOUR` (20).
   - **Recreate `api` and `ai-writer`,** which read the switch, with `--no-deps --force-recreate`. Every `up` line
     carries the court-data switch, as every `up` does. No migration and no downtime beyond the API restart.
   - **Then check:**
     - Data Collection → AI Summaries shows On, with the Summary Writer seen within 2 minutes;
     - System Health shows the "Summary Writer" check;
     - within the first quarter-hour `written` grows, and claimed cases move from "not yet written" to "current";
     - an opened unclaimed case's AI Summary tab moves from "writing" to the summary.
   - **The owner then reads a few summaries against their orders** (parent Verification 6) before telling officers.
   - **To switch off again:** `SUMMARIES_ENABLED=false` and the same recreate. Stored summaries stay readable and
     labelled "Switched Off".

## Open questions
None blocks the build. Every business rule comes from the approved parent note and the owner's answers of 26 Nov
2026. These portal choices are made here and flagged for the owner's approval, each with the recommendation taken:
1. **Frontend only** (decision 1).
   - Find Cases Like This shows the excerpt and opens the order at its page, without the highlighted page.
   - Chosen cases are named in chips only while the browser tab remembers them.
   - *Recommended:* approve as is. The two read-only server routes can be a later row if officers miss them.
2. **The tab is named "AI Summary" and placed second; Similar Cases sits under More after Linked Cases** (decisions 3
   and 11). *Recommended:* approve. The name avoids two "Summary" regions on one page and labels the text as AI.
3. **The AI Summary tab shows while summaries are switched off** and says so once (decision 6). The order block shows
   nothing then (decision 9). *Recommended:* approve. It tells officers what is coming, and it shows the last summary
   when they are switched off later.
4. **The order block asks for a summary only when nothing else will write it** (`none` or `out_of_date`; decision
   10). The Summary tab also asks for a queued claimed case (decision 4). *Recommended:* approve. It spares the
   person's 20 requests an hour while paging through judgments.
5. **Find Cases Like This works in a dialog whose links open in new tabs, and never searches within chosen cases**
   (decisions 16 and 17). *Recommended:* approve.

## Deviations
Choices the developer made where the note is silent (15 Dec 2026), each the smallest reasonable option:
1. **The order block's state lines** (decision 9) say "This order's text or reading has changed since this summary was
   written" for Out of Date and Out of Date, Refreshing, and "No summary has been written for this order yet." for
   none. A withheld order summary shows the server's words with no Orders-tab link (the block is on the Orders tab).
2. **The description's counter in Find Cases Like This** is the kit `CharCounter` ("n / 2,000 characters, at least
   10") in place of "{n} of 2,000". The privacy line is the field's hint, with no second line.
3. **The chosen cases' list** (decision 20) is a line under the chips row, opened from the "{n} Chosen Cases" chip
   (a toggle with `aria-expanded`), not a floating popover. It reads the same at every width and nothing overlaps.
4. **"Versions (n)"** sits on the label strip's head line after the state badge, so the label stays first.
5. **The Closeness hint** is a muted line above the table and the header's `title`. A tooltip control alone would not
   reach touch screens.
6. **Title Case for two labels the guard checks:** "Claimed Cases with a Current Summary" and "Median Time Per
   Summary".
7. **The Summary Writer's badge** reads "Last Seen n Minutes Ago" ("Under a Minute Ago", hours and days past an
   hour), or "Not Seen".
8. **An older version answering 422** (a malformed `?version=`) is treated like a 404: "This version is not part of
   this case's summary." with Back to the Current Summary.
9. **The research tools row** holding Find Cases Like This is a `group` named "Research Tools". When the filters
   panel is not served it stands alone.
10. **The summary request is asked only by the current view.** While an older version is shown (`?version=`), the
    tab sends no request, even if the cached current summary would call for one. A test found this.
11. **uicheck state 15** shows the chip with its list and the example chips. Arriving with chosen cases opens a new
    conversation (decision 19), so no question's chips can show in the same state. The question's chips are drawn by
    the same `QuestionChips` that the `research-answer` states already check.
12. **The uicheck fixtures** answer every case-summary read, with or without a variant, the current summary by
    default. Without that, the existing judgment state of What the Order Says would see a synthetic "none" and send a
    request. They also answer the two `POST`s these screens may send, as the API would, without acting. No state sends
    the summary request.
13. **Fixes after the integrator's screen check of 16 Dec 2026** (each found by uicheck on this branch's screens):
    - **"Versions (n)" is the kit's default size, not `sm`.** It stands on the label strip's head line, not in a row,
      and the size rule wants 36 px there on a phone (portal-ui-polish, decision 14).
    - **The example chips of the Assistant wrap inside the chip** (`.examples [data-ui="chip"]`): "What directions
      were given to the State in these cases?" (decision 19) is wider than a phone's line and widened the thread past
      the screen. The words stay the design's; the layout signature is regenerated for this and the next rule.
    - **Open the Case and Open the Order in the passage dialog** (decision 13) are one right-aligned group that wraps
      on a phone, beside Close. The kit `Dialog` footer holds Close and one right-hand item and does not wrap.
    - **Three check states named their targets too loosely or too narrowly**, so the check, not the screens, changed:
      the More menu's fixed items now include Similar Cases after Linked Cases (decision 11); the chosen-cases chip is
      found by its exact name, since its × is named "Remove filter 2 Chosen Cases" (decision 19, removable); the
      judgment state of What the Order Says waits for the reading's own term "Directions to the State", since the AI
      summary block under it (decision 9) has a part heading of the same words.
