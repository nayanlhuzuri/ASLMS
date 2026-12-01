# Design: An "updating" state on every filtered screen, and the Insights headline without State Cases

```
slug: filter-loading
status: approved
author: main session (from the owner's instructions)
date: 2026-11-27
approved_by: owner on 2026-11-27
```

## Context
Backlog row 286. On 27 Nov 2026 the owner, looking at the Insights page, made two observations:

> "whenever i click on one of these filters or maybe any other dynamic click filters, theres some time taken to load
> the data. but there's no loading animation. so i would want that as that lets the user know that the filter is
> being applied and the data is loading."
>
> "what is this cases and state cases filter because both shows the same data."

**Today.** Two behaviours exist after a filter, tab, sort, search or page change:
- Eleven components keep the earlier rows or figures on screen while the new ones load (React Query
  `placeholderData: keepPreviousData`) and show nothing to say an update is under way: `InsightsPage.tsx`
  (headline, charts and accountability, after a debounce of `OVERVIEW_DEBOUNCE_MS`), `insights/CaseList.tsx`,
  `alerts/AlertList.tsx`, `calendar/DepartmentHearings.tsx`, `calendar/MyCalendar.tsx`, `case/Documents.tsx`,
  `files/Held.tsx`, `files/Sent.tsx`, `nextdates/ReviewList.tsx`, `workflow/CaseAlerts.tsx` and
  `workflow/CustodyDialogs.tsx`.
