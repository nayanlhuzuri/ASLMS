# Design: Search and Sort, round 3 — Administration and the other pages

```
slug: list-search-admin
status: approved
author: architect
date: 2026-10-26
approved_by: owner on 2026-10-26, as round 3 of docs/design/list-search.md (approved with four rounds, decision 40)
```

This is a pointer note. The whole design is **[list-search.md](list-search.md)**, approved by the owner on 26 Oct
2026. This cycle (row 180, branch `feature/list-search-admin`) builds **round 3** of that note (section H, "Rounds"), and only
that, under its rules, API, tests and verification. It builds after round 2 has merged.

- Build from that note's decisions, API, tests and Verification lines marked for round 3.
- Record any deviation of this round in a "Deviations, round 3" section of **this** note.

## Deviations, round 3

Recorded by the developer while building round 3 (25 Dec 2026). Each is the smallest option where the design was silent
or where the screens it names have moved since 26 Oct 2026.

1. **Where the Data Collection lists live now.** The Work Items list (`data/Queue.tsx`, A21) was retired by row 173;
   the failed rows are on Problems and Fixes → Failed Fetches. The queue API gains its sort (`sort` = `priority`,
   `created`, `attempts`, `not_before`) as designed, and Failed Fetches offers the one sort that fits its columns,
   Tries (`attempts`), with "Runs First" as the default order. Duplicates (A18) are Problems and Fixes → Possible
   Duplicates, and the Court Calls log (A19) is on System Health → Court Calls (`system/CourtCalls.tsx`).
2. **A request's items (A20).** The items have no case-number column, so their sorts are `ref` (What), `state` and
   `attempts` (Tries) besides the default As Queued. `GET /admin/data-load/requests/{id}` keeps `total` as the
   request's progress total and adds `items_total` (the items listed, after `q`) for the pager, with `total_all` when
   `q` is sent. `q` matches the item's reference words, or its case (by the CNR the reference starts with) through
   `case_filters.parse_query`. The search and sort read every item of the request (at most 2,000) and page in Python.
3. **Users.** A **Last Signed In** column was added so that the `last_login` sort sits on a shown column; Sort By also
   offers E-mail (the default order, "E-mail, A to Z") and is always shown. The field keeps its tooltip "Enter at
   least 2 characters." through a new `title` prop of the kit's `ListSearch`, and the short-search line moved under
   the field as `.toolbarError` in `admin.module.css`, so the layout signature was regenerated
   (`UPDATE_LAYOUT_SIGNATURE=1`, one added rule).
4. **Admin Tickets.** The Age column carries the `opened` sort (Oldest First by default), the Ticket column the `kind`
   sort, and Department sorts by the department's code.
5. **Duplicates direction.** `dir=desc` is today's order (time descending, then id ascending); `dir=asc` is its exact
   reverse. The When header's first click asks for Oldest First, as on the Audit Log.
6. **Cursors carry the direction.** The Audit Log and the court call log write the direction into their cursors
   (`dir|time|id`); a cursor of the other direction is 400 `bad_cursor`, and an older two-part cursor reads as
   Newest First. The Audit Log's When words are "Oldest First" / "Newest First".
7. **No-match states with filters.** The Audit Log and Users use the kit's `NoMatches` with a "Clear All" button (a
   new `clearLabel` prop), because their filters, not only a typed search, narrowed the list. The Court Calls log with
   a filter set says "No calls match these filters."
8. **Conversations.** The searched or sorted list is its own query, so the page's list (and the conversation opened
   first) never changes because of a search.
9. **Search the Court.** The Year sort reads the year from the printed case number (its last four digits). The
   search field follows the general rule (above 10 rows of the answer); Sort By is shown whenever the answer has more
   than one case. Its placeholder reads "Case number, CNR or party", the texts a result row shows.
10. **State dashboard, By Department.** The Compliance column ("due soon / overdue") sorts by the overdue count.
11. **Reports.** `find` is kept in the address beside the report's parameters and is left out of the form's reset key,
    the API query and both downloads. A section's no-match state is shown under its title.
12. **Court Calls service list.** Court Service offers the High Court services of the call log (sent as their `api`
    key, which the server reads as the service's path); the District Court services are not in the filter yet.
13. **A shared table.** The browser-searched tables (Designations, the two tracking-summary tables, By Department) use a
    new kit `BrowserTable`, and the pages that reset to the first page on a new search or order use a small
    `useKeyedOffset` hook in place of an effect.
14. **Tests.** The frontend tests of round 3 for Designations, Admin Tickets, the Offices tree, the Department Hearings
    agenda, the tracking summary, By Department, Search the Court and the Court Calls log are in one new file,
    `frontend/src/components/listSearchAdmin.test.tsx`; the Reports, Audit Log, View Cause List, Possible Duplicates
    and Conversations tests are in their existing files. The uicheck run of the four new states is the integrator's
    (runbook section 16).

### Fix round (26 Dec 2026): the integrator's screen check and the reviewer's advisories

15. **The Assistant page's columns.** `.column` in `assistant.module.css` gets `grid-template-columns: minmax(0, 1fr)`
    (as `.caseGrid` and `.pageGrid`), so the Conversations toolbar's Sort By select shrinks inside the 232 px column
    instead of widening the column's auto track past it, which drew the Conversations and Precedent Notes cards over
    the conversation (uicheck `gutter` at 375 px, `tight-gap` at 1024 and 1280 px). In that narrow column the select's
    default text is cut at its edge, as any native select narrower than its words. The Precedent Notes card's list
    (`.list` in `precedent.module.css`) gets the same one track, so a long state badge is cut by the kit's badge rule
    instead of spilling past the card now that the column no longer widens. The layout signature was regenerated for
    these two rules.
16. **Court Calls' Failed Only** is the kit's `CheckField inline` (the checkbox alignment rule), on the Court Service
    box's line.
17. **Admin Tickets' Age header** carries `aria-sort` for the default order (Oldest First, `defaultSort` `opened`
    `asc`) and its first click asks for Newest First (`firstDir: "desc"`); this refines deviation 4.
18. **A request with no item rows** answers `total_all` (0) whenever `q` is sent, as the API reference says; no
    wording changed.
19. **The tests of A5, A6 and the Users list** are in `listSearchAdmin.test.tsx` (Change Exceptions, Users) and
    `admin/userDetails.test.tsx` (the Functions tab), beside deviation 14's file.
