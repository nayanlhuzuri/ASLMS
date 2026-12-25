# Design: Search and Sort, round 2 — sorting on the case lists

```
slug: list-search-case-lists
status: approved
author: architect
date: 2026-10-26
approved_by: owner on 2026-10-26, as round 2 of docs/design/list-search.md (approved with four rounds, decision 40)
```

This is a pointer note. The whole design is **[list-search.md](list-search.md)**, approved by the owner on 26 Oct
2026. This cycle (row 179, branch `feature/list-search-case-lists`) builds **round 2** of that note (section H, "Rounds"), and only
that, under its rules, API, tests and verification. It builds after round 1 has merged.

- Build from that note's decisions, API, tests and Verification lines marked for round 2.
- Record any deviation of this round in a "Deviations, round 2" section of **this** note.

## Deviations, round 2

Developer, 25 Dec 2026. Each is the smallest option where the note was silent or the portal had moved on since 26 Oct.

1. **The lists of today's portal.** The Case Inbox has four tabs since row 206 (With Me, My Cases, Sent by Me,
   Department), so C1 (Working On) and C5 (Pending Action) are now With Me, read from `GET /custody/held`, and C2 is My
   Cases on `GET /inbox/mine?view=all`. The server sorts follow the API table; the portal sorts the columns each list
   shows: Department (Case, Next Hearing), My Cases (Case, Next Hearing, Action by its due date), With Me (Case, Next
   Hearing, Action by its due date; the tracker's list without Next Hearing), Sent by Me (Case, Action by the leg's due
   date), Recommended (Case, Next Hearing, Match), Unclaimed Pool (Case, Next Hearing, Best Score), Transfers (Case,
   Requested), Next Dates to Enter (Case, Order, Next Date), Search (Case, plus Sort By), Inside Documents (Document by
   its date).
2. **`next_hearing` on `GET /custody/held`.** With Me took Working On's place and shows a Next Hearing column, so the
   held list also offers `next_hearing` (C1 offered it). Keys: `due` (default), `since`, `case_no`, `next_hearing`.
3. **Next Dates to Enter.** Since row 199 the review list is orders whose next date must be entered, ordered by the date
   to answer by, then the case. That stays its default ("Answer Deadline First"); the keys are `act_by`, `order_date`
   and `case_no` in place of `found`, `next_date` and `case_no` (no item carries a found date or a next date now).
4. **Keys offered by the API without a column.** `claimed` on `/inbox/claimed` and `/inbox/mine`, `disposed` on the
   Disposed view of `/inbox/mine`, `since` on `/custody/held`, `sent` on `/custody/sent` are in the API as the table
   lists, but no column of today's portal shows those dates, so the portal does not offer them (decision 36: a sort only
   on a shown column). `/inbox/mine`'s `due` is the caller's own due date (the custody row while the caller holds it
   with an action), the only due date My Cases shows; `claimed` is the case's active primary claim date.
5. **Tie-breakers on the row's own id.** Lists whose rows are not cases end on the row's id: `Recommendation.id`,
   `CaseOwnership.id` (Department), `OwnershipTransfer.id`, `CustodyHistory.id` (Sent by Me), `Alert.id`, the review
   item's id, `Document.id`; case lists end on `Case.id` (the held list on its case id, one custody row per case).
   A default order keeps its own keys and gains the tie-breaker after them.
6. **Search: Sort By always shows.** The search results show the next hearing and the year inside the case cell, not as
   columns, so `/search` shows the Sort By select at every width (Next Hearing, Case Number, Year) as decision 33 does
   for lists that are not tables; the Case header sorts by number. The year's directions read "Oldest Year First" and
   "Newest Year First". The Alerts list is not a table, so its Sort By (Raised On, Due) always shows too.
7. **One order line per list.** Each sorted list draws a `ListToolbar` named "List Order" above its table with the
   order line ("Order: …" or "Sorted by …" with Default Order) and, while the table is drawn as cards, the Sort By
   select (`components/filters/ListOrder.tsx`); the sort lives in the address through `useUrlSort`
   (`lib/useListState.ts`), which leaves the Words to the filter form. A column whose sort is named apart from its
   header (the Action column sorts by its Due Date, the Case column by Case Number) sets `sort.label`, a new optional
   field of the kit's `ColumnSort`.
8. **Default names.** Department and My Cases: "Active First, Then Next Hearing" ("Newest Closure First" under Closed);
   With Me: "Due Date First"; Sent by Me: "Overdue First" ("Newest First" with Show Earlier); Recommended and the
   searches: "Best Match First"; the pool and Search without words: "Next Hearing First"; Transfers and Alerts: "Newest
   First"; Next Dates to Enter: "Answer Deadline First". The header of the default column carries `aria-sort` only where
   the default is exactly that column's order (With Me, Sent by Me still out, the pool, Transfers, Next Dates).
9. **Tests.** `tests/db/test_case_list_sort.py` walks pages of 2 (not 7: each list holds 5 to 11 rows in the test
   world) for every endpoint, key and direction; `/cases/search` is checked with `visible_only=true`, since the search
   lists every matching case by design and marks the hidden ones.
10. **Search orders a hidden case by the date it shows (review fix).** `GET /cases/search` lists cases the caller
    cannot open (`visible_only=false`), whose row blanks a department's own next hearing (`manual` or `confirmed`,
    `next_hearing.court_public`). Ordering by the raw `cases.next_hearing_on` placed such a case among the dated rows
    and so told its date to within a day (decision 36). The search now orders by the date each row shows,
    `CASE WHEN visible OR next_hearing_basis NOT IN ('manual','confirmed') THEN next_hearing_on END`
    (`case_search.shown_next_hearing`), for the `next_hearing` key and for the default order's next-hearing step
    (with words after the rank; for number and CNR searches first); `visible_only=true` and `GET /cases`, whose rows
    are all visible, keep the plain column. The other case lists hold only cases the caller may open and are
    unchanged. Test: `test_search_orders_a_hidden_case_by_the_date_it_shows` with `visible_only=false`, both
    directions and the default order.