- The other filtered lists (among them Case Inbox My Cases and Department, Case Claim's Recommended, Pool and
  Transfers, Search and Text Search, Cause List, Audit Log, Users, Tickets, Department Mapping's lists, Insights
  Groups, System Health's console) drop their content and show the kit's `Loading` skeleton on every change, so the
  page jumps and the place the user was looking at disappears.

**The State Cases tile.** The headline figure State Cases (row 259, decision 22) mirrors the State Cases Only switch,
which is on by default (`stateOnlyOf`), so Cases already counts only State cases and the two figures are always
equal. A selected figure always equals Cases by nature (every case shown matches it); that is expected once it is
explained, but State Cases is selected by default, so it reads as a duplicate on every visit.

The owner chose (27 Nov 2026): **remove the State Cases tile** (the switch already controls it, and Cases says what it
counts) and **build now on a parallel track** beside row 283, merged after it.

## Decisions
1. **One "updating" state in the kit.** A new kit piece (for example `Updating` / `useUpdating` in
   `components/ui/feedback.tsx`, names the developer's) wraps an area whose data is being fetched again with earlier
   content on screen:
   - a thin bar along the top edge of the area, moving (an indeterminate sweep in the motion tokens), in the accent
     tone of the navy-and-cream palette;
   - the earlier content dimmed (opacity about 0.55) and not clickable while it is stale (`pointer-events: none`
     on the content only; the filters themselves stay usable so a second click is never blocked);
   - `aria-busy="true"` on the area and a visually hidden polite status "Updating…" (one message in
     `messages.ts`), announced once per update, not on every frame;
   - shown only when the fetch takes longer than about 150 ms, and then for at least about 300 ms, so a fast answer
     never flickers;
   - under `prefers-reduced-motion: reduce` the bar is shown still (no sweep) and the dimming has no transition.
   It is driven by React Query's state (`isFetching` with `isPlaceholderData`, or the equivalent), never by a timer
   of its own, and it ends on success and on error (an error shows the existing `ErrorBanner` as today).
2. **Every filtered screen keeps its content and shows the updating state.** Each list, figure set or chart whose
   query key changes on a filter, tab, sort, search word, date or page change keeps its earlier content
   (`keepPreviousData`) and shows decision 1's state, in place of dropping to the skeleton. The `Loading` skeleton
   stays for the **first** load only (nothing on screen yet). This covers the eleven components above and the lists
   in the second group; the developer lists every screen changed in the Deviations. Dialogs and one-off panels that
   load once (a case modal opening, an export dialog) keep their skeleton.
3. **Insights: the debounce shows too.** On Insights the updating state starts at the click (when the filters
   change), not when the debounced request is sent, so the pause before the request is covered as well. The headline,
   the charts, the accountability section and the case list each show it on their own area.
4. **Insights: no State Cases tile.** The headline shows five figures: Cases, Contempt Cases, Over 5 Years, Hearing in
   Next 7 Days, Not Claimed by Any Department. The Cases figure says what it counts: "Cases (State Cases Only)" while
   the switch is on and "Cases (All Cases)" while it is off (two messages; the switch's own label and hint are
   unchanged). `state_cases` leaves `HEADLINE_ORDER` and `HEADLINE_FILTERS`; the API's `headline.state_cases` field
   stays (no API change) and is simply not drawn. The hidden hint under the heading gains one sentence: a selected
   figure shows the same number as Cases, because every case shown then matches it. The Excel and PDF exports are
   unchanged.

## Data, Services, API, Jobs
None. Frontend only, no migration, no API change.

## Tests
- Kit: the updating state renders the bar, dims the content and sets `aria-busy` only while fetching with earlier
  content; it waits about 150 ms before showing and stays about 300 ms once shown (fake timers); it announces
  "Updating…" once; under reduced motion the bar has no animation; it clears on error.
- A guard test (source scan, as the existing kit guards): every component that uses `keepPreviousData` renders the
  kit's updating state, so a new filtered screen cannot leave it out.
- Screens: for Insights, the Case Inbox, Search and the Alerts list, a filter change keeps the earlier rows on screen,
  shows the updating state, then shows the new rows (no skeleton after the first load).
- Insights: five headline figures in order, no State Cases; the Cases label follows the switch; clicking a figure
  still sets and clears its filter.
- `npm run lint`, `npm run typecheck`, `npm test` and the production build green; uicheck of the changed routes at
  375, 768, 1024 and 1280 px with 0 findings (on a private network with temporary images, runbook section 16); the
  layout signature regenerated if the kit's CSS changes it.

## Verification
1. The suites, the build and uicheck green, as above.
2. The owner clicks filters on Insights, the Case Inbox, Search and the Alerts list and sees the bar and the dimmed
   content until the new data arrives; the Insights headline shows five figures with Cases saying what it counts.

## Open questions
None. The owner's two choices of 27 Nov 2026 settle the scope.

## Deviations
(Recorded by the developer while building, 27 Nov 2026.)

1. **Where the kit piece lives.** `components/ui/updating.tsx` and `updating.module.css`, not `feedback.tsx`, so
   `feedback.tsx` stays under about 600 lines. Exports: `Updating` (the wrapper; `active`, `className` for the content
   box, `interactive`), `useUpdating(active)`, `isUpdating(...queries)` (fetching with placeholder data),
   `keepPreviousWithin(key, parts)` (deviation 5), `UPDATING_DELAY_MS` = 150 and `UPDATING_MIN_MS` = 300. The message is
   `T.updating` = "Updating…". The bar is the orange marker tone (`--mark` sweeping on `--mark-soft`, 3 px, out of the
   flow); `color: var(--on-mark)` is set on the sweep only to satisfy the orange-fill guard (it holds no text). Under
   reduced motion the bar stands still across the whole edge (`data-still`, and a CSS fallback). The layout signature
   was regenerated for the new stylesheet.
2. **The status text comes with the state.** The visually hidden polite "Updating…" is put in when the state shows and
   taken out when it ends, as the kit's `Loading` does, rather than an always-present empty live region: an empty
   `role="status"` on every list would also be found by the many existing `getByRole("status")` checks. It is one
   element per update, announced once (tested).
3. **Content that is itself a filter stays clickable.** On Insights the headline figures and the bars of the charts
   and the accountability section are the filters, so they are dimmed but keep their clicks (`interactive`), as
   decision 1 keeps the filters usable; the case list is not clickable while stale. My Calendar's month grid picks the
   day, so it is `interactive` too; the day's agenda beside it is not. The Insights notes line above the figures is not
   dimmed.
4. **Paging buttons are part of the content.** In most lists the Pagination sits with the rows, so it is dimmed and not
   clickable during the update (a second page click waits for the first page). The filter bars, tabs, search boxes,
   sort controls and switches are all outside the dimmed area.
5. **Earlier data only within the same subject.** Where a list belongs to one case, one name, one report, one collect
   request or one court API, `keepPreviousWithin` keeps the earlier page only when the earlier key is the same subject,
   so another case's notes (for example) are never shown as this one's: the case tabs (Hearings and Listings, Notes,
   Orders, Parties, Timeline, Next Date history, the notes trail of the remarks panel, the Custody tab's movement
   record through `useJourney(..., { keepPrevious: true })`, the case modal's Orders), Department Mapping's cases of a
   searched name, Reports (per report), Data Collection's Show Items panel (per request) and the System Health console's
   History tab (per API, refreshed after a Send).
6. **Nothing acts on the earlier rows.** Search opens a single answer's case only from the answer on screen
   (`!isPlaceholderData`), never from the earlier search's rows; the Audit Log's More Rows, Recommended From Cause Lists'
   next page and the notes trail's Show More wait for the new list; Reports offer the Excel and PDF downloads only once
   the report on screen is the one asked for; Text Search and the Audit Log show results only while their query may
   run (three letters; no address problem), so a kept answer never shows for a query that is not sent.
7. **Cause List.** The day (`useCauselistDay`) and its entries (`useCauselistEntries`) take `{ keepPrevious: true }` on
   this screen only (the View Cause List dialog keeps its skeleton), so a date, bench, word, Show or page change dims the
   area under the filters in place of the skeleton; the date bar above shows the new date at once.
8. **The guard** (`components/ui/updatingGuard.test.ts`) checks that every component with
   `placeholderData: keepPreviousData` or `keepPreviousWithin(` renders `<Updating active=…>`, and that every component
   reading `isUpdating(` keeps its earlier data (a hook option `keepPrevious` counts).
9. **Screens changed.** Kept-content screens given the state (decision 2, first group): Insights (headline, charts,
   accountability, case list), the Alerts list, My Calendar, the Department hearing calendar, the case Documents tab
   (per group), With Me (held) and Sent by Me, Next Dates to review, the case Alerts tab, and Send File's people list.
   Skeleton screens moved to kept content with the state (second group): Case Inbox My Cases and Department; Case
   Claim's Recommended, Pool and Transfers; Search and Text Search; the Cause List; the Audit Log; Users; Tickets;
   Department Mapping's counsel codes, Recommended From Cause Lists, keywords and name patterns, watchlist, court-search
   names and a name's cases, and the scoring history; the System Health console's History tab; Reports; Data
   Collection's Failed Fetches, Possible Duplicates, the three Data Gaps lists and Show Items; the case tabs of
   deviation 5; the Offices tree (Include Inactive); the dashboard's department section (Choose Department).
10. **Left on the skeleton, each for its reason.** Insights Groups: each tab (Subjects, Case Types) is mounted afresh
    with its own unsaved edits (`key={kind}`), and inside a tab nothing changes the query, so there is no earlier list
    of the same kind to keep. The Case Assistant's conversation lists: the scope tabs hold different conversations and
    the open conversation is picked from the list, so keeping another scope's list would open the wrong one. Dialogs and
    panels that load once (the case details modal, View Cause List, a month's days, the export dialog, the full stored
    answer) and the User and Office pickers, which have their own "Searching…" line. Title Names' active and inactive
    lists are two fixed queries, so they never change key.
11. **Review fixes (27 Nov 2026).** (a) Cause List: the controls outside the dimmed area (Bench options, View Cause
    List, Lists Held, More Filters, the bench chooser and the modal) read only the day now chosen
    (`!day.isPlaceholderData`), so while the next day loads the button is disabled and the options are empty, as before
    `keepPrevious`, and the new date is never paired with the earlier day's bench; the dimmed area keeps the earlier
    day (tested). (b) The polite "Updating…" status is rendered beside the `aria-busy` element, inside a plain root
    `div`, never inside it, so it is not held back (kit test). (c) Stale content that is not `interactive` carries
    `inert` as well as `pointer-events: none`, so the keyboard no longer reaches the earlier rows; the Insights figures
    and bars and My Calendar's month grid stay reachable. `inert` is set in a layout effect: focus inside the content
    (a page button just pressed) is moved to the area (`tabindex="-1"`, no outline) before the content turns inert and
    given back when the update ends, or stays on the area if that element is gone (kit tests). The layout signature was
    regenerated for the two new rules (`.root`, `.area:focus`); nothing on screen moves.
