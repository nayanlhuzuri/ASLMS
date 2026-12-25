# Design: Data Collection redesign, round 4 — Update From the Court on the case

```
slug: case-update-from-court
status: approved
author: architect
date: 2026-10-26
approved_by: owner on 2026-10-26, as round 4 of the revised docs/design/data-collection-redesign.md
```

This is a pointer note. The whole design is **[data-collection-redesign.md](data-collection-redesign.md)**, section H
"Update From the Court on the case", approved by the owner on 26 Oct 2026. This cycle (row 177, branch
`feature/case-update-from-court`) builds **decisions 50-56** of that note, and only those, under its rules, API, tests and
verification. It builds after round 3 (row 174), whose one-case engine and priorities it uses.

- Build from that note's decisions 50-56 and the API, tests and Verification lines marked for round 4.
- Record any deviation of this round in a "Deviations, round 4" section of **this** note.

## Deviations, round 4

Developer, 24-25 Dec 2026. Where the note was silent, the smallest reasonable choice:

1. **The function's description** is the design's text shortened to the user-type pages' 120-character rule: "Fetch a
   case's details and missing order PDFs from the court at once; each use spends calls from the hourly allowance."
2. **`manual_entry`.** A case entered by hand with no CNR answers 409 `manual_entry` (the existing `dossier_ref` rule):
   it joins its court record only through This Is Our Case. The portal does not offer the button on such a case.
3. **Failed order PDFs.** Update From the Court also asks again for orders whose earlier fetch failed (set back to
   `pending`, as Fetch Again does); orders the court marked not available are asked again only through their own Try
   Again, so "Update" never spends calls on what the court has said it does not have.
4. **Fetch Order twice.** A Fetch Order of an order whose PDF row is still waiting or fetching for an earlier case-page
   request answers 200 with that request and `already_running: true`, like a second Update (decision 53).
5. **The court family.** `CaseUpdateOut` and the progress read carry the window of the case's own court family
   (`hc` or `dc`, design napix-window-per-family) and `limit_used_up`; the progress read also carries `kind`
   (`case` or `order`), `asked_at`, `details_fetched_at` and `window`, and takes an optional `request_id` so Fetch
   Order can follow its own request. All additive to the design's API table.
6. **Where the parts sit.** On the case page the notice is under the header's facts, without its "Case details not
   fetched yet" part: the existing not-fetched banner below the header already says it to every reader. The rail's
   card for the button is "Court Record", after Quick Actions. In the claim modal and the inbox side panel the notice
   and the button sit together in a "Court Record" block under the facts (the progress panel needs the width that the
   modal's fixed footer does not have); the side panel reads the case overview for it, only for a case the reader can
   open.
7. **Finish.** The toast "Case updated from the court." (the portal's confirmation toast, design portal-motion) in place
   of an inline flash notice; Fetch Order's toast "Order fetched from the court." only when the PDF arrived.
8. **Tests in one file.** The vitest cases of round 4 are in `components/case/courtUpdate.test.tsx` (rail, modal block,
   side panel, order rows), not spread over four files.
9. **Layout signature.** The new classes in `case.module.css` change `layout-signature.json`, regenerated with
   `UPDATE_LAYOUT_SIGNATURE=1` (design portal-navy-cream, decision 14).
10. **uicheck fixtures.** The four states are variants of the sample case (`e2e/fixtures/courtUpdate.ts`); by default the
    sample case's `court_data` is complete with no update running, so no other state draws a progress panel.
11. **Fetch Order on phones** is a medium button below 820 px: the kit's rule (uicheck `size`) keeps small buttons to
    list rows on a phone, and the order row is not one. From 820 px it is `sm` as the design says.
