# Design: Search and Sort, round 4 — the case page tabs

```
slug: list-search-case-page
status: approved
author: architect
date: 2026-10-26
approved_by: owner on 2026-10-26, as round 4 of docs/design/list-search.md (approved with four rounds, decision 40)
```

This is a pointer note. The whole design is **[list-search.md](list-search.md)**, approved by the owner on 26 Oct
2026. This cycle (row 181, branch `feature/list-search-case-page`) builds **round 4** of that note (section H, "Rounds"), and only
that, under its rules, API, tests and verification. It builds after round 3 has merged.

- Build from that note's decisions, API, tests and Verification lines marked for round 4.
- Record any deviation of this round in a "Deviations, round 4" section of **this** note.

## Deviations, round 4

Developer, 26 Dec 2026. Each is the smallest option where the note was silent or the case page has moved on since
26 Oct.

1. **Orders' Order Number sort** compares the number as a number where it is all digits (`order_no` "10" after "4"),
   then as text, through `CASE WHEN order_no ~ '^[0-9]{1,18}$' THEN order_no::numeric END`, then `order_no`; an
   upload's order has no number and sorts last. Its type is `number` (first click Highest First).
2. **Direction-only tabs on the server** take `dir` through one helper, `list_sort.direction(dir, default)`: Hearings
   and Listings default `desc`, Notes `asc`; any other value is 400 `bad_sort` with `allowed` `["asc", "desc"]`. The
   tie-breakers follow the direction: `CaseHearing.id` after the business date and purpose, `CauselistEntry.id` after
   the list date, version and item; notes and custody legs end on `seq_no`, unique per case.
3. **The Custody tab's Movement keeps Newest First as its default.** The note's table says Oldest First (d), but the
   tab has read newest first since portal-screen-fixes-work, decision 7, and decision 35 keeps each list's current
   order as its default. The Started header carries the direction (first click Oldest First), sent as the API's
   existing `order`.
4. **Where each tab's order sits.** Hearings, Listings and Movement are tables: the date header (Hearings' Date,
   Listings' List Date, Movement's Started) sorts, and Sort By shows while the table is drawn as cards. Orders, Notes
   and the remarks panel's two lists are not tables: Sort By always shows, with one option besides the default (Notes:
   Date Written, Newest First; Remarks: Date Sent, Oldest First). Documents shows Sort By always as well, because
   **Uploaded On** has no column of its own; the Type, Date and Description headers sort by Type, Date and Name. The
   Timeline has no order (decision 30).
5. **One search and one order for the three document groups.** The Documents tab draws one toolbar line (search, Sort
   By, order line, Show Archived, "n of m documents" over the three groups); each group then says "n of m documents"
   in place of its total while a search is set, a group with documents but no match says "No document of this group
   matches.", and every group goes back to its first page on a new search, order or Show Archived.
6. **The tab's own controls move onto its toolbar line** (decision 25): Show Former (Parties), Hide Corrected Notes
   (Notes, out of the card head while the trail holds notes) and Show Archived (Documents), each the kit's `CheckField
   inline`. The remarks panel's kind select keeps its own row above the toolbar, since a labelled select does not sit
   on the 36 px control line. A list with nothing in it and no search set shows no order line or count.
7. **Search Inside These Orders** links to `/search?tab=text&case=<ref>&group=court_record` (the Search page's text
   tab is `tab=text`, not `tab=documents`). `GET /documents/search` already takes `case`; the portal's text search now
   sends it from the address and says "Searching inside the documents of <case number> only." with **Search All
   Documents**, which drops it. The link shows only with `documents.view`.
8. **What each search reads.** Listings also match the item number as printed and as `sr_no`, and the list type's text;
   Orders match the kind's code (`interim`, `final`, `judgment`), as the tab shows it; Documents match the type's label
   by a correlated subquery on `ref_doc_type`; Notes match the kind's label on `ref_note_kind`; custody legs match the
   reason and pending action labels through a `CASE` built from `CUSTODY_REASON_LABELS` and `PENDING_ACTION_LABELS`,
   and the holder office's name by a subquery; the Timeline matches `coalesce(timeline_label, label)` of
   `ref_event_type`, else the code. A bad `q` is checked after the visibility rule, so a case the caller cannot open
   answers the same 404 with any `q`.
9. **Notes' `total_all`** travels in `inbox.Page.extra` (the notes service returns that page type); the other services
   gained a `total_all` field on their own `Page`.
10. **Parties and Advocates** count "names" over both tables ("1 of 13 names"); a table with no match under a search
    says "No matches for …" in place of its rows, and both empty show the kit's `NoMatches`.
11. **Tests.** The backend tests are `backend/tests/db/test_case_tab_q.py` as designed. The frontend tests of round 4
    are in one new file, `frontend/src/components/case/caseTabSearch.test.tsx` (Parties, Hearings and Listings, Orders
    and the modal's Orders, Documents, Notes, Timeline, the remarks panel, Movement and the content search for one
    case), not spread over `case.test.tsx`, `remarks.test.tsx`, `workflow.test.tsx` and `claim.test.tsx`. The three
    uicheck states use a new fixture variant `case-tab-search` (`frontend/e2e/fixtures/caseTabs.ts`: twelve parties and
    twelve notes, a notes search answering nothing); the uicheck run is the integrator's (runbook section 16).
