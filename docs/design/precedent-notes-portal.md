# Design: Precedent notes in the portal (precedent-notes, round 2)

```
slug: precedent-notes-portal
status: approved
author: architect
date: 2026-12-17
approved_by: owner on 2026-12-17 (as written, with the six recommendations, including the read-only field version.id)
```

## Context
Backlog row 285, round 2 of row 253 `precedent-notes`. The parent note `docs/design/precedent-notes.md` (approved by the
owner on 26 Nov 2026) lists the round-2 screens in decision 4 as five bullets only. This note supplies the layouts,
states, wording, tests and Verification, as `docs/design/similar-and-summaries-portal.md` (row 284) did for row 252. It
changes no business rule of the parent note.

**What the row asks for (parent decision 4, round 2, exactly):**
- the Write a Precedent Note action in the All Court Orders tab, with the issue, the Search Filters panel of row 275 and
  Cases At Most;
- the Precedent Notes list in that tab beside the conversations, with each note's state;
- the note view: progress while writing ("Reading 4 of 12 Orders"), the groups by year and outcome, the entries, the
  citations with the passage view and the court-record view, the "Text Has Changed" note, the removed-sentence notes,
  Write Again and the version history;
- Copy to Note with a case choice (parent decision 24);
- uicheck at 375, 768, 1024 and 1280 px.

**What round 1 built and deployed.** Row 253 was merged on 15 Dec 2026 as `37f7ac1` and deployed the same day with rows
298 and 315 (migration 0048 applied). `PRECEDENT_NOTES_ENABLED` is **false** on the live stack until the owner's live
check (row 317). Read in the code on 17 Dec 2026, in `backend/aslms/api/routers/precedent_notes.py`,
`api/routers/assistant.py`, `api/schemas.py` (lines 7004 to 7234, 5356 to 5402, 3587 to 3601),
`services/precedent_notes.py`, `services/precedent_render.py` and `api/apidocs/ops_assistant.py`:
- **`POST /assistant/precedent-notes`** (`assistant.use`) takes `PrecedentNoteIn {issue (the server collapses
  whitespace and keeps 3 to 300 characters), filters?: PrecedentFiltersIn, cases? (1 to PRECEDENT_NOTE_CASES)}`.
  - `PrecedentFiltersIn` is `{forms?, outcomes?, against_state?, cites?, act?, from?, to?}` with `extra="forbid"`: it
    has **no `substantive_only` and no `cases`**. Sending either answers 422 (the service also refuses a case list with
    400 `bad_filter`). Forms default to judgment and final; substantive is always on.
  - It answers 202 `PrecedentRequestOut {note: PrecedentNoteOut, version: {version, state: "queued", position}}`.
  - Refusals: 400 `bad_issue` (with `reason: "control_characters"` for control characters), 400 `bad_filter`, 400
    `precedent_error` (cases out of range), 409 `precedent_in_progress`, 429 `precedent_limit` with `resets_at`,
    `retry_after` and a `Retry-After` header, 503 `precedent_off`, 503 `precedent_busy` with `retry_after` 60.
  - Audited `precedent_note.requested` (counts only, never the issue's words).
- **`GET /assistant/precedent-notes?cursor&limit`** returns `{items: [PrecedentNoteItemOut], next_cursor}`, newest
  activity first. An item is `{id, issue, filters, cases, last_version, state (the latest version's), cut_short,
  entries_written, written_at, last_activity_at}`. 400 `precedent_error` for a bad cursor.
- **`GET /assistant/precedent-notes/{id}?version=n`** returns `PrecedentNoteViewOut`:
  - `note: {id, issue, filters, cases, last_version, created_at, last_activity_at}`;
  - `version: {version, state, position, progress: {done, planned}, cut_short, stop_reason, error_family, model,
    prompt_version, checks_version, retrieval, checks, queued_at, started_at, finished_at}`. **It carries no version
    id** (open question 1). Without `version` the server gives **the latest finished version, else the latest**;
  - `label`: "AI Precedent Note: Check Against the Orders";
  - `heading_lines`: the label, "Issue: …", the filters in words, the model and date, the count line, and when they
    apply the no-match, stopped-early and text-changed lines. They are the start of `copy_text`;
  - `groups: [{year | null, outcomes: [{outcome | null, label, entries}]}]`, years ascending, outcomes in the fixed
    order Allowed, Partly Allowed, Dismissed, Disposed Of, Withdrawn, Closed, Outcome Not Read;
  - each entry (`state` `written` or `withheld` only): `seq`, `heading` (a string written by ASLMS), `case: {id, ref_no
    (only when the reader may open the case), case_no, case_type}`, `order: {id, date, form, judge, outcome,
    outcome_label, against_state}`, `same_order: {count, case_nos}`, `holding`, `reasoning`, `directions` (checked
    text with note-wide `[k]` markers; a kept field may end with a new line and row 251's removal line "[Removed by
    ASLMS: n sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records
    they cite.]"), `fields_withheld`, `withheld_line`, `left_out_line`, `directions_line`, `text_changed`,
    `rule_facts: {outcome_text, outcome_page, directions: [{text, page}]}`;
  - `left_out: [{seq, state: not_relevant | failed | stale, case_no, order_id, order_date, form, reason}]`, `reason`
    a sentence written by the server;
  - `citations: [{k, seq, n, order_id, document_id, case_no, order_date, form, page, page_to, src, quotes,
    text_changed}]`;
  - `text_changed`, `versions: [{version, state, finished_at}]` newest first, `copy_text`, `copy_text_brief`.
  - Not audited. 404 `not_found` for an unknown note or version, or another person's note.
- **`POST /assistant/precedent-notes/{id}/versions`** (Write Again): 202 as the first request, the same refusals plus
  404.
- **`GET /assistant/precedent-notes/{id}/versions/{version}/citations/{k}/passage`** returns `AssistantPassageOut
  {order_id, document_id, page, page_count, page_text, highlights, text_changed}`. 404 unless the citation exists and
  has a `src`. Not audited.
- **The court-record view** `GET /assistant/court-orders/{order_id}` and `/file` take `precedent_version=<version id>`
  in place of `message`; with `message`, `search` or `similar_of` as well they answer 400 `bad_anchor`. They open only
  orders of `written` and `withheld` entries (row 318, advisory 2). Each opening is audited
  `assistant.court_order_opened`.
- **`GET /assistant/status`** gains `precedent: {state: off | ready | unavailable, cases_max, queue, mine:
  {in_progress, left_today}}`.
- **`GET /admin/data-health`** gains `precedent_notes: {enabled, queued, writing, versions_7d, cut_short_7d,
  median_seconds, median_entries, entries_7d, timed_out ⊂ {queue, recent, cut_short, medians, entries}}`.
- **Round 1's frontend changes** were only the generated `openapi.json` and `schema.d.ts`, six `NOT_SHOWN` entries in
  `enumLabels.ts` with "the portal round" reasons, `PrecedentFiltersIn.forms` in `LABELLED`, and the audit names
  "AI Precedent Note Requested", "AI Precedent Note Written" and the entity "AI Precedent Note" in `messages.ts`.

**The screens it extends (as built by rows 275 and 284):**
- the Assistant page (`components/assistant/Assistant.tsx`): its conversations column (`aside`, card "Conversations")
  and the research tools row of `ResearchFilters.tsx`, where row 284 put Find Cases Like This and left room for this
  row's button (row 284 decision 15);
- the read-only chips of `components/filters/FilterChips.tsx` and the chips helper `filterChips` of `lib/research.ts`;
- the passage view `PassageFrom` (`PassageView.tsx`) and the court-record view (`CourtOrderView.tsx`);
- the AI label strip `LabelStrip` and the removal block `SummaryRemoved` (`components/summaries/SummaryBlock.tsx`);
- the note dialog `NoteDialog` (`components/workflow/NoteDialog.tsx`) and the case search pattern of
  `components/entry/Chain.tsx` (`GET /cases/search?visible_only=true&limit=10`);
- Data Collection → Overview (`components/data/Overview.tsx`) after the AI Summaries section (open question 5).

**Not covered** (stated so nobody widens it):
- any change to how a note is searched, written, checked, queued or put together (row 253);
- the ten review advisories (row 318). Two of them change what this portal can show; decisions 13 and 15 say how the
  screens follow them;
- the live checks with the real model and the guides (row 317);
- an entry point on the case page, an alert or e-mail when a note is ready, sharing a note, editing or deleting a note
  or a version (parent, "Not covered");
- a Copy to Clipboard button (only Copy to Note was asked for);
- turning `PRECEDENT_NOTES_ENABLED` on. That is the owner's step after row 317's checks; Verification 6 lists what it
  needs;
- any NAPIX call, and anything sent to a model beyond what round 1 already sends. The one text a person types, the
  issue, goes to the local models exactly as round 1 built it.

## Decisions

### A. Scope and privacy

1. **Frontend only, with one read-only server addition offered as an owner choice.**
   - Every screen below is built from the round-1 API as it is on `main`, with one exception the note view needs:
     **the version's id**. The court-record view and its PDF take `precedent_version=<version id>`, but no route returns
     that id (`PrecedentVersionOut` and `PrecedentVersionBriefOut` carry the number only).
   - **Recommended (open question 1 (a)):** one additive field `id` (uuid) on `PrecedentVersionOut`, written by
     `precedent_notes.version_out`, with its line in the API reference (`apidocs/ops_assistant.py`), the regenerated
     `docs/api/` files and `schema.d.ts`, and one backend test. No table, migration, setting, function, error code or
     behaviour changes. Rows 297 and 284 settled such gaps the same way.
   - **Without it (open question 1 (b)):** a citation of a case the officer may open opens the case's own order file at
     its page (decision 12); any other citation shows its passage only, with the line "The order itself opens only from
     your own cases." The court-record view is then not reached from a precedent note.
   - *Alternative:* passing the version number and note id to the court-record view (rejected: the route's anchor is the
     version id, and changing the anchor is a larger server change than adding a field).

2. **A precedent note is the officer's own, on every screen.**
   - The list, the note page, Write Again, the passages and the court-record view read only the caller's notes; the
     server answers 404 to anyone else, the Super Administrator included. The portal draws a 404 as "This precedent note
     is not one of yours, or it does not exist." (an `EmptyState`), never as an empty note.
   - The issue's words appear only on the Assistant page's list card and on the note page. They are never put in the
     address, the browser tab's title (`metadata.title` is the fixed "Precedent Note"), a toast, the breadcrumb, the
     dashboard or any other screen, and never in `sessionStorage` or `localStorage`.
   - The note page and the list card carry the lock line "Precedent notes are private to you and cannot be deleted.",
     as the conversations card does.
   - What other people see is only the audit log's "AI Precedent Note Requested" and "AI Precedent Note Written" rows
     with their counts, which round 1 already names.
   - Copy to Note (decision 17) is the only way a note's text reaches another person, and only through an ordinary case
     note whose visibility the officer chooses, as the parent decision 24 has it.

3. **Who sees what. The portal mirrors the server's guards and never widens them.**
   - The **Write a Precedent Note** button: on the Assistant page's All Court Orders tab only, while
     `status.precedent.state` is `ready` or `unavailable` (decision 5). Never for `off`, on My Work or My Cases, or on the
     case page's Assistant tab.
   - The **Precedent Notes** list card: on the All Court Orders tab for every `showsAssistant(me)` login, while
     `status.precedent.state` is not `off` **or** the officer has at least one note (saved notes stay readable whatever
     the switches, parent decision 22). With the switch off and no note, the card is not drawn and the list is read once
     only to know that.
   - The **note page** `/assistant/precedent-notes/[id]`: for `showsAssistant(me)`; otherwise the Assistant's "off"
     state, as `/assistant` does.
   - **Copy to Note:** with `cases.view_scope` or `cases.view_all` (`CASE_READERS`, the guard of `GET /cases/search`);
     then only for a case whose workflow block allows a note (decision 17).
   - **The Precedent Notes section on Data Collection** (open question 5): `HEALTH_READERS` only, the guard of
     `GET /admin/data-health`, as the Research Index and AI Summaries sections.
   - The server enforces each of these again. A 403 or 404 is drawn in words, never as an empty result.

### B. Writing a note

4. **"Write a Precedent Note" in the research tools row, beside Find Cases Like This.**
   - The row of `ResearchFilters` holds "Search Filters ({n})", then "Find Cases Like This" (row 284), then the
     secondary "Write a Precedent Note". The row wraps on phones (row 284 decision 15 left this place for it).
   - It is a secondary button: Ask stays the page's one primary.
   - `ResearchFilters` already takes `tools`; the Workspace passes both buttons as one fragment. When the panel is not
     served but a button is, the existing stand-alone tools row of `Assistant.tsx` holds them (it cannot happen while
     the server's rule holds, because notes need the research index on; it is a guard).

5. **When the button shows, and the hint under it.**
   - `ready`: the button alone.
   - `unavailable` (the local model is not loaded or not answering): the button, and under the row the hint "The local
     model is not ready right now. A note asked for now waits for it, and stops if it does not start." The server
     accepts the request and its runner waits up to 120 s for the model (parent decision 17).
   - `off`: no button.
   - The status is the page's existing `useAssistantStatus` query; nothing new is read for the button.

6. **The Write a Precedent Note dialog** (the kit `Modal`, titled "Write a Precedent Note"):
   - **The lead line:** "ASLMS finds the court's judgments and final orders on your issue, and the local model writes
     what each one decided, one order at a time. Each sentence is checked against its order and names its page. It
     takes a few minutes; you can leave the page." (a fixed line, written once in `T.precedent`).
   - **The issue:** a `TextArea` "Issue" (3 rows) with the kit `CharCounter` (3 to 300). The hint: "Describe it in the
     court's terms, for example the post, the scheme or the act. Do not paste notes or internal remarks: the words go to
     the local model. ASLMS records that you asked, not your words." The counter counts the collapsed text, as the
     server does (`collapse` of `lib/research.ts`).
   - **Cases At Most:** a `SelectField` with the options 1 to `status.precedent.cases_max`, default
     `cases_max`. The hint: "One order of each case is read. Fewer cases give a shorter note that is ready sooner."
   - **The filters** (decision 7), as read-only chips under the line "The Search Filters of this tab apply. To change
     them, close this and use Search Filters."
   - **The limits, in words, from the status:**
     - "You can ask for {left} more precedent notes today." from `mine.left_today`;
     - "{n} notes are waiting to be written; yours will follow them." when `queue > 0`;
     - when `mine.in_progress`: an info `Notice` "A precedent note of yours is being written. You can ask for another
       when it has finished." with the link "Open My Precedent Notes" (it closes the dialog; the list card is on the same
       tab), and the primary is disabled;
     - when `left_today` is 0: a warning `Notice` "You have asked for the most precedent notes allowed today. The count
       starts again at midnight." and the primary is disabled.
   - **The primary "Write the Note"** is disabled under 3 characters, over 300, while a filter fails its check
     (`checkFilters`), while sending, and in the two cases above. It sends `POST /assistant/precedent-notes {issue,
     filters, cases}` (decision 7 for `filters`; `cases` only when it differs from `cases_max`).
   - **On 202:** the status and the list are refetched, the dialog closes, and the page goes to
     `/assistant/precedent-notes/{note.id}`, which shows the progress (decision 9). The flash toast "Your precedent note
     is waiting to be written." is shown there (the kit's flash notice, row 235). The issue's words are not in it.
   - **Refusals,** in a new `PRECEDENT_ERRORS` map; the issue stays in the box:
     - `bad_issue`: "Write the issue in 3 to 300 characters." With `reason` `control_characters`: "The issue holds
       characters that cannot be used. Type it again in plain words.";
     - `bad_filter`: the Assistant's existing sentence, and the act field's own line as row 275 does;
     - `precedent_in_progress`: the sentence of the in-progress notice above, and the status is refetched;
     - `precedent_limit`: "You have asked for the most precedent notes allowed today. You can ask again from
       {formatDateTime(resets_at)}.";
     - `precedent_busy`: "Many notes are being written now. Try again in a few minutes.";
     - `precedent_off`: "Precedent notes are switched off." The status is refetched, so the button hides;
     - `precedent_error` and any 422: "The note could not be asked for. Check the issue and the number of cases."
   - The dialog keeps the last issue typed while the page is open, so reopening it after a refusal does not lose it. It
     is not kept across a reload.

7. **The filters a note is written with: the tab's own Search Filters, sent in the shape the note route takes.**
   - **The tab's filters apply,** as they do for Find Cases Like This (row 284 decision 16). The dialog shows them with
     `FilterChips` without remove buttons. The officer changes them in the tab's Search Filters panel, the one panel of
     the page (open question 2).
   - **A new pure helper `precedentFiltersBody(f)`** in `lib/research.ts` builds `PrecedentFiltersIn` from the tab's
     filters: `forms`, `outcomes`, `against_state`, `cites` (collapsed), `act`, `from` and `to` as `filtersBody` builds
     them, and **never `substantive_only` or `cases`** (the route refuses both). It returns `undefined` when nothing is
     set.
   - **What the chips show differs from the tab's in three places, each with its line:**
     - **Substantive:** a fixed chip "Substantive Orders Only" always shows, whether or not the tab's Substantive box is
       ticked, with the line "A note always reads substantive orders only." (parent decision 5);
     - **Order kinds:** when the tab names none, the chips "Judgment" and "Final Order" show with the line "Judgments and
       final orders unless you choose order kinds in Search Filters." Interim orders are read only when the tab's
       Interim box is ticked;
     - **Chosen cases** (row 284's `cases`): no chip, and the line "Chosen cases are not used: a note searches every
       court order." when the tab has them.
   - The note's stored `filters` are shown on the note page the same way (decision 10), from `note.filters`.

### C. The Precedent Notes list

8. **A "Precedent Notes" card in the conversations column of All Court Orders, under Conversations.**
   - **Where:** the `aside` of the page grid holds the "Conversations" card, then the "Precedent Notes" card, on the All
     Court Orders tab only. On a phone the column is the page's list view (`data-view="list"`), so both cards are reached
     by "Back to the List" as the conversations are.
   - **The data:** `GET /assistant/precedent-notes?limit=20` under the query key `["assistant", "precedent-notes"]`;
     "Show More" reads the next page by `next_cursor` (`useInfiniteQuery`).
   - **Each item** is a link to `/assistant/precedent-notes/{id}` (a `ListRow` inside the card's list):
     - the issue, clamped to two lines (the full text in the link's accessible name);
     - a `Badge` with the state in words (decision 9's table, short form): Waiting, Finding the Orders, Being Written,
       Written, Nothing Found, Could Not Be Written; plus a warning `Badge` "Stopped Early" when `cut_short`;
     - the muted line "{entries_written} Orders Written Up · {formatDateTime(written_at)}" for a finished note, or
       "Asked {formatDateTime(last_activity_at)}" while it is in progress; "Version {last_version}" is added when it is
       above 1.
   - **Polling:** while any item on the first page is `queued`, `searching` or `writing`, the list is read again every
     15 s, only while the page is visible (`refetchIntervalInBackground: false`).
   - **Empty:** with notes on and none written, an `EmptyState` compact "No Precedent Notes Yet": "Write one with Write a
     Precedent Note, above the question box."
   - **Error:** `ErrorBanner` with Try Again inside the card.
   - The card ends with the lock line of decision 2.
   - *Alternative:* a fourth tab "Precedent Notes" on the Assistant page (rejected: the parent places the list "in that
     tab beside the conversations", and the notes are written from that tab's filters).

### D. The note page

9. **Its own page, `/assistant/precedent-notes/[id]`, with the version in the address** (open question 3).
   - A note runs to 12 entries and about 15,000 to 21,000 characters, with groups, citations and a version history; the
     thread column of the Assistant page is a fixed-height scroll box built for short answers. A page of its own reads
     at every width, survives a reload, and keeps `?version=n`.
   - **Breadcrumb:** Assistant › Precedent Note. `/assistant/precedent-notes` has no page of its own and joins
     `CRUMBS_WITHOUT_PAGE` (plain text, never a link); `crumbLabel` names `/assistant/precedent-notes/[id]` "Precedent
     Note". `routes.test.ts` pins both against `src/app`.
   - **The page header:** title "Precedent Note"; subtitle the issue in full; the back link "Back to All Court Orders"
     (`/assistant?tab=court-orders`); actions (decision 16).
   - **The data:** `GET /assistant/precedent-notes/{id}` with `version` from the address when present, under the key
     `["assistant", "precedent-note", id, version ?? "default"]`.
   - **The state of the version shown, in words** (`T.precedent.states`; the code is never printed):

     | `version.state` | What the page shows |
     |---|---|
     | `queued` | the label strip, an info `Notice` "This note is waiting to be written. It is number {position} in the queue." and the line "You can leave this page; the note is kept under Precedent Notes on All Court Orders." |
     | `searching` | the strip and the info `Notice` "ASLMS is finding the court orders on this issue." with one `Loading` line |
     | `writing` | the strip and the kit `ProgressBar` "Reading {done} of {planned} Orders" (`progress`), with the same "you can leave" line |
     | `written` | the strip, the facts (decision 10), the groups and entries (decisions 11 to 14), "Read and Left Out" (decision 15) |
     | `no_match` | the strip, the facts, an `EmptyState` titled "No Precedent Found": "No court order supported by the records was found to decide this issue. The orders read are listed below with the reason each was left out." then "Read and Left Out" when it has items |
     | `failed` | the strip and a warning `Notice` with the reason in words (below), then Write Again offered as the page's action |

     - **`failed`, by `error_family`:** `model_unavailable` "The local model did not start, so nothing was written.";
       `search` "The search for court orders did not finish, so nothing was written."; `interrupted` "ASLMS was restarted
       before anything was written."; `internal` and any other "The note could not be written." Each ends "You can
       write it again."
     - **Entries while writing are not shown.** The page shows the progress until the version ends, then the note in
       one piece (open question 4). Entries sort by year and outcome, so drawing them as they arrive would insert above
       the reader's place every few seconds.
   - **Polling:** while the version shown is `queued`, `searching` or `writing`, the page reads it again every 5 s, only
     while visible, and stops once it ends. The list and the status are refetched then.
   - **A newer version being written** (Write Again on a written note): the server's default answer is the latest
     *finished* version, so the page keeps showing it. When `versions[0]` (the newest) is in progress and is not the
     version shown, an info `Notice` above the note says "Version {n} is being written: {progress words}." The page
     reads `?version={n}` every 5 s for that progress only (`position` and `progress`), and when it ends reads the
     default again, which then is the new version. A toast says "Version {n} of this note is ready."
   - **Errors:** 404 is decision 2's sentence with the back link; any other error is `ErrorBanner` with Try Again. An
     unknown or malformed `?version=` (404 or 422) shows "This version is not part of this note." with "Back to the
     Latest Version".

10. **The head of the note: label strip, facts, filters and the count line.**
    - **The AI label strip, always first:** `LabelStrip` of row 284 with the server's `label` ("AI Precedent Note: Check
      Against the Orders") and a line of its own (`LabelStrip` gains an optional `line` prop; the summaries keep their
      fixed line): "Written by the local model from the court's orders only, one order at a time. Each sentence names
      the page it comes from; check them against the orders."
    - **The facts line (muted):** "Written {formatDateTime(finished_at)} · Version {version} of {last_version} · Model
      {model}", the model in mono. While in progress: "Asked {formatDateTime(queued_at)}".
    - **The filters:** the read-only chips of `note.filters` with the fixed "Substantive Orders Only" chip and the
      default order kinds, as decision 7, under the label "Searched".
    - **The count line,** composed by the portal from the entries' states, with plurals by the count helper: "{n} Orders
      Read: {w} written up, {r} found not to decide this issue, {h} withheld by the checks, {f} could not be written up,
      {s} changed since the search." (only the parts above 0). Then, when `retrieval.kind` is `words_only`, row 275's
      hint "Found by words only this time: the meaning search did not answer in time."
    - **Stopped early** (`cut_short`): a warning `Notice` "Stopped after {done} of {planned} orders: {reason}." with
      `stop_reason` in words: `time_limit` and `wall_limit` "the time allowed for one note ran out"; `interrupted` "ASLMS
      was restarted"; `model_unavailable` "the local model stopped answering". Then "Write Again reads them all
      afresh."
    - **Text changed** (`text_changed`): a warning `Notice` "Some orders have changed since this note was written. The
      changed ones are marked; Write Again reads them afresh."
    - **Why the portal composes these lines and does not print `heading_lines`:** the screen gives each fact its own
      form (dates through `formatDate`, filters as the tab's chips, notices by tone), as every other screen draws server
      data. The server's lines remain the start of `copy_text`, which the officer reads in the note dialog before saving
      (decision 17). A test fixes that every kind of heading line has its counterpart on the screen.

11. **The groups.**
    - Each year is an `h2` ("2025", or "Date Not Known" when `year` is null). Each outcome group inside it is an `h3`
      with the server's `label` and the muted "(Read by Rule)". The order is the server's; the portal never re-sorts.
    - A short contents line under the count line lists the years with their entry counts as in-page links ("2025 (7) ·
      2026 (3)"), so a long note can be crossed on a phone. Each year's heading has the anchor `#year-{year}` (or
      `#year-unknown`).

12. **One entry** (`components/precedent/PrecedentEntry.tsx`), an `article` headed by an `h4`:
    - **The heading, from held data only (never from the model):**
      - the case number in `.cno`: a link to `/cases/{ref_no}` when `case.ref_no` is set; otherwise plain text with a
        neutral `Badge` "Court Record Only";
      - under it, muted: `case_type` · "{Judgment | Final Order | Interim Order} of {formatDate(order.date)}" (or "Date Not
        Known") · `judge`;
      - a warning `Badge` "Against the State (Read by Rule)" when `order.against_state`.
      - The outcome is the group's heading, so it is not repeated as a badge.
      - The server's `heading` string is not drawn; it is the copy text's.
    - **The same order in other cases** (`same_order.count > 0`): the muted line "The same order was also passed in {n}
      other orders" and, when `case_nos` is not empty, ": {case_nos joined by commas}". The word is **orders**, because
      round 1 counts orders, not cases (row 318, advisory 6); when row 318 changes the count to cases, the word changes
      with it.
    - **The three fields,** as a description list:
      - "Holding", "Reasoning in Brief", "Directions to the State";
      - each value is the field's text with its `[k]` markers as citation buttons (decision 13);
      - a field in `fields_withheld` shows the server's `left_out_line` ("Left out by ASLMS: not supported by the order's
        text.") as muted text in place of a value;
      - "Directions to the State" with no text shows the server's `directions_line` when it is set, else is left out;
      - "Reasoning in Brief" with no text and not withheld is left out.
    - **A withheld entry** (`state` `withheld`): no fields; the server's `withheld_line` ("No statement supported by the
      order was written. Open the order to read it.") as a neutral `Notice`.
    - **The removed sentences:** a kept field whose text ends with the server's removal line (row 275's `splitRemoved`,
      exact form only) has the line cut off its text. The entry then ends with one removal block (`SummaryRemoved`'s
      look) titled "ASLMS Removed {sum} Sentence(s)" listing each field's line as "{Field}: {server line}", and the fixed
      line "These checks cannot catch a wrong reading of correctly quoted text: check the sources." Text that only
      resembles the line is left alone.
    - **From the Order, Read by Rule** (`rule_facts`), for every entry with one: a small `h5` heading, then "Outcome:
      {outcome_text}" with "Page {outcome_page}", and each direction as a list item with "Page {page}". These are
      ASLMS's readings, not the model's; the heading says so.
    - **Text changed** (`text_changed`): row 275's `TextChangedNote` with the line "This order's text has changed since
      the note was written." above the fields.
    - **The entry's action:** "Open the Order" (decision 14), secondary, at the end of the entry.

13. **Citations: a button for each `[k]`, with a source dialog.**
    - **The markers.** A new pure `noteMarkers(text, seq, citations)` in `lib/precedent.ts` cuts the text at `\[(\d+)\]`.
      A match is a citation **only when the note's `citations` hold that `k` with this entry's `seq`**; any other
      bracketed number (a footnote quoted from the order, for example "[12]") stays plain text.
    - **The button's words:** "Page {page}", or "Pages {page} to {page_to}" when they differ. All of an entry's sources
      come from its one order, so the date and case number are not repeated (row 284 decision 7 did the same for an order
      summary). **Accessible name:** "Source {k}: {case_no}, Page {page}", plus ", Text Has Changed" when the citation's
      `text_changed` is true; the button carries row 275's warning dot then.
    - **The source dialog** (the kit `Dialog`, `components/precedent/PrecedentSource.tsx`):
      - **Title:** "Source {k}: {case_no}";
      - **A `KvList`:** Kind (`form` through `T.assistant.filters.forms`), Order Dated (`formatDate(order_date)`), Pages;
      - **the passage view:** `PassageFrom` with the URL `/assistant/precedent-notes/{id}/versions/{version}/citations/{k}
        /passage`, the key `["assistant", "precedent-passage", id, version, k]`, headed "The Passage This Sentence
        Cites". It is read once per key;
      - **`text_changed`:** the "Text Has Changed" note in place of the page, as row 275 decision 15;
      - **a 404:** "The passage cannot be shown for this source.";
      - **the dialog's actions** (decision 14), the primary on the right.
    - **Not audited** (the passage), as the server has it. Opening the order or the court record is audited by the
      server.

14. **Opening a cited order: the case's own file, else the court record.** The Assistant's own `sourceLink` rule.
    - **`case.ref_no` set and `documents.view`:** "Open the Order" opens `fileUrl(ref_no, order.id, "inline")#page={page}`
      in a new tab (`page` the citation's, or 1 for the entry's action); beside it the secondary link "Open the Case".
      The file route checks again.
    - **Otherwise:** "View the Court Record" opens `/assistant/orders/{order.id}?precedent_version={version.id}` in the
      same tab (open question 1 (a)). The court-record view reads `precedent_version` from the address and passes it to
      the view and to its file links: `courtOrderAnchor` gains it, still exactly one anchor at a time, in the order `m`,
      `search`, `similar_of`, `precedent_version`. The view shows no "Cited Passage" card for it (row 284 decision 18's
      rule: the passage was just read in the dialog).
    - **Without the version id** (open question 1 (b)): no button, and the dialog's line "The order itself opens only
      from your own cases."

15. **"Read and Left Out."**
    - A `Collapsible` "Read and Left Out ({n})" after the groups, closed by default (open on a `no_match` page), holding a
      `DataTable` with the caption "Orders Read and Left Out", in `seq` order: Case (`case_no` in `.cno`), Order ("{form}
      of {formatDate(order_date)}"), Why (the server's `reason` sentence, as written).
    - **No open link.** The court-record view refuses an order of a left-out entry today (row 318, advisory 2). When row
      318 fixes it, that row adds "View the Court Record" to this table (open question 6).
    - The rows stack as cards on phones, as every `DataTable` does.

16. **Write Again, the versions and the page's actions.**
    - **The page header's actions:**
      - **Copy to Note**, the page's one primary, when the version shown is `written` and the reader holds
        `CASE_READERS` (decision 17);
      - **Write Again**, secondary, when the version shown has ended (`written`, `no_match` or `failed`) and no version of
        the note is in progress; it is the primary on a `failed` page (no Copy to Note there);
      - **Versions ({n})**, secondary, when the note has more than one version.
    - **Write Again** opens a `ConfirmDialog` "Write This Note Again?": "ASLMS searches again with the same issue, filters
      and number of cases, using the orders, settings and model of today. The earlier versions are kept." and the limits
      line of decision 6 (`left_today`, the queue). The status is read when the dialog opens, not on the page's load, so
      opening a note never starts the model loading. "Write Again" sends `POST …/{id}/versions`; on 202 the page shows the
      newer version's progress (decision 9). Its refusals are decision 6's.
    - **Versions ({n})** opens the kit `Modal` "Versions of This Note" with a `DataTable` (caption "Versions"):

      | column | value |
      |---|---|
      | Version (primary) | "Version {version}", with a neutral `Badge` "Shown" for the version on the page |
      | State | the short state words of decision 8 |
      | Finished | `formatDateTime(finished_at)`, or "Not Yet" |
      |   | a ghost "Read" button for an ended version |

      **Read** closes the modal and sets `?version={n}`. Above an older version a neutral `Notice` says "You are reading
      version {n} of {total}. It is not the latest." with the secondary link "Back to the Latest Version", which drops
      `version`. Its citations open their passages against that version.
    - Write Again and Copy to Note act on the note as a whole; on an older version, Copy to Note copies the version shown
      (its own `copy_text`).

17. **Copy to Note: choose a case, then the existing note dialog.**
    - **Step 1, the dialog "Copy This Note to a Case"** (`components/precedent/CopyToCase.tsx`, the kit `Dialog`):
      - a `TextField` "Find the Case" with the hint "A case number, a CNR or words from the parties. Only cases you can
        open are listed." and a secondary "Search" button (Enter searches);
      - `GET /cases/search?q={words}&visible_only=true&limit=10`, at least 3 characters, the pattern of
        `components/entry/Chain.tsx`;
      - the results as a `RadioGroup` (case number, and the parties' summary as its hint), or "No case you can open
        matches these words.";
      - **"Continue"** (the dialog's primary) reads `GET /cases/{ref}` for `workflow.note_mode`. When it is null, the
        dialog says "You cannot write a note on this case." and stays open.
    - **Step 2, the existing `NoteDialog`** for that case with `mode` = `note_mode` and `initialBody` the chosen copy text.
      The officer edits it, chooses its visibility as on every note, and saves an ordinary note (audited `note.added` by
      the server). On save the toast is the note dialog's own.
    - **Which copy text:**
      - `copy_text` when it is within the note limit (`note_max_chars`, 20,000, the limit `NoteComposer` reads);
      - otherwise `copy_text_brief`, with the warning line above the composer "The full note is longer than a case note may
        be. This brief copy leaves out the reasoning of each order.";
      - when the brief copy is longer as well (it is not limited today, row 318 advisory 5): the brief copy with the
        warning "Even the brief copy is longer than a case note may be. Shorten it before saving."
      - The texts' no-break spaces are made ordinary spaces, as the Assistant's `noteText` does.
    - **No initial visibility** is preset: the copy holds court information and AI text only, never internal records.
    - Nothing links the case note back to the precedent note, and nothing flows from the note to the Assistant (parent
      decision 24).

### E. Data Collection

18. **A "Precedent Notes" section on the Overview tab, after AI Summaries** (open question 5), anchor `#precedent-notes`.
    - **Who sees it:** `HEALTH_READERS`, as the Research Index and AI Summaries sections.
    - **The data:** the `precedent_notes` block of the one `["data-health"]` query the other sections share; it polls
      with that query and the section's Refresh reads it again. `precedent_notes: null`: "The precedent notes status
      could not be read." with Try Again.
    - **What it shows** (counts only; no button starts or stops anything; the runbook's `aslms precedent-notes` is the
      tool):
      - "Precedent Notes" with a `Badge` On (success) or Off (neutral) from `enabled`; when off, the line "Precedent
        notes are switched off: none is written, and saved notes stay readable.";
      - a `KvList`: Waiting (`queued`), Being Written (`writing`);
      - **Last 7 Days:** versions by state in the short words of decision 8; Stopped Early by reason in decision 10's
        words; Median Time per Note ("{n} s", or "None Written"); Median Orders Read; entries by state (Written Up,
        Withheld by the Checks, Found Not to Decide the Issue, Could Not Be Written Up, Changed Since the Search);
      - **`timed_out`:** the affected figures say "Not Known Right Now", never 0, with row 264's muted line.

### F. Shared pieces, labels and checks

19. **Components and modules** (frontend only, plus open question 1's field):
    - **`components/precedent/`:** `WriteNoteDialog.tsx`, `NotesCard.tsx`, `PrecedentNote.tsx` (the page), `PrecedentHead.tsx`
      (strip, facts, filters, count line, notices), `PrecedentEntry.tsx`, `PrecedentSource.tsx`, `LeftOut.tsx`,
      `NoteVersions.tsx`, `CopyToCase.tsx`, `precedent.module.css`, `precedent.test.tsx`;
    - **`components/data/PrecedentSection.tsx`;**
    - **`lib/precedent.ts`** (pure): the state words and which states are in progress; `noteMarkers`; the count line's
      parts from `groups` and `left_out`; the copy text choice of decision 17; the poll rules of decisions 8 and 9; the
      removal lines of an entry;
    - **`lib/research.ts`:** `precedentFiltersBody`, and `precedentChips(f)` (the tab's chips with decision 7's three
      changes), both pure;
    - **reused, not copied:** `LabelStrip` (gains `line?`), the removal block's look (`SummaryRemoved` gains an optional
      `title` and a list of lines, or the block's CSS class is shared; the developer picks the smaller change), `PassageFrom`,
      `TextChangedNote`, `FilterChips`, `CourtOrderView` (gains `precedentVersion`), `NoteDialog`, `fileUrl`;
    - **`lib/api/types.ts`** aliases: `PrecedentNoteView`, `PrecedentNoteItem`, `PrecedentEntry`, `PrecedentCitation`,
      `PrecedentLeftOut`, `PrecedentVersion`, `PrecedentFiltersBody`, `PrecedentNotesHealth`, `AssistantPrecedentState`;
    - **new route:** `app/(portal)/assistant/precedent-notes/[id]/page.tsx`; `app/(portal)/assistant/orders/[orderId]/page.tsx`
      passes `precedent_version`.

20. **Label registry** (`enumLabels.ts`).
    - **Moved to `LABELLED`:** `PrecedentVersionState` with `T.precedent.states` (the short words of decision 8).
    - **Kept in `NOT_SHOWN`,** with the "portal round" wording replaced by the real reason:
      - `PrecedentEntryState` and `PrecedentEntryOut.state`: choose the withheld line in place of the fields;
      - `PrecedentLeftOutOut.state`: the reason is the server's sentence;
      - `AssistantPrecedentStateOut.state`: chooses whether the button and its hint show;
      - `PrecedentNotesHealthOut.timed_out`.
    - **`stop_reason` and `error_family`** are strings in the API, mapped in `T.precedent.stopReasons` and
      `T.precedent.failed`; an unknown value reads as the general sentence, never as a code.
    - **New text** follows the Title Case rule for labels and sentences for lines. The wording guards, the source-scan
      guard, the empty-state guard and the no-eOffice-words guard run as they are. Sentence-cased lines are declared in
      `SENTENCE_EXCEPTIONS` where the guard asks for it, as rows 275 and 284 did.
    - The audit names exist since round 1 and are unchanged.

21. **The kit's rules hold:**
    - one primary per page (Ask on the Assistant page, Copy to Note or Write Again on the note page) and one in each open
      dialog;
    - every list is a `DataTable` that stacks as cards, or a list inside a card (the notes list, as conversations);
    - dates through `formatDate` and `formatDateTime`; counts with plurals through the count helper; no upper-case labels;
    - motion with its reduced-motion fallback (dialogs, the progress bar and the `Collapsible` use the kit's);
    - the toast only for decision 6's flash and decision 9's "ready" notice;
    - the layout signature `frontend/src/components/ui/layout-signature.json` is regenerated for `precedent.module.css`.

22. **uicheck at 375, 768, 1024 and 1280 px:** eighteen new routes and states, with fixtures typed against `schema.d.ts`
    in `frontend/e2e/fixtures/precedent.ts`, chosen by `variant` (row 275 deviation 3):
    1. `/assistant?tab=court-orders (precedent notes list)`: the card with five notes in five states, one stopped early,
       "Show More", and the research tools row with Search Filters, Find Cases Like This and Write a Precedent Note;
    2. `… (write a precedent note)`: the dialog with an issue, Cases At Most, three filter chips with the fixed
       Substantive chip and the chosen-cases line, the limits lines;
    3. `… (write a precedent note, one in progress)`: the in-progress notice and the disabled primary;
    4. `… (precedent notes, model not ready)`: the `unavailable` hint under the tools row;
    5. `/assistant/precedent-notes/{id} (waiting)`: number 2 in the queue;
    6. `… (being written)`: "Reading 4 of 12 Orders";
    7. `… (written)`: two years, four outcome groups, ten entries, one withheld entry, a field left out, a directions line,
       a removal block, an entry with text changed and its notice, a same-order line, rule facts, the contents line,
       Read and Left Out with three rows;
    8. `… (written, stopped early, words only)`;
    9. `… (nothing found)`: the empty state with Read and Left Out open;
    10. `… (could not be written)`: `model_unavailable`, Write Again as the primary;
    11. `… (source dialog, own case)`: the passage highlighted, Open the Order and Open the Case;
    12. `… (source dialog, court record only)`: View the Court Record;
    13. `… (versions open)`;
    14. `…?version=1 (older version, newer being written)`: both notices;
    15. `… (copy to note, choose a case)`: results listed;
    16. `… (copy to note, brief copy)`: the note dialog with the brief-copy warning;
    17. `/assistant/orders/{id}?precedent_version=… (court record from a precedent note)` (with open question 1 (a));
    18. `/data/overview#precedent-notes (precedent notes)` and `(switched off, counts timed out)` as one state with two
        variants;
    and `/assistant/precedent-notes/{unknown} (not yours)` as a variant of state 5's route.

    The existing kinds apply: `overlap`, `text-overrun`, `tight-gap`, `split-group`, `card-row`, `date-wrap`,
    `caption-inset`, `broken-word` and `primary` (one per page, one in each open dialog). The issue's two-line clamp and
    the passage `ScrollBox` wrap their text, so they raise no `inner-scroll` finding.

23. **Documents** (the scribe):
    - **`docs/ASLMS_Process_Workflows.md`,** in the owner's plain words: how an officer writes a precedent note, reads it,
      checks a sentence against its order, writes it again, and copies it into a case note; what "Stopped Early",
      "Withheld by the Checks" and "Text Has Changed" mean;
    - **the decisions log:** an entry;
    - **the Word guides** stay with row 317 (Software Documentation section 6.5, Annexure E, the Hosting Guide), which
      the parent's Verification 8 and row 317 already hold, now with the screens.

## Data
No table, column, index, reference code or migration. The schema documents are unchanged. Open question 1 (a) adds a
field to an API response only.

## Services
- **With open question 1 (a):** `services/precedent_notes.version_out` adds `"id": v.id`; `api/schemas.py`
  `PrecedentVersionOut` gains `id: uuid.UUID`; `apidocs/ops_assistant.py`'s "Read a Precedent Note" description names
  "the version's id (the court-record view's `precedent_version`)"; `docs/api/openapi.json`,
  `docs/api/ASLMS_API_Reference.html`, `docs/ASLMS_API_Reference.docx` and `frontend/src/lib/api/schema.d.ts` are
  regenerated (`backend/tools/export_openapi.py`, `npm run gen:api`). Nothing else.
- **With (b):** no backend change.

Frontend modules are listed in decision 19.

## API
None added. One field added with open question 1 (a). The screens read these round-1 routes as they are on `main`:

| Method and path | Function (`Permission`) | Used by |
|---|---|---|
| `POST /assistant/precedent-notes` | `assistant.use` | the Write dialog (decisions 6 and 7) |
| `GET /assistant/precedent-notes` | `assistant.use` | the Precedent Notes card (decision 8) |
| `GET /assistant/precedent-notes/{id}` (`?version=`) | `assistant.use` | the note page (decisions 9 to 16); gains `version.id` with open question 1 (a) |
| `POST /assistant/precedent-notes/{id}/versions` | `assistant.use` | Write Again (decision 16) |
| `GET /assistant/precedent-notes/{id}/versions/{version}/citations/{k}/passage` | `assistant.use` | the source dialog (decision 13) |
| `GET /assistant/court-orders/{id}` and `/file` with `precedent_version` | `assistant.use` | View the Court Record (decision 14) |
| `GET /assistant/status` (`precedent`) | `assistant.use` | the button, its hint and the limits (decisions 5, 6 and 16) |
| `GET /cases/search?visible_only=true` | `cases.view_scope` or `cases.view_all` | Copy to Note, step 1 (decision 17) |
| `GET /cases/{ref}` (`workflow.note_mode`) and the note routes of `NoteDialog` | case read guard; the note route's own function | Copy to Note, step 2 (decision 17) |
| `GET /cases/{ref}/orders/{order_id}/file` | `documents.view` (unchanged) | Open the Order (decision 14) |
| `GET /admin/data-health` (`precedent_notes`) | `reports.state`, `admin.napix_refetch` or `admin.masters_sync` | Data Collection (decision 18) |

With (b), `npm run gen:api` leaves no diff and the API reference is unchanged.

## Jobs
None.

## Tests

**Backend (with open question 1 (a)):**
- `test_note_view_carries_version_id`: `GET /assistant/precedent-notes/{id}` returns `version.id` equal to the stored
  version's id, for the default and for `?version=n`; the court-record view opened with that id answers 200 for a cited
  order. The API reference test (every route documented) passes.

**Frontend (Vitest):**
- `write button rule`: shown on All Court Orders for `ready` and `unavailable` (with its hint); hidden for `off`, on My
  Work, My Cases and the case tab; secondary; Ask stays the one primary.
- `write dialog`:
  - the 3 and 300 character bounds on the collapsed text, and the counter;
  - Cases At Most offers 1 to `cases_max` and defaults to it; `cases` sent only when lower;
  - the limits lines from `left_today` and `queue`; the in-progress and limit notices disable the primary;
  - on 202 the status and list are refetched and the page goes to the note with the flash toast, which holds no issue
    text;
  - each refusal in words (`bad_issue` with and without `control_characters`, `bad_filter`, `precedent_in_progress`,
    `precedent_limit` with `resets_at`, `precedent_busy`, `precedent_off` refetching the status, `precedent_error`, 422);
  - the issue kept while the page is open.
- `precedent filters body` (`lib/research.ts`, table-driven): never `substantive_only` or `cases`; forms, outcomes,
  against the State, cites collapsed, act, one date and a range as `filtersBody`; `undefined` when nothing is set.
- `precedent chips`: the fixed Substantive chip; the default order kinds with their line; the chosen-cases line and no
  chip; read-only (no remove buttons).
- `notes card`:
  - shown with notes on, or with any note while off; not drawn with notes off and none;
  - the items' state words and Stopped Early; the muted lines; Version n above 1;
  - Show More by `next_cursor`;
  - polls every 15 s only while an item is in progress and the page is visible;
  - the empty state, the error with Try Again, the lock line.
- `note page states`: each row of decision 9's table, every `error_family` sentence, the code never printed; the 404
  sentence; the unknown version.
- `note polling`: every 5 s while the version shown is in progress, stopping when it ends; the newer version's progress
  read by `?version=` while an older finished one is shown, then the default read again and the ready toast.
- `note head`: the label strip first with the server's `label` and the note's own line; the facts line; the filter chips
  from `note.filters`; the count line's parts and plurals; the words-only hint; the stopped-early and text-changed
  notices; every kind of server heading line has its counterpart (a fixture with all of them).
- `groups and contents`: years and outcome groups in the server's order; "Date Not Known"; "(Read by Rule)"; the contents
  links and anchors.
- `entry`:
  - the case link only with `ref_no`, the Court Record Only badge otherwise; the form, date and judge; the Against the
    State badge; the server's `heading` not drawn;
  - the same-order line says orders, with the case numbers;
  - the three fields; `left_out_line` for a withheld field; `directions_line`; empty reasoning left out;
  - a withheld entry's line and rule facts, no fields;
  - the rule facts with pages;
  - the text-changed note.
- `markers`: `[k]` becomes a button only when `citations` hold k for the entry's `seq`; a quoted "[12]" stays text; the
  words "Page n" and "Pages n to m"; the accessible name with Text Has Changed.
- `removal block`: the server's exact line cut off each field; one block per entry with the sum and "{Field}: {line}";
  look-alike text left alone.
- `source dialog`: the facts; the passage route with the version number and k, read once; the Text Has Changed note; the
  404 line; Open the Order and Open the Case for an own case with `documents.view`; View the Court Record with
  `precedent_version` otherwise; with (b), no court-record button and its line.
- `court record anchor`: `courtOrderAnchor` passes `precedent_version` to the view and the file links, one anchor at a
  time in the order `m`, `search`, `similar_of`, `precedent_version`; no passage card for it.
- `left out`: the collapsible closed by default and open for `no_match`; the server's reason as written; no open link.
- `write again`: offered only when the version shown has ended and none is in progress; the status read when the dialog
  opens, not on page load; on 202 the progress of the newer version; the refusals.
- `versions`: the modal's table and state words; Read sets `?version=`; the older-version notice and Back to the Latest
  Version.
- `copy to note`:
  - hidden without `CASE_READERS`; shown only for a `written` version;
  - the search with `visible_only=true`, the 3-character minimum, the results and no-results line;
  - Continue reads the case's `note_mode`; the line when it is null;
  - `copy_text` within the limit; `copy_text_brief` with its warning above the limit; the second warning when the brief
    copy is longer too; no-break spaces made ordinary; no visibility preset.
- `privacy`: the issue never in the address, the document title, a toast or storage; a 404 note drawn as not yours.
- `data collection precedent notes`: hidden without a health-reader function; On and Off with the off line; the counts
  and words; "Not Known Right Now" for each `timed_out` part (never 0); the shared `["data-health"]` query.
- `routes`: `/assistant/precedent-notes` in `CRUMBS_WITHOUT_PAGE`; the crumb "Precedent Note"; pinned against `src/app`.
- `LabelStrip line`: the summaries' fixed line unchanged without `line` (row 284's tests pass unchanged).
- `enumLabels.test.ts` passes with the move of decision 20. The wording, source-scan, empty-state, layout-signature and
  toast guards pass.

**uicheck:** the eighteen states of decision 22 at four widths, 0 findings.

## Verification
1. **The gates** (definition of done):
   - `ruff check`, and `pytest -q` (with open question 1 (a), the new test and the API reference test);
   - `npm run lint`, `typecheck`, `test` and `build`;
   - `npm run gen:api` leaves no diff after regeneration (with (a) the regenerated `schema.d.ts` is committed);
   - `docker compose build web` (and `api` with (a)), a build only, never `up` on the shared stack;
   - `backend/tools/portal_smoke.py`.
2. **uicheck** on a private network against temporary images (runbook section 16). It exits 0 with `findings.json`
   empty. The report records the routes and states before, plus the eighteen; the screenshots; the run time.
3. **Notes on in a test database** (developer and integrator, the scripted connector of round 1's tests, never the live
   stack):
   - a request from the dialog moves `queued` → `searching` → `writing` → `written` on the note page, with "Reading n of
     m Orders" moving;
   - a citation's passage opens at its page with the passage highlighted; an own case opens its file at the page; another
     department's case opens the court-record view (with (a)), and the audit log shows `assistant.court_order_opened`
     with `precedent_version_id`;
   - Write Again shows version 2's progress over version 1, then version 2, and the history lists both;
   - a version cut short, a `no_match` and a `failed` version show their words;
   - Copy to Note saves an ordinary note on a test case with `note.added`, and a 12-entry note longer than 20,000
     characters offers the brief copy;
   - a second officer opening the first officer's note address sees "not one of yours", and the Super Administrator too.
4. **The owner's browser check with notes still off** (the live state after deploy), at 375 px and 1280 px:
   - a. All Court Orders shows no Write a Precedent Note button and no Precedent Notes card (no note exists yet);
   - b. Data Collection → Overview shows the Precedent Notes section as Off with zero counts;
   - c. Find Cases Like This and the Search Filters work as before (row 284's check).
5. **The owner's browser check with notes on** (after Verification 6), at 375 px and 1280 px:
   - a. Write a note on "regularisation of contractual teachers" with the default filters and 12 cases: the page shows the
     queue, then the progress, then the note within about 1.5 to 2.5 minutes on the owner's GPU (parent decision 7);
   - b. Open every citation of one entry: each opens the order's page with the passage highlighted;
   - c. Open a citation of another department's case: the court-record view opens (with (a));
   - d. Copy the note into a test case's note: the dialog holds the copy text; save it and see it on the case's Notes;
   - e. Write Again: the old version stays readable while the new one is written; the history lists both;
   - f. Sign in as another officer: the first officer's notes are not listed, and the note's address says "not one of
     yours";
   - g. Data Collection shows the section On with the note counted.
6. **What turning precedent notes on needs (the owner's step, after this row is deployed and row 317's live checks of
   the model are done).** Listed here so the owner can decide; row 317 holds the parent's Verification 2 to 5, and the
   runbook section 32 written in round 1 already describes the switch.
   - **In `.env`:** `PRECEDENT_NOTES_ENABLED=true`. `ASSISTANT_MODE=ollama` and `RESEARCH_INDEX_ENABLED=true` are already
     set; preflight warns (`precedent_notes_mode`) otherwise, and refuses a setting that does not fit the model's context
     (`PRECEDENT_ORDER_CHARS / 3 + 1,000 + PRECEDENT_ENTRY_TOKENS` above `ASSISTANT_OLLAMA_NUM_CTX`).
   - **The chat model** (`ASSISTANT_OLLAMA_MODEL`, today `qwen3.5:4b`) and the embedding model `embeddinggemma:300m` are
     already in the host's Ollama; nothing new is pulled.
   - **The defaults** are kept unless the owner says otherwise: `PRECEDENT_NOTE_CASES` 12, `PRECEDENT_NOTE_SECONDS` 300,
     `PRECEDENT_CALL_SECONDS` 60, `PRECEDENT_ENTRY_TOKENS` 600, `PRECEDENT_ORDER_CHARS` 12,000,
     `PRECEDENT_NOTES_PER_DAY` 10, `PRECEDENT_QUEUE_MAX` 5.
   - **Recreate `api`** (the runner lives in the api process) with `--no-deps --force-recreate`, the `up` line carrying
     the court-data switch as every `up` does. No migration and no downtime beyond the API restart. `ai-writer` needs no
     restart: it already yields to the person-writing key.
   - **Then check:** `GET /assistant/status` (or the Write button) shows `precedent.state` `ready`; Data Collection →
     Precedent Notes shows On; `docker compose exec api aslms precedent-notes status` prints the same; one note is written
     as Verification 5 a.
   - **The owner then reads one or two notes against their orders** (row 317's five live notes) before telling officers.
   - **To switch off again:** `PRECEDENT_NOTES_ENABLED=false` and the same recreate. Saved notes stay readable; the button
     hides.

## Open questions
None blocks the build: every business rule comes from the approved parent note and the owner's answers of 26 Nov 2026.
These portal choices are made here and flagged for the owner's approval, each with the recommendation taken:
1. **The version's id on the note view** (decision 1).
   - (a) **Recommended:** add the read-only field `version.id` to `GET /assistant/precedent-notes/{id}` in this row (one
     line in the service, the schema and the API reference; one test). Then a citation of any case opens the court-record
     view and its PDF, as the parent decision 21 intends.
   - (b) Frontend only: a citation of a case the officer cannot open shows its passage only, and the order itself opens
     only from the officer's own cases.
2. **The note uses the tab's Search Filters, shown read-only in the dialog** (decision 7), as Find Cases Like This does,
   with the fixed Substantive chip, the default order kinds and no chosen cases. *Recommended:* approve. *Alternative:* a
   second copy of the filters panel inside the dialog (seven fields in a modal at 375 px, and two places that hold
   filters on one page).
3. **The note has its own page, `/assistant/precedent-notes/[id]`, opened from the list card on All Court Orders**
   (decisions 8 and 9). *Recommended:* approve. *Alternative:* the note inside the Assistant's thread column (a fixed
   height box built for short answers, and no address for a version).
4. **While a note is written the page shows its progress, and the entries appear together when it ends** (decision 9).
   *Recommended:* approve; a note takes about two minutes on the owner's machine, and entries sorted by year would
   otherwise insert above the reader every few seconds. *Alternative:* show the entries as they are written, under
   "Written So Far".
5. **A Precedent Notes section on Data Collection → Overview** (decision 18), counts only, from the data-health block
   round 1 built. It is not in the parent decision 4's list. *Recommended:* add it in this row, so the integrator and the
   owner can see the switch, the queue and the outcomes without the command line, as the AI Summaries section does.
   *Alternative:* leave the block to `aslms precedent-notes status` only.
6. **Two wordings that follow row 318** (decisions 12 and 15). The same-order line says "other orders", because round 1
   counts orders (advisory 6); the left-out orders have no open link, because the court-record view refuses them
   (advisory 2). *Recommended:* approve, and when row 318 fixes those two advisories it changes the word to "cases" and
   adds "View the Court Record" to the Read and Left Out table, in the same change.

## Deviations
Made by the developer where the note was silent or a guard of the portal disagreed; none changes a rule.
1. **"Cases at Most"** in place of "Cases At Most" (decisions 6 and 22): the Title Case guard (`labelRules.ts`) keeps
   "at" lower case inside a label. **"Median Time Per Note"** on Data Collection for the same guard.
2. **The version's id** is taken as open question 1 (a), as the owner's approval chose: `version.id` on
   `GET /assistant/precedent-notes/{id}`, one test, the API reference regenerated.
3. **The list card's rows** are links styled like the Assistant's conversation list, not the kit `ListRow`, so the card
   reads as the conversations beside it do (decision 8 asks for "a list inside a card").
4. **The breadcrumb** is Dashboard › Assistant › Precedent Notes › Precedent Note, "Precedent Notes" plain text (there
   is no page at `/assistant/precedent-notes`; `CRUMBS_WITHOUT_PAGE` lists it), and the last crumb is the fixed
   title, never the issue (decision 2).
5. **The contents line** ("Years in This Note") shows whenever the note has groups, whatever the number of years.
6. **`SummaryRemoved`** (the AI summary's removal block) gained optional `title` and `lines`, so the note's removal
   block is the same component with the note's own words.
7. **Copy to Note's Continue** waits until the case-note limit is read (`GET /workflow/codes`), so the choice between
   the full and the brief copy is never made against the default limit; the case search region is named "Case Search",
   apart from its "Find the Case" field, and the field's hint sits under the row (still its description) so Search
   lines up with the box (uicheck `alignment` at 768 px).
8. **The newer version's read** (decision 9) runs under a query key of its own, so it never hands back the version on
   screen and the "is ready" toast fires only for the newer version.
9. **The source dialog's footer** keeps Open the Case and Open the Order in one wrapping group beside Close, so the three
   never pass a phone's edge (uicheck `off-screen` at 375 px).
10. **uicheck** has twenty states for decision 22 (state 5's "not yours" variant and state 18's two variants each a
    state of their own), with fixtures in `frontend/e2e/fixtures/precedent.ts` chosen by `variant`.
