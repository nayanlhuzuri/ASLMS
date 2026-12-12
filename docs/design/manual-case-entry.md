# Design: Cases entered by hand for any court, looked up in NAPIX first

```
slug: manual-case-entry
status: approved
author: architect
date: 2026-12-05
approved_by: owner on 2026-12-05 (as written, with the four design choices confirmed: the scanned and never-stored Excel sheet, the case-type master and one Current Status batch inside the ~10-call live check, district courts numbered on their est_code, cases.enter_bulk for Department Administrators by default)
```

## Context

**What the owner asked for (5 Dec 2026, condensed).** "I have been focusing only on the High Court. Now I want
other courts too. Until now the application recommended cases from what is available, and I claimed them. Now I
want a way for users to enter cases. The user enters the case details by hand. If the case is in NAPIX, the
application recommends it; otherwise it goes in as a manual entry. Design it from the case-detail fields the NAPIX
APIs provide." The owner took 22 decisions on the same day (listed under Decisions, part A). They bind this design.

**Plan conflict (deviation, to be recorded in the decisions log).** `docs/Legal_Case_Monitoring_Portal_Plan.docx`
has no manual case entry. It names only the Gauhati High Court as the court ASLMS follows, and it treats the
District Court APIs as a later Phase 3. This feature is the owner's change of plan of 5 Dec 2026:
- it brings in the Assam district courts, the Supreme Court of India, tribunals and other forums;
- it adds a path where an officer creates the case, alongside the NAPIX pipeline.

The plan stays the source of truth for everything else. Recommend-and-claim, visibility, audit, the AI rules and
"NAPIX only through `integration/napix/`" are all kept, and the decisions below say how. The entries for the
decisions log are listed at the end of part B.

**What is in place.**
- **The High Court pipeline.** Cause lists, dossiers, Current Status, orders, the nightly rolling refresh
  (row 238) and court searches (`POST /cases/search-court`; kinds `cnr`, `case_number`, `filing`, `party` and
  `advocate`, at the principal seat `GAHC01` only).
- **Answering searches locally.** `court_search.answer_locally` answers from held cases before any guard
  (row 120).
- **Recommend-and-claim.** `services/ownership.py` and `services/matching.py`.
- **Provisional rows and duplicates** (`services/case_dedupe.py`):
  - the case number key;
  - provisional adoption;
  - merge only when there are no portal records;
  - court duplicates.
- **Custody, notes, documents and alerts**, which work on any case with an owner.
- **The District Court live check (row 222).** 17 calls, done 3 Nov 2026, report
  `docs/reports/2026-11-03-district-court-live-check.md`:
  - the subscription covers the `dc-*` APIs;
  - the District Court allowance (1,000 calls an hour) is separate from the High Court's, and ASLMS's alone (owner,
    5 Nov 2026);
  - "no record" (628) arrives as HTTP 400 with an encrypted status, and the client raises on it before reading the
    body (report, open point 5);
  - the `response_token` never matched on a District Court answer;
  - Search by Case Number, Search by Filing Number and the Case Type master have never been called live.
- **Row 224 `napix-window-per-family`** is approved but not built. Until it is, a District Court call would move
  the High Court quota window.

**What the data model cannot do today.**
- `courts.est_code` is `NOT NULL` and `court_level` is only `hc` / `dc`, so a forum without an eCourts code has no
  row.
- `case_types` needs a NAPIX code.
- `cases.first_seen_source` has no `manual`.
- `orders.order_no` must be a NAPIX number.
- No District Court field has a schema home yet: no coverage entry and no column for `ci_cri`, `court_no`, the
  `hide_*` flags, advocate codes or `processes`.
- A provisional row (no CNR) is adopted or merged automatically by number (`find_provisional`, `check_case`). For a
  case entered by hand, that would attach court data without the holder's confirmation (owner decision 9).

**What this does not cover.**
- Daily District Court cause lists (owner decision 18).
- District courts outside Assam, and High Courts other than Gauhati in NAPIX (manual only, decision 14).
- Caveats (row 225).
- OCR of scanned uploaded orders (row 96).
- The real SourceTrace connector (row 36).
- The user guides (a separate guides row, after round 5).

## Decisions

### A. The owner's decisions of 5 Dec 2026 (binding, numbered as given)

1. **Courts.**
   - In scope: the Gauhati High Court; the district courts of Assam; the Supreme Court of India; tribunals and
     other forums (CAT, the Assam Administrative Tribunal, consumer commissions, NGT, and others).
   - District courts are Assam only.
2. **Who enters.** A new grantable function `cases.enter`. By default it is on for Department Administrators and
   dealing officers (the Department Officer type). It can be changed per user type and per user like every other
   function (seed).
3. **Found in NAPIX.** The court's record is shown beside what the officer typed, and the officer confirms. The
   full record is then fetched and the case is claimed. The typed values are kept only as the entry record.
4. **Not found.** The case is saved as a **Manual Entry**, with the same full workflow (custody, notes, documents,
   alerts) and a Manual Entry badge on the case page. People enter its hearings and orders.
5. **Court list.**
   - The Super Administrator keeps the court list in Administration.
   - It is seeded with the Supreme Court, the Gauhati High Court and its benches, and the Assam district court
     establishments **from NAPIX code lists** (all of the roughly 250 Assam establishments NAPIX lists, including
     the tribunals and special courts in those lists).
   - The Super Administrator adds or deactivates non-NAPIX forums and gives each a case-number code.
   - No establishment code is ever invented. Non-NAPIX forums have none.
6. **Minimum to save.** Court + case type + number + year, **or** a CNR. Everything else is optional and can be
   added later.
7. **Optional entry fields, in four groups:**
   - parties, and our side (the State or department as petitioner, respondent or proforma party);
   - dates (filing, next hearing with purpose, decision if disposed);
   - subject, and the Insights grouping or category, so the case appears in Insights and reports;
   - advocates (ours and the other side's, with a counsel code where there is one).
8. **Re-check of manual cases of NAPIX-covered courts.** Only the High Court and the Assam district courts, never
   the Supreme Court or tribunals: daily for 30 days, then weekly.
9. **Linking when found later.** ASLMS alerts the case holder. On the holder's confirmation:
   - the manual case becomes the court case, keeping the same ASLMS number, notes, custody and documents;
   - court fields replace the typed ones;
   - the typed values stay in the entry history.
10. **Updates for courts NAPIX cannot see.**
    - After each hearing, the case holder enters the next date and the outcome, and uploads order PDFs
      (virus-scanned).
    - Alerts work from these dates.
    - If a hearing date passes and no next date has been entered, the holder gets a reminder.
11. **Corrections.**
    - Hand-entered values can be corrected, with full history: every change is a new version plus an audit row, and
      nothing is deleted.
    - Fields fetched from the court can never be changed by hand.
12. **Duplicates.**
    - If the same CNR, or the same court + case type + number + year, is already held by another department, ASLMS
      stops and shows who holds it. No second record is made.
    - The officer can then use the existing transfer and joint-holding actions.
13. **Claim.**
    - Saving the entry, or confirming a NAPIX match, **is the officer's own claim** for their department. It is
      written with the officer as claimant and audited, exactly like Claim in Case Claim.
    - The engine never assigns.
14. **High Court lookups.**
    - All four seats of the Gauhati High Court: the principal seat `GAHC01` and the Kohima, Aizawl and Itanagar
      benches `GAHC02`–`GAHC04`, from the bench master.
    - Other High Courts are manual only.
15. **District Court live check.**
    - About 10 calls to Search by Case Number and Search by Filing Number, neither of which has been called live.
    - Run once, with the court-data switch set for that run, and logged like every call.
    - Results saved as samples under `docs/specs/samples/dc/`.
    - No field is guessed before then.
16. **Case chain.**
    - Officers may link a case to the earlier or later stage of the same dispute (district court → High Court →
      Supreme Court).
    - The case page shows the chain.
    - NAPIX lower-court fields are offered as suggestions.
17. **Case types.**
    - For the Supreme Court and tribunals: one list per forum, kept by the Super Administrator and starting empty.
      Officers pick from it, and a missing type is asked for through a General Request (rows 287 and 288).
    - High Court and district court types come from the NAPIX case-type masters.
18. **District court refresh.**
    - Entered district cases that NAPIX found are kept up to date by the nightly refresh and Current Status, within
      the separate District Court allowance.
    - So row 224 must be built first.
    - Daily cause-list collection is **not** extended to district courts.
19. **Uploaded orders of manual cases** count as court orders when uploaded with the Court Order type and an order
    date:
    - the Case Assistant, the research index and, later, SourceTrace can read them;
    - they are labelled "Uploaded by <office>";
    - notes and internal documents stay excluded.
20. **Entry points.**
    - An Enter a Case button on Case Inbox.
    - "Not Found? Enter This Case" on Search, with the searched values filled in.
    - Bulk entry from an Excel sheet (a department's case register): a dry run, then one audited apply, with each row
      looked up in NAPIX.
21. **NAPIX unavailable** (switch off, unreachable, allowance used, busy):
    - the case is saved and claimed as a manual entry;
    - the officer is told the court system could not be checked now;
    - the re-check finds the case later.
22. **Build order.** Next after row 252, with row 224 first.

### B. Design decisions

#### Courts and forums

23. **One `courts` table for every court and forum, with a NAPIX family.** `courts` gains:
    - `napix_family` (`hc` / `dc` / NULL). A row with a family is synced from NAPIX and keeps its `est_code`. A row
      without one is a forum the Super Administrator keeps. Its `est_code` is NULL.
    - `court_level` values `sc`, `tribunal` and `other`, next to `hc` and `dc`.
    - The District Court place columns.

    Every reader that joins `courts` works unchanged: reference numbers, visibility, filters, reports, Insights,
    alerts.

    *Alternative:* a separate `forums` table, with `cases.forum_id` beside `court_id`. Every reader would need two
    paths, and `cases.court_id` would have to become nullable. Rejected.

    This amends DB_STANDARD §0 rule 2 ("court masters are synced, never typed") to: "court masters with a NAPIX
    family are synced, never typed; rows without one are kept by the Super Administrator". That needs
    **DB_STANDARD v1.6**, which is part of round 2.
24. **The levels and the families are tied together.**
    - `dc` rows always have the `dc` family. District courts come only from NAPIX (owner decisions 1 and 5), and the
      Super Administrator cannot type one.
    - A High Court other than Gauhati is a forum of level `hc` with no family (owner decision 14).
    - The Supreme Court is the seeded forum `SCI` (level `sc`; the decisions log reserves the code).
    - CAT, the Assam Administrative Tribunal, NGT, the consumer commissions and the like are level `tribunal`.
    - Anything else is level `other`.
25. **Case numbers of the new courts.**
    - **District court establishments** use their NAPIX `est_code` as the case-number code: an `ASKM01` case is
      `ASLMS/ASKM01/CASE/2026/000001`. This is the court's own identifier, not one ASLMS invents, and it fits
      `ck_courts_ref_code_format` and `ck_cases_ref_no_court`. Each establishment is a court of its own under the
      exclusion `ex_courts_ref_code_one_court`, because District Court rows have no `high_court_id`. The DC master
      sync writes `ref_code = est_code`. It skips and reports an establishment whose code equals an office code or
      another court's code; it never makes one up.
    - **The Supreme Court** uses `SCI`.
    - **Each forum** gets the code the Super Administrator gives it when adding it: 2 to 10 capitals or digits,
      starting with a letter, not `GOA`, not equal to any office or court code. The code cannot be changed after the
      first case uses it (the number is never changed, DB_STANDARD §3).

    *Alternative:* one code per district (`KMM`). That needs a grouping column for the exclusion and a code ASLMS
    would have to choose. Rejected.
26. **Case types of forums go into `case_types`.**
    - Rows get `source = admin` and `case_type_code` NULL. The partial unique on (court, lower(short name)) keeps the
      list free of repeats.
    - `cases.case_type_id`, the duplicate number key, Insights' kind-of-case lines (`insight_case_type_groups`) and
      every filter keep working.
    - The Super Administrator places a forum's types in Insights kinds on the existing Insights Groups screen.
    - Admin rows are allowed only on courts without a family (a service rule, tested).
    - NAPIX rows stay sync-only.
27. **Seeding the court list.**
    - **The Supreme Court** comes from `aslms seed` (reference data).
    - **The Gauhati High Court seats** already exist from the bench master sync.
    - **The Assam district courts** come from new masters in the existing masters sync. Behind the court-data switch,
      through the queue and logged, the sync calls:
      - `dc-state` (1 call; it sets `states.dc_state_code`, Assam = 18);
      - `dc-district` for Assam (1 call);
      - `dc-court-complex` per district (34 calls);
      - `dc-casetype-master` per establishment (about 250 calls).

      That is about 286 District Court calls in the DC allowance, run weekly on Sunday.
    - **Districts.** A District Court district is linked to an existing `districts` row only by exact name (case and
      spacing ignored). Otherwise `courts.district_id` stays NULL and the DC code and name are kept as given (the
      coverage addendum rule: never guessed). Majuli's `ASJR06` is stored under the complex where it was listed.
    - **Missing case types.** The form can still use the CNR while an establishment has no case types loaded. The
      Super Administrator can queue that court's case-type master with "Load Case Types".
    - **The other High Court seats.** The High Court case-type master is also synced for `GAHC02`–`GAHC04`
      (3 High Court calls) so all four seats can be searched.

#### Entering a case

28. **`cases.enter` carries the claim of the case entered.**
    - The Department Officer type does not hold `cases.claim` by default (`access_seed.py`), yet the owner wants
      dealing officers to enter cases, and entering is their claim (owner decisions 2 and 13). So
      `ownership.claim` gains a keyword `via_entry`, which checks `cases.enter` in the acting membership in place of
      `cases.claim`.
    - Everything else is the existing claim: the `case_ownership` row with the officer's snapshot, `ownership.claim`
      audited with `via: "entry"`, the `claimed` event, closed recommendations, the custody leg `claimed`.
    - `cases.enter` grants no claim of any other case.
    - **How recommend-and-claim stays intact:**
      - the engine never writes ownership;
      - the claim is always a person's explicit act for their own department;
      - a case claimed this way never returns to the pool;
      - the bands (≥ 0.85, 0.50–0.85, < 0.50) and the Super Administrator's weights are untouched.
29. **The file starts with the person who entered it.** The claim's custody leg goes to the entering officer's
    membership, unless the officer uses Assign Now (Optional), which needs `cases.allot`, as in the claim dialogs.
    *Alternative:* the leg rests at the department's office, as a Case Claim claim does. The officer who has just
    entered the case would then have to ask for the file. Rejected.
30. **A lookup comes first and is a court search.**
    - `POST /case-entries/lookup` always checks locally first, with no guard and no call:
      - the CNR, or the number key in that court, among held cases;
      - any held manual entry with the same number key or typed CNR.
    - Only if nothing is held does it search NAPIX, by the court's family. The order of searches is in Services
      ("The matching flow").
    - A NAPIX lookup is a court search in every respect:
      - it passes `court_search.guard`, applied per family once row 224 is built;
      - it counts in the person's hourly search limit;
      - it stores what the court returns through `store_search_rows` and `fetch_dossier`, so the found case exists
        as an unclaimed court case scored by the engine;
      - it writes one `case.search_court` audit row with `via: "entry"`.
    - The same person's identical court search of the last 30 minutes is reused. "Not Found? Enter This Case" on
      Search therefore costs no second call.
31. **"Recommended" and "claimed" are kept apart on the comparison screen.**
    - The found court record carries whatever the engine scored for the acting department. "Recommended for your
      department: Strong match" (or Possible match) is shown when there is a band; nothing is shown below 0.50.
    - The officer's **Confirm and Claim** is the claim.
    - If the officer leaves without confirming, the found case stays an unclaimed court case like any search
      result. The engine may recommend it to any department, and nothing is assigned.
32. **Duplicates stop the entry (owner decision 12).** The lookup and the save (again, under the case number lock)
    look for a case with the same CNR, or the same court + case type + number + year, or the same filing key, whether
    it is a court case or a manual entry:
    - **held by another department:** `held_elsewhere`. The response gives the holding department, the ASLMS number
      and the holder's office (a case summary, which every reader may see), and no second record is made;
    - **held by the officer's own department:** `already_held`, with Open Case;
    - **unclaimed:** `found`. The officer confirms and claims as in decision 31.
33. **"Ask the Holding Department".** The duplicate screen offers one small new action. It sends an `ownership`
    alert, with the asker's remark of 10 to 500 characters, to the holding department's administrator and to the
    custody holder. The alert asks them to suggest the case to the asker's department (joint holding, an existing
    action) or to transfer it (an existing action). It is audited as `case_entry.ask_holder`. It moves nothing.
    *Alternative:* show only the holder, and leave the officers to telephone each other.
34. **A typed CNR is never stored as the case's CNR.**
    - `cases.cnr` is set only from the court ("never fabricate identifiers").
    - A CNR the officer types that the court did not confirm is kept as `case_entries.typed_cnr`. It is unique among
      open manual entries, and the re-check uses it.
    - A typed CNR must match the CNR pattern and begin with the chosen court's `est_code`. ASLMS proposes the court
      from the prefix.
    - CNR entry is offered only for High Court seats and Assam district courts.
35. **The case's own number fields hold the typed number while the case is manual.**
    - The manual case's `court_id`, `case_type_id`, `reg_no`, `reg_year` (or `filing_no` and `filing_year` when the
      officer marks the number as a filing number) and `case_no_text` are written from the entry.
    - `case_no_text` is composed as `<short type>/<number>/<year>`, or taken from the optional "Number as Printed",
      and labelled "As Entered" on the page.
    - So the number key, local search and every list find the case.
    - `first_seen_source = manual`. `is_provisional` stays true (no dossier).
36. **Typed details are projected into the case tables while the case is manual.**
    - The current entry version writes `petitioner_summary` and `respondent_summary`, `case_parties`,
      `case_advocates` (our side from "our side"), `status`, `filing_date`, `disposal_date` and `disposal_nature`,
      `next_purpose`, and a manual `next_dates` row for the next hearing. The case page, the Case Inbox, alerts,
      reports and the hearing calendar therefore work unchanged.
    - When the case is linked to the court record, the dossier apply overwrites these columns. Typed parties and
      advocates the court does not list get `is_current = false` (the existing upsert). The typed values stay in the
      entry versions.
    - Subject, our side and the Insights group are entry-only fields. They stay editable after linking, because they
      are not court fields.
37. **Manual cases are never adopted or merged automatically.**
    - `case_dedupe.find_provisional`, `check_case` and the sweep leave out rows with `first_seen_source = manual`. So
      do `napix_admin.dossier_ref` and `_queue_court_refresh`, which return `manual_entry` and queue nothing.
    - A court row with the number key of an open manual entry raises a link candidate instead (decision 39).
38. **Corrections keep everything (owner decision 11).**
    - Edit Entry writes a new `case_entry_versions` row (kind `corrected`, the changed fields, a required reason of 5
      to 500 characters) and one `case_entry.corrected` audit row with before and after. It re-projects decision 36.
    - On a linked case only the entry-only fields can be edited. Any other field answers 409 `court_field`.
    - Nothing is deleted. Correcting the court, type, number or year of a manual case runs the duplicate check again,
      and the ASLMS number does not change.

#### Linking a case found later

39. **How a later court record becomes a link candidate.** A candidate (`case_entry_matches`, status `open`) comes
    from either:
    - the re-check (decision 41) finding the court record. The search response is kept verbatim as every response
      is, but no case row is created from it;
    - the pipeline (a High Court cause list, a search or discovery) creating or resolving a court row with the same
      court and number key. The rule runs inside `case_dedupe.check_cases`, which every store and apply already
      calls.

    One `entry_match` alert ("Court Record Found") goes to the custody holder and the owning department's officers
    who hold `cases.enter`.

    **While a candidate is open, the court row is held back from the pool:**
    - the matching engine does not recommend it;
    - the `pool` visibility basis leaves it out.

    This keeps a second department from claiming the same dispute while the holder decides. A rejected CNR is never
    proposed again for that entry.
40. **Confirming the link (owner decision 9).** The holder confirms with **This Is Our Case**. In one transaction,
    under the case lock:
    - **No court row exists:** the manual case takes the CNR (as `case_dedupe.adopt` does), and one `dossier` row
      for it is queued in the `request` lane.
    - **A court row exists that has never been owned and holds no portal record** (`case_dedupe.portal_records`):
      - the court row is merged into the manual case with the merge steps of `merge_provisional`, run in reverse
        direction: cause-list entries re-pointed, links moved, recommendations expired, scores removed, the court
        row's CNR cleared and `merged_into_case_id` set;
      - the manual case takes the CNR;
      - the dossier is queued.
      Order PDFs are content-addressed, so the stored files are reused.
    - **A court row exists that is owned or holds portal records:** nothing moves. The candidate's result is
      `held_elsewhere`, the pair joins Possible Duplicates (`source_failures` `case_duplicate`), and the holder
      sees who holds the court record and can use the existing actions (decision 33).

    When the dossier applies, the entry becomes `court`, the version `court_linked` is written (holding the typed
    values as they stood), re-checks stop, and the audit row `case_entry.linked` and the event
    `court_record_linked` are written. Ownership and custody do not change. Rejecting needs a remark and writes `case_entry.match_rejected`.

    *Alternative:* link automatically when the number matches. That breaks owner decision 9, and a mistyped number
    would attach the wrong court record. Rejected.
41. **The re-check ladder (owner decision 8).**
    - It applies to entries in state `manual` whose court has a family (High Court seats and Assam district courts).
    - The next re-check falls daily while the entry is younger than `ENTRY_RECHECK_DAILY_DAYS` (30 days), then every
      `ENTRY_RECHECK_WEEKLY_DAYS` (7).
    - An entry saved while NAPIX was unavailable gets its first re-check one hour later (owner decision 21).
    - The ladder pauses while the case is Closed (`case_closures`) and resumes on reopening. It stops when the entry
      is linked.
    - Each re-check is one search:
      - by the typed CNR (Search by CNR) when there is one;
      - otherwise by case number or filing number, with the case-type code from the court's master.
    - "Found" means a returned row whose `cino` is not a CNR the entry rejected, and whose registration (or filing)
      number and year equal the entry's.
    - Daily caps per family: `ENTRY_RECHECK_DAILY_MAX_HC` 200 and `_DC` 500, the oldest due first.

#### Updates after a hearing, and orders

42. **Update After Hearing (owner decision 10).**
    - **Where it is offered:** only on manual cases.
    - **Who may use it:** the custody holder membership, or an officer of the owning department, with the existing
      function `next_dates.review` ("Enter Next Dates", already on for the case-work types).
    - **What is entered:**
      - the hearing date (by default the case's next date that has passed);
      - what happened (3 to 2,000 characters);
      - the outcome: Adjourned, Heard, Reserved, Disposed or Other;
      - the next date and purpose, required unless the outcome is Disposed or "No Date Given" is ticked with a
        reason;
      - for Disposed, the decision date and the nature of disposal;
      - optionally, the order PDF (decision 44).
    - **What is written:**
      - a `case_hearings` row with source `manual`;
      - a manual `next_dates` row with its `NXT` number, which closes the earlier open manual row as `superseded` by
        the existing rule;
      - the entry version `hearing_update`, re-projected (decision 36), which carries the status change on disposal;
      - the events `hearing_recorded`, `next_date_entered` and `status_changed`;
      - one `case_entry.hearing_updated` audit row.

    The existing next-hearing refresh and the hearing alerts then work from the manual date.
43. **The missing-next-date reminder.**
    - A daily job (07:30 IST) raises `hearing_update_due` ("Enter What Happened", severity `high`, dedupe key
      `hearing_update_due:<case id>:<date>`) for a manual case when all of these hold:
      - the case is Open and not disposed;
      - its next hearing (basis `manual`) is before today, IST;
      - no hearing update has been entered for that date.
    - The alert goes to the custody holder, or to the owning department's office when no officer holds the file.
    - It is closed as `done` when the update is entered, and it reaches the 08:00 digest.
44. **Uploaded court orders (owner decision 19).**
    - **The document.** A new document type `uploaded_order`, labelled "Court Order", in group `court_filing`. Uploads
      never write `court_record`, which stays the pipeline's (`ck_documents_user_file`).
    - **Who may upload, and when:** allowed only on manual cases (an uploaded order on a court case answers 409
      `court_orders_from_court`), with `documents.upload`. The upload needs the order date, the kind (Interim, Final
      or Judgment) and a tick: "This is the court's order as issued".
    - **Checks and visibility:** the existing type check, size limit and ClamAV scan run before storage. Visibility is
      fixed to `counsel_shared`, which court records also use: everyone who may see the case.
    - **The `orders` row:** besides the document, the upload writes an `orders` row with `source = upload`, no
      `order_no`, `uploaded_office_id` and `document_id`.
    - **Who reads it:** text extraction, the order-sections reading, next-date reading, the research index (which
      makes it part of All Court Orders like any court order), the Case Assistant and the SourceTrace ingestion
      (status `pending`, as an uploaded court filing).
    - **The label:** every citation and list shows "Uploaded by <office name>".
    - **How this fits CLAUDE.md** ("only court orders and uploaded court filings are ingested"): an uploaded order
      is both a court order and an uploaded court filing. Notes, note attachments and internal documents remain
      `not_applicable` (`ck_documents_internal_not_sent`), and nothing changes in that check.
    - **A wrong upload** is archived (the existing archive with a reason) and uploaded again. The archive also ends
      its `orders` row's reading, because readers join live documents.
45. **The research index and the Assistant read manual cases as follows.**
    - A manual case has **no case sheet** in the research index. Its typed details are the department's own record,
      not court information, so they must not appear in All Court Orders for every assistant user.
    - Its uploaded orders are indexed (decision 44).
    - The Case Assistant's case tab offers the typed details as the `case_details` source, labelled "Entered by
      <office>, not from the court", to those who may open the case. In ollama mode this falls under the existing
      court-information rule for the asker's own case.
    - Once linked, the case is an ordinary court case.

#### Case chain

46. **The case chain (owner decision 16) is a new table, `case_chain_links`.**
    - Each row is a lower case and a higher case, with a relation: Appeal, Revision, Review, Writ Against, Transfer,
      Execution or Other.
    - Ending a link sets `ended_at` with a reason, and nothing is deleted.
    - **Rules:**
      - no self-link and no cycle;
      - linking needs `cases.enter`, sight of both cases, and that the acting department holds at least one of them;
      - the case page shows the chain in court order, and a linked case the viewer may not open is shown by its
        summary (court, number, ASLMS number) without a link.
    - **Suggestions:** the court's lower-court fields (`case_lower_courts`) are matched against held cases by court
      name and number. A matching held case gets **Link**. When none is held, a High Court or Assam district court
      gets **Enter This Case** with the court and number filled in.
    - *Alternative:* reuse `case_links` (kind `appeal_of`). That table is court data from the dossier, and it has no
      way to end a link. Rejected.

#### Insights and reports

47. **Insights and reports count manual cases.**
    - `insight_case_facts` gains `entry_group_id`, a subject group from the entry. The Insights count takes the
      group of the court category when there is one, otherwise the entry's.
    - The kind of case comes from the case type as before, so forum case types need a line on Insights Groups.
    - The reader version goes up to 3, and the dirty test adds `case_entries.updated_at`.
    - The reports already read `cases` and gain a Court and Forum filter.
    - Data-health counts of provisional rows leave out manual entries and report them as their own line, "Manual
      Entries", with counts by court family and how many are waiting for re-check.

#### District courts in the pipeline

48. **District Court client and refresh (owner decision 18).**
    - **The client.** `integration/napix/dc.py` holds `NapixDistrictCourt` on the same `NapixClient` (one token, one
      encryption, one recorder).
    - **Routing by family:**
      - a `dossier` or `order_pdf` reference of a CNR whose court has the `dc` family goes to the District Court
        client and the District Court window of row 224;
      - Current Status batches are made per family;
      - the nightly rolling refresh (row 238) takes found district cases like High Court cases, under its own
        District Court daily cap, `ROLLING_REFRESH_DAILY_MAX_DC` (default 300).
    - **Not extended:** no District Court cause list is collected.
    - **Batch size:** `NAPIX_DC_STATUS_BATCH` is set from the live check (round 1). It stays 1 until the check has
      shown a batch.

#### Bulk entry from a sheet

49. **Bulk entry from an Excel sheet (owner decision 20), the offices-import pattern adapted to departments.**
    - **Who:** a new function `cases.enter_bulk` ("Enter Cases From a Sheet"), on by default for Department
      Administrators only, because one sheet claims many cases at once.
    - **The sheet:**
      - the template has one row per case and the columns of the form;
      - the sheet must be 5 MB or less, with at most `CASE_IMPORT_MAX_ROWS` rows (500);
      - it is read in memory with `openpyxl` and `defusedxml` (already used by `aslms offices import`);
      - it is scanned by ClamAV before it is read;
      - **it is never stored**: only its SHA-256, its name and the parsed rows are kept.
    - **Three steps, each audited:**
      1. **Check** (no court call). This checks every row: the minimum fields, the court and type, duplicates inside
         the sheet, and duplicates and holders in ASLMS.
      2. **Check the Court Records.** The lookups of decision 30 are queued per row (queue kind `entry_lookup`,
         lane `request`, below a person's own search). They are capped per import at
         `CASE_IMPORT_LOOKUPS_PER_HOUR_HC` (150) and `_DC` (400) and run within the windows of row 224. Progress is
         shown.
      3. **Apply.** Found rows are listed side by side. The administrator ticks the rows to confirm, or uses "Tick
         All Exact Matches", and applies with the plan's 12-character fingerprint. The apply is one transaction and
         one `case_import.applied` audit row. Every row it saves is a claim exactly as in decision 28, with its own
         `ownership.claim` and `case_entry.created` rows.
    - **The CLI** `aslms case-entries import` does the same for the operations team (dry run, then
      `--apply --expect`).
    - **Deviation (for the owner's approval):** CLAUDE.md permits uploads of PDF, Word and images only. The sheet is
      an Excel file because the owner asked for one. It is scanned, read and discarded, never stored as a document.
      This is listed for the decisions log.

#### Access, audit, visibility and quota

50. **The new functions** (seed only, in the order rounds add them):
    - `admin.courts` ("Courts and Forums", module `admin`): reserved, enabled for no type, so the Super
      Administrator alone holds it, as `admin.insights_groups`;
    - `cases.enter` ("Enter Cases"): Department Administrator and Department Officer;
    - `cases.enter_bulk` ("Enter Cases From a Sheet"): Department Administrator.

    Each is adjustable per user type and per membership like every function. `ref_general_request_kind` gains
    `case_type` ("Add a Case Type"), so a missing forum type is asked for through a General Request with the forum
    filled in.
51. **Visibility (on the server, every query).**
    - An entered case is claimed at save, so it reaches others only through the `owner`, `custody` and `state` bases.
      **It never sits in the pool.**
    - The entry record and its versions are read with the case, by anyone who may see it. They are case details,
      not private records.
    - A lookup's answer goes only to the person who asked. It holds a found court record's details only while that
      record is unclaimed (court information), and only a summary when another department holds it.
    - Link candidates are shown to the custody holder and to the owning department's `cases.enter` holders.
    - An import is shown to its department's `cases.enter_bulk` holders and the Super Administrator.
    - Uploaded orders follow `document_visible_condition` (`counsel_shared`) for documents. In the research index
      they are court information (decision 44).
52. **Audit.** Every significant action writes an `audit_log` row:
    - `case_entry.created`, `case_entry.corrected`, `case_entry.hearing_updated`, `case_entry.match_confirmed`,
      `case_entry.match_rejected`, `case_entry.linked`, `case_entry.ask_holder`;
    - `ownership.claim` with `via: "entry"`;
    - `case_chain.linked`, `case_chain.ended`;
    - `court.created`, `court.updated`, `court.deactivated`, `court.reactivated`;
    - `case_type.created`, `case_type.updated`, `case_type.deactivated`, `case_type.reactivated`;
    - `case_import.checked`, `case_import.lookups_started`, `case_import.applied`;
    - `document.uploaded` with `as_court_order: true`;
    - `case.search_court` with `via: "entry"` or `"recheck"`. The re-check rows are system rows, with no user.

    Each action is added to the portal's `AUDIT_ACTIONS` registry with a plain name.
53. **Quota.**
    - Lookups by people count in the per-user hourly search limit, and in the floor of their family's window once
      row 224 is built.
    - Re-checks, bulk lookups, the DC masters sync and the District Court refresh are queue work in their family's
      window.
    - A District Court call never moves the High Court window, and the reverse holds too (row 224's tests).
    - A refused or failed lookup is not an error for the officer. It is the `unavailable` outcome (owner
      decision 21), with the reason (`napix_off`, `napix_budget`, `napix_busy`, `search_limit`, `timeout` or
      `gateway`).
54. **NAPIX discipline.**
    - Every call goes through `integration/napix/` and is logged in `napix_call_log`, with every JSON answer in
      `napix_responses`.
    - `NAPIX_ENABLED` stays `false` in code and tests. Tests use the scripted gateway in `tests/db/conftest.py`,
      extended with District Court answers taken from the samples.
    - No District Court field is used before it appears in a sample or in the specification (owner decision 15).

#### Portal

55. **Portal screens** (round 5). They use the kit, the layouts and the wording rules (Title Case, no upper-case
    labels). uicheck runs at 375, 768, 1024 and 1280 px.
    - **Case Inbox: Enter a Case.** A primary button for `cases.enter` holders. A secondary "Enter From a Sheet"
      appears for `cases.enter_bulk`.
    - **Search.** When a CNR, case-number or filing search finds nothing, a "Not Found? Enter This Case" link opens
      the form with the court, the kind and the values filled in.
    - **Enter a Case** (`/case-entries/new`), in three steps on the Action dialog template, full-page on phones:
      1. **Which Case.** The Court Picker groups courts as High Court Seats, District Courts (by district), Supreme
         Court, and Tribunals and Other Forums, with search. The identity fields adapt to the court:
         - High Court and district court: CNR **or** Case Type + Number + Year, with "This Is a Filing Number";
         - other courts: Case Type (the forum's list, with "Missing Case Type? Ask for It", which opens a General
           Request) + Number + Year, with an optional Number as Printed.

         The button reads "Check the Court Record" for covered courts and "Continue" for the others.
      2. **What ASLMS Found.** One of:
         - **Found:** "Court Record" and "What You Typed" side by side, with differences marked and the
           recommendation badge for the department when there is a band. The buttons are **Confirm and Claim for
           <Department>** and **Not This Case: Edit What I Typed**.
         - **Held by another department:** a notice naming the holder, with Ask the Holding Department.
         - **Already yours:** Open Case.
         - **Not found:** "No court record was found for these details. Save as a Manual Entry; ASLMS will keep
           checking."
         - **Unavailable:** "The court system could not be checked now (<reason in words>). Save as a Manual Entry;
           ASLMS will check again."
         - **Not covered:** "ASLMS cannot check this court automatically. Save as a Manual Entry."
      3. **Details** (optional). Four sections that open and close: Parties and Our Side, Dates, Subject and
         Grouping, and Advocates. A confirmed court record shows only Our Side and Subject and Grouping. The step
         also has the department choice and Assign Now (Optional). The button reads **Save and Claim**.
    - **The case page:**
      - the **Manual Entry** badge in the header and rail ("Entered by <office> on <date>");
      - the **Entry Record** section on the Details tab, with every version (who, when, what changed, why);
      - **Edit Entry**;
      - **Update After Hearing** in the rail on manual cases;
      - the **Court Record Found** notice with This Is Our Case / Not Our Case;
      - the **Case Chain** panel with Link Another Stage, suggestions and End Link;
      - "Uploaded by <office>" on the Orders tab, with a Court Order upload on manual cases.
    - **Administration → Courts and Forums** (`admin.courts`). The list has filters for level, NAPIX or Not NAPIX,
      and active. The screen offers Add Forum (name, level, code, place), Edit, Deactivate and Reactivate, and Load
      Case Types for a NAPIX court (it only queues). The Case Types page of a forum offers Add, Edit, Deactivate and
      Reactivate. A NAPIX court's page is read-only.
    - **Enter From a Sheet** (`/case-entries/imports`). Download Template, Upload, the Check results table, Check the
      Court Records with progress, the review table (side by side, ticks, Tick All Exact Matches), and Apply with a
      summary. Past imports are listed.
    - **Dashboard.** The attention list gains "Manual cases without a next date" and "Enter what happened"
      (`hearing_update_due`).

### C. Build rounds (backlog rows, in order)

| Round | Slug | What | Migration | Deploy |
|---|---|---|---|---|
| 0 | `napix-window-per-family` (row 224) | The quota window, its readers, the guard and the console figures per family, as approved on 3 Nov 2026; its own design note at its turn | none expected | per its note |
| 1 | `dc-client-live-check` | `integration/napix/dc.py`. HTTP 400 encrypted status decoded (628 → not found, 6xx → input error). District Court token mismatch logged and kept, as for Show Order. `NAPIX_STATUS` gains 604, 605, 606, 619, 620 and 623. The probe tool and the live check of decision 56 (about 10 calls). Samples, notes §10, the report. **The DC coverage addendum finalised for the owner's approval.** No application path calls the District Court yet. | none | none (a one-off container run with the switch set for that run) |
| 2 | `courts-and-forums` | `courts` and `case_types` changes, the DC columns of the addendum, `case_processes`. The DC masters in the masters sync (states, districts, complexes, case types; High Court case types for `GAHC02`–`GAHC04`). DC dossier, Current Status and Show Business apply. The Courts and Forums admin API, `admin.courts`, `SCI` in the seed, DB_STANDARD v1.6, the `schema.md` paragraphs. | **0045** (next free; 0044 is row 252's) | `pre-migrate` backup, `migrate`, `init` (seed), rebuild. Then the DC masters sync (about 286 DC calls) and the High Court case types (3 calls); check the counts. |
| 3 | `manual-case-entry` | `case_entries`, versions, lookups, matches, `case_chain_links`, `orders.source`. Lookup, save-and-claim (`via_entry`), duplicate stop, Ask the Holding Department, Edit Entry, Update After Hearing, uploaded court orders, the chain, the Insights entry group (reader version 3), the case-detail additions, `cases.enter`, the reference rows. | **0046** | `pre-migrate` backup, `migrate`, `init`, rebuild `api`; `aslms insights refresh` (no rescore) |
| 4 | `manual-case-recheck` | The re-check ladder and its job; link candidates from re-check and pipeline (the `check_cases` rule); pool and engine hold-back; This Is Our Case (adopt, or reverse merge); the missing-next-date reminder; District Court routing of dossier, order and status work; the rolling refresh's DC branch | none | recreate `worker`, `worker2` and `scheduler` with the court-data switch; `aslms case-entries recheck --dry-run` |
| 5 | `manual-case-entry-portal` | Every screen of decision 55 except the sheet screens; uicheck states | none (frontend; additive read-only API fields only if review needs them) | `web` rebuild, build ID checked |
| 6 | `case-entry-import` | `case_entry_imports` and rows; Check, Check the Court Records, Apply; `entry_lookup` queue kind; `cases.enter_bulk`; the sheet screens; `aslms case-entries import` | **0047** | `pre-migrate` backup, `migrate`, `init`, rebuild `api` and `web` |

The guides (chapter on entering cases, Annexure on the court list) are a separate row after round 5. Migration
numbers are "next free at build time". If row 253 or another cycle takes 0045 first, each round takes the next
number, and an applied migration is never edited.

56. **The live check (round 1, owner decision 15).**
    - **When and how it runs:**
      - after row 224 is merged, so the District Court rate headers are recorded in their own window and no NULL
        deviation is needed;
      - once, in a one-off container of the api image with `NAPIX_ENABLED` set for that run only, recreating no
        stack service;
      - one call at a time, automatic retries off, at most 10 calls (11 with the Overview call of `napix-window-per-family` decision 2, owner 5 Dec 2026);
      - every call in `napix_call_log`.
    - **Inputs.** Real values from the samples of row 222: the case-type ids 44 and 46 and the CNRs
      `ASKM010024792023` and `ASKM010028022019`.
    - **Planned calls:**
      1. `dc-casetype-master` for `ASKM01` (needed for every number search, never called live).
      2. `dc-case-number` for `ASKM01`, type 44, L A Reference Case 49/2023 (expect `ASKM010024792023`).
      3. `dc-case-number`, type 46, Title Appeal 24/2019 (expect `ASKM010028022019`).
      4. `dc-case-number`, type 44, number 9999999/2023 (the "no record" form).
      5. `dc-case-number`, case type 0 (the input-error form).
      6. `dc-filing-number`, type 44, 780/2023.
      7. `dc-filing-number`, type 46, 524/2019.
      8. `dc-filing-number`, 9999999/2023 (no record).
      9. `dc-current-status` with three CNRs in one call (the batch form).
      10. `dc-casetype-master` for `ASJR06` (Majuli's quirk).
    - **Calls outside the brief.** The case-type master and one Current Status batch are not named in the owner's
      decision 15. They are included inside the same budget of about 10, because a number search cannot be made
      without the type code and the refresh needs a batch size. This is flagged for the owner.
    - **Outputs:**
      - samples `docs/specs/samples/dc/dc_case_number_*`, `dc_filing_*`, `dc_casetype_*` and
        `dc_current_status_batch_*` (no credentials);
      - `docs/napix_integration_notes.md` §10 updated;
      - the report `docs/reports/<date>-dc-search-live-check.md`;
      - the coverage addendum updated with any field seen.

### Decisions log entries (for the scribe)

- The owner's change of plan of 5 Dec 2026: manual case entry for every court, the Assam district courts, the
  Supreme Court and tribunals (a plan deviation), with the 22 decisions of part A.
- DB_STANDARD v1.6: §0 rule 2 for courts without a NAPIX family; §3 case-number codes for district courts
  (`est_code`), `SCI` and forums.
- `cases.enter` carries the claim of the case entered (decision 28). How recommend-and-claim stays intact.
- An uploaded court order is a court order and an uploaded court filing (decision 44). How CLAUDE.md's ingestion
  rule is kept.
- The Excel sheet upload: a deviation from the upload types, scanned, never stored (decision 49).
- Manual cases are never adopted or merged automatically, and a court row with an open link candidate is held back
  from the pool (decisions 37 and 39).
- The live check includes the case-type master and one Current Status batch within about 10 calls (decision 56).

## Data

All tables follow DB_STANDARD (UUID v7 keys, `class=` comment, RESTRICT foreign keys, `set_updated_at` on mutable
tables, no DELETE for `aslms_app` on any new table). None of the new tables is on the §6 cascade list. Each
paragraph below goes into `docs/schema/schema.md` before its migration is written.

### Migration 0045 `courts_and_forums` (round 2)

> **`courts`** (master) changes:
> - `est_code` becomes NULL-able. The unique constraint stays, and NULLs are distinct.
> - `court_level` (enum) gains `sc`, `tribunal` and `other`, in an autocommit block. They are not removable by the
>   downgrade.
> - New enum `napix_family` (`hc`, `dc`) and column `napix_family napix_family NULL`. The migration sets `hc` on
>   every existing row (`GAHC01`–`GAHC04`).
> - New columns: `dc_dist_code smallint NULL` (the District Court district master's code, 300–739);
>   `dc_dist_name varchar(100) NULL`; `court_complex_name varchar(200) NULL`;
>   `district_id uuid NULL → districts RESTRICT` (filled only by exact-name match); `short_name varchar(60) NULL`;
>   `created_by`, `updated_by` (→ users SET NULL; NULL for sync writes).
> - CHECK `ck_courts_napix_est`: `(napix_family IS NULL) = (est_code IS NULL)`.
> - CHECK `ck_courts_family_level`:
>   `napix_family IS NULL OR (napix_family = 'hc' AND court_level = 'hc') OR (napix_family = 'dc' AND court_level = 'dc')`.
> - CHECK `ck_courts_dc_napix`: `court_level <> 'dc' OR napix_family = 'dc'`.
> - Index `ix_courts_level_active` (court_level, is_active); partial index `ix_courts_dc_dist`
>   (dc_dist_code) WHERE napix_family = 'dc'.
> - `ref_code`, the exclusion `ex_courts_ref_code_one_court` and the format CHECK are unchanged.
>
> Who writes the rows:
> - **Rows with a family** are written only by the masters sync. A `dc` row's `ref_code` is its `est_code`, and an
>   establishment whose code collides with an office or court code is skipped and reported.
> - **Rows without a family** are written only by `services/courts_admin.py` (`admin.courts`, audited) and the seed
>   (`SCI`).
>
> Never deleted. Deactivated by sync (absent upstream) or by the Super Administrator (forums only).

> **`case_types`** (master) changes:
> - `case_type_code` becomes NULL-able.
> - New enum `case_type_source` (`napix`, `admin`) and column `source case_type_source NOT NULL DEFAULT 'napix'`.
> - `created_by`, `updated_by` (→ users SET NULL).
> - CHECK `ck_case_types_source_code`: `(source = 'napix') = (case_type_code IS NOT NULL)`.
> - Partial unique index `ix_case_types_admin_name` (court_id, lower(short_name)) WHERE source = 'admin'.
> - Admin rows need `short_name` (1 to 60 characters) and may have `full_name` (≤ 300). `type_name` is stored as
>   `short_name` or `short_name : full_name`.
> - Admin rows are only on courts with `napix_family IS NULL` (service rule, tested).
> - The unique constraint (court_id, case_type_code) stays.
> - Never deleted.

> **`states`**: + `dc_state_code integer NULL UNIQUE` (the District Court state master; Assam 18). The High Court
> master's 18 (the Gauhati High Court) stays in `high_courts.napix_state_code`.
>
> **`districts`**: + `dc_dist_code smallint NULL`, `dc_dist_name varchar(100) NULL`, and unique
> (state_id, dc_dist_code). They are filled only for an exact-name match. Unmatched District Court districts are
> reported and live on `courts` only.

> **`cases`** (transaction): + `ci_cri smallint NULL` (`2` civil, `3` criminal, as the court gives it; no CHECK, so a
> new value is kept), `court_no varchar(10) NULL` (court room, stored as text), and `hide_pet_name`,
> `hide_res_name`, `hide_party_names` (boolean NULL; `Y` / `N` of `hide_pet_name`, `hide_res_name`,
> `hide_partyname_est`). The portal shows names exactly as the court gave them and never unmasks them.
> `first_seen_source` gains `manual` (autocommit block). It is used from round 3; it is added here so that one
> migration touches the enum.

> **`case_advocates`**: + `court_adv_code varchar(20) NULL`, from `pet_adv_cd` / `res_adv_cd` (`'0'` stored as NULL).
> `bar_reg_no` (existing) takes `pet_adv_bar_reg` / `res_adv_bar_reg`.

> **`case_processes`** (transaction, new): id (uuid v7 PK); case_id (→ cases RESTRICT, NOT NULL); process_id
> (varchar 60 NOT NULL, as issued, e.g. `PASKM010024792023_1_1`); process_date (date NULL); process_title (text
> NULL); raw (jsonb NULL); created_at; updated_at.
> - Unique (case_id, process_id). Index on case_id.
> - Written only by the dossier apply (system; no `created_by`, as the other `case_*` court tables).
> - A process that disappears from a later dossier is kept.
> - Grants: `aslms_app` SELECT, INSERT, UPDATE.

> **`master_sync_runs.master`** (enum) gains `dc_state`, `dc_district`, `dc_court_complex` and `dc_case_type`.

Downgrade of 0045:
- it refuses while any court has `napix_family = 'dc'` or NULL beyond the seeded rows, any admin case type exists,
  or any `case_processes` row exists (a restore is needed, runbook section 6);
- otherwise it drops the columns, the table and the checks;
- the enum values stay.

### Migration 0046 `manual_case_entry` (round 3)

> **`case_entries`** (transaction, new). One row per case entered by hand. Columns:
> - id (uuid v7 PK);
> - case_id (→ cases RESTRICT, NOT NULL, UNIQUE);
> - court_id (→ courts RESTRICT, NOT NULL; the court entered);
> - department_id (→ offices RESTRICT, NOT NULL; the claiming department);
> - membership_id (→ user_memberships RESTRICT, NOT NULL; the entering membership);
> - origin (`case_entry_origin`: `form` / `search` / `import`);
> - import_row_id (uuid NULL; its foreign key to `case_entry_import_rows` RESTRICT is added by 0047);
> - lookup_id (→ case_entry_lookups RESTRICT, NULL);
> - lookup_outcome (`case_entry_lookup_outcome`: `found` / `not_found` / `unavailable` / `not_covered`);
> - state (`case_entry_state`: `manual` / `court`);
> - linked_at (timestamptz NULL) and linked_by_user_id (→ users SET NULL);
> - typed_cnr (varchar 16 NULL);
> - current_version (smallint NOT NULL);
> - our_side (`our_side`: `petitioner` / `respondent` / `proforma`, NULL);
> - subject (varchar 500 NULL);
> - entry_group_id (uuid NULL) and entry_group_kind (varchar 10 NOT NULL DEFAULT 'subject'), together
>   → insight_groups (id, kind) RESTRICT;
> - recheck_next_at (timestamptz NULL), recheck_daily_until (date NULL), recheck_count (integer NOT NULL
>   DEFAULT 0), last_recheck_at (timestamptz NULL), last_recheck_outcome (varchar 20 NULL);
> - the actor snapshot (the enterer);
> - created_at, updated_at.
>
> Checks and indexes:
> - CHECK `ck_case_entries_linked`: `(state = 'court') = (linked_at IS NOT NULL)`. A case confirmed at entry has
>   `linked_at = created_at`.
> - CHECK `ck_case_entries_recheck`: `recheck_next_at IS NULL OR state = 'manual'`.
> - CHECK `ck_case_entries_group_kind`: `entry_group_kind = 'subject'`.
> - Partial index `ix_case_entries_recheck_due` (recheck_next_at) WHERE state = 'manual' AND recheck_next_at IS NOT
>   NULL.
> - Partial unique index `ix_case_entries_typed_cnr` (typed_cnr) WHERE state = 'manual' AND typed_cnr IS NOT NULL.
> - Index `ix_case_entries_department_created` (department_id, created_at).
>
> Behaviour:
> - The service checks `typed_cnr` with the existing `CNR_RE` and the court's `est_code` prefix.
> - Updated only for state and link, the re-check columns, and the current entry-only values (from the latest
>   version).
> - Written only by `services/case_entry.py` and `services/entry_recheck.py`.
> - Never deleted.

> **`case_entry_versions`** (transaction, append-only, new). Columns:
> - id (uuid v7 PK);
> - entry_id (→ case_entries RESTRICT);
> - version (smallint NOT NULL);
> - kind (`case_entry_version_kind`: `entered` / `corrected` / `hearing_update` / `court_linked`);
> - values (jsonb NOT NULL; the whole typed record after this version, shape below);
> - changed (varchar(40)[] NOT NULL DEFAULT '{}'; the field keys changed);
> - reason (varchar 500 NULL);
> - acting_membership_id (→ user_memberships RESTRICT, NULL for a system `court_linked` version);
> - the actor snapshot;
> - created_at.
>
> Checks: unique (entry_id, version); CHECK `ck_case_entry_versions_reason`
> (`kind <> 'corrected' OR char_length(reason) BETWEEN 5 AND 500`). Trigger `aslms_forbid_change`; in
> `APPEND_ONLY_TABLES`; `aslms_app` SELECT and INSERT only.
>
> The `values` shape (validated by a Pydantic model, `values_version` 1):
> - identity: `court_id`, `case_type_id`, `number_kind` (`registration` / `filing`), `number`, `year`,
>   `number_as_printed`, `cnr`;
> - parties: `parties` {`petitioners`: [{`name`}], `respondents`: [{`name`}]} and `our_side`;
> - dates: `filing_date`, `status` (`pending` / `disposed`), `next_hearing_date`, `next_purpose`, `decision_date`,
>   `disposal_nature`;
> - `subject` and `insight_group_id`;
> - advocates: `advocates` {`ours`: [{`name`, `counsel_code`, `bar_reg_no`}], `other`: [same]};
> - `last_hearing` {`date`, `what_happened`, `outcome`} on a `hearing_update` version.
>
> Lengths: names ≤ 300, purpose ≤ 200, disposal nature ≤ 200, subject ≤ 500, at most 50 parties a side and 20
> advocates a side.

> **`case_entry_lookups`** (transaction, new). One row per lookup a person or a sheet asked for. Columns:
> - id (uuid v7 PK);
> - user_id (→ users RESTRICT, NULL for a system lookup) and membership_id (→ user_memberships RESTRICT, NULL);
> - court_id (→ courts RESTRICT);
> - request (jsonb NOT NULL; the identity values asked, no personal data beyond them);
> - family (`napix_family` NULL);
> - outcome (`case_entry_lookup_result`: `found` / `not_found` / `unavailable` / `not_covered` / `held_elsewhere` /
>   `already_held`);
> - reason (varchar 40 NULL; for `unavailable`);
> - found_case_id (→ cases RESTRICT, NULL) and held_by_office_id (→ offices RESTRICT, NULL);
> - candidates (jsonb NOT NULL DEFAULT '[]'; the court rows offered when the court returned more than one for the
>   number);
> - calls (smallint NOT NULL DEFAULT 0);
> - expires_at (timestamptz NOT NULL; created_at + `ENTRY_LOOKUP_TTL_MINUTES`, 30) and used_at (timestamptz NULL);
> - created_at, updated_at.
>
> Checks and indexes:
> - CHECK `ck_case_entry_lookups_found`: `outcome NOT IN ('found', 'held_elsewhere', 'already_held') OR found_case_id
>   IS NOT NULL`.
> - Index `ix_case_entry_lookups_user_created` (user_id, created_at).
>
> Behaviour:
> - A save must name an unexpired, unused lookup of the same person, court and identity; the save sets `used_at`.
> - Never deleted.

> **`case_entry_matches`** (transaction, new). Link candidates. Columns:
> - id (uuid v7 PK);
> - entry_id (→ case_entries RESTRICT);
> - cnr (varchar 16 NOT NULL);
> - court_case_id (→ cases RESTRICT, NULL; the court row when one exists);
> - found_by (`entry_match_source`: `recheck` / `pipeline`);
> - summary (jsonb NOT NULL; the court's type, number, year, parties and status as returned);
> - napix_response_id (→ napix_responses RESTRICT, NULL);
> - status (`entry_match_status`: `open` / `confirmed` / `rejected` / `superseded`);
> - result (varchar 30 NULL: `linked` / `merged_court_row` / `held_elsewhere`);
> - alert_id (→ alerts RESTRICT, NULL);
> - decided_at (timestamptz NULL), decision_remark (varchar 500 NULL), and the decider's snapshot
>   (decided_by_user_id → users SET NULL, decided_by_name, decided_by_designation, decided_by_office_code);
> - created_at, updated_at.
>
> Checks and indexes:
> - Unique (entry_id, cnr): a rejected CNR is never proposed again.
> - Partial unique index `ix_case_entry_matches_open` (entry_id) WHERE status = 'open'.
> - Partial index `ix_case_entry_matches_court_case` (court_case_id) WHERE status = 'open', for the pool hold-back.
> - CHECK `ck_case_entry_matches_decided`: `(status = 'open') = (decided_at IS NULL)`.
> - CHECK `ck_case_entry_matches_reject`: `status <> 'rejected' OR char_length(decision_remark) >= 3`.
>
> Never deleted.

> **`case_chain_links`** (transaction, new). Columns:
> - id (uuid v7 PK);
> - lower_case_id and higher_case_id (→ cases RESTRICT, NOT NULL);
> - relation (`chain_relation`: `appeal` / `revision` / `review` / `writ` / `transfer` / `execution` / `other`);
> - note (varchar 300 NULL);
> - source (`chain_link_source`: `officer` / `suggestion`);
> - lower_court_row_id (→ case_lower_courts RESTRICT, NULL; the suggestion accepted);
> - the actor snapshot (the linker) and acting_membership_id (→ user_memberships RESTRICT);
> - ended_at (timestamptz NULL), end_reason (varchar 300 NULL), and the ender's snapshot (ended_by_user_id
>   → users SET NULL, ended_by_name, ended_by_designation, ended_by_office_code);
> - created_at, updated_at.
>
> Checks and indexes:
> - CHECK `ck_case_chain_links_not_self`: `lower_case_id <> higher_case_id`.
> - CHECK `ck_case_chain_links_ended`: `(ended_at IS NULL) = (end_reason IS NULL)`.
> - Partial unique index `ix_case_chain_links_active` (lower_case_id, higher_case_id) WHERE ended_at IS NULL.
> - Indexes on higher_case_id and lower_case_id.
>
> Behaviour:
> - No cycle (service, under both case locks in id order).
> - Updated only to end, once (trigger `case_chain_links_end_once`, the 0035 pattern).
> - Never deleted.

> **`orders`** changes:
> - `order_no` becomes NULL-able.
> - New enum `order_source` (`napix`, `upload`) and column `source order_source NOT NULL DEFAULT 'napix'`.
> - New column `uploaded_office_id uuid NULL → offices RESTRICT`.
> - CHECK `ck_orders_source`: `(source = 'napix') = (order_no IS NOT NULL) AND (source = 'napix') =
>   (uploaded_office_id IS NULL) AND (source = 'napix' OR document_id IS NOT NULL)`.
> - Partial unique index `ix_orders_upload_document` (document_id) WHERE source = 'upload'.
> - The unique constraint (case_id, order_no, order_date) is unchanged: an upload has a NULL `order_no`.
> - An upload's `download_status` is `stored`.
> - Written for uploads only by `services/documents.py` on an `uploaded_order` upload to a manual case.

> **`insight_case_facts`**: + `entry_group_id uuid NULL` and `entry_group_kind varchar(10) NOT NULL DEFAULT 'subject'`
> → insight_groups (id, kind) RESTRICT, CHECK `entry_group_kind = 'subject'`. They are copied by the builder from
> `case_entries` (reader version 3).

> **Enums.** `hearing_source` gains `manual`. `fetch_kind` gains `entry_recheck`. New enum types:
> `case_entry_origin`, `case_entry_state`, `case_entry_lookup_outcome`, `case_entry_lookup_result`, `our_side`,
> `case_entry_version_kind`, `entry_match_source`, `entry_match_status`, `chain_relation`, `chain_link_source` and
> `order_source`.

> **Reference rows** (migration and seed, `ON CONFLICT DO NOTHING`, no audit row, as 0016):
> - `ref_event_type`:
>   - `case_entered` ("Case entered by hand", tracking card);
>   - `entry_corrected` ("Entry corrected");
>   - `hearing_recorded` ("Hearing recorded", tracking card);
>   - `court_record_found` ("Court record found");
>   - `court_record_linked` ("Linked to the court record", tracking card);
>   - `chain_linked` ("Linked to another stage");
>   - `chain_ended` ("Stage link ended").
> - `ref_alert_kind`: `entry_match` ("Court Record Found", `high`) and `hearing_update_due` ("Enter What Happened",
>   `high`).
> - `ref_doc_type`: `uploaded_order` ("Court Order", group `court_filing`).
> - `ref_general_request_kind`: `case_type` ("Add a Case Type").
>
> `ref_permission`: `cases.enter` (seed only).

Downgrade of 0046:
- it refuses while any `case_entries`, `case_chain_links` or upload `orders` row exists;
- otherwise it drops the tables, columns and reference rows (if unused);
- the enum values stay.

### Migration 0047 `case_entry_import` (round 6)

> **`case_entry_imports`** (transaction, new). Columns:
> - id (uuid v7 PK);
> - department_id (→ offices RESTRICT) and membership_id (→ user_memberships RESTRICT);
> - file_sha256 (varchar 64 NOT NULL), file_name (varchar 200 NOT NULL) and file_bytes (integer NOT NULL);
> - row_count (integer NOT NULL);
> - status (`case_import_status`: `checked` / `looking_up` / `ready` / `applied` / `abandoned`);
> - plan_fingerprint (varchar 12 NULL);
> - counts (jsonb NOT NULL);
> - lookups_started_at (timestamptz NULL), applied_at (timestamptz NULL), abandoned_at (timestamptz NULL);
> - the actor snapshot;
> - created_at, updated_at.
>
> Checks: CHECK `ck_case_entry_imports_applied` (`(status = 'applied') = (applied_at IS NOT NULL)`); index
> (department_id, created_at). The workbook is never stored. An import not applied within 7 days becomes
> `abandoned` (daily job). Never deleted.

> **`case_entry_import_rows`** (transaction, new). Columns:
> - id (uuid v7 PK);
> - import_id (→ case_entry_imports RESTRICT);
> - row_no (integer NOT NULL; the sheet row);
> - values (jsonb NOT NULL; parsed into the `values` shape);
> - problems (jsonb NOT NULL DEFAULT '[]');
> - state (`case_import_row_state`: `error` / `ready` / `looking_up` / `found` / `not_found` / `unavailable` /
>   `not_covered` / `held_elsewhere` / `already_held` / `repeat_in_sheet` / `applied` / `skipped`);
> - lookup_id (→ case_entry_lookups RESTRICT, NULL) and found_case_id (→ cases RESTRICT, NULL);
> - confirm (boolean NOT NULL DEFAULT false);
> - entry_id (→ case_entries RESTRICT, NULL);
> - created_at, updated_at.
>
> Unique (import_id, row_no). 0047 also adds the foreign key `case_entries.import_row_id → case_entry_import_rows`
> RESTRICT. `fetch_kind` gains `entry_lookup`. `ref_permission`: `cases.enter_bulk` (seed only).

### DC coverage addendum (to `docs/schema/napix_coverage.md`, approved before migration 0045)

Rule as in the addendum of 1 Oct 2026: every District Court answer is kept verbatim (`napix_responses`, the dossier
and status blocks in `case_snapshots`, PDFs in `documents`), and every documented or observed path has a typed home.
Sources: the samples of row 222 (`docs/specs/samples/dc/`), the samples of round 1, and the eCourts Open API
Specification v1.3 (§5.2, §5.5, §5.6, §5.7, §9, §10, Annexure B). 📄 = documented, not yet seen with data. ⏳ =
added from the round 1 samples before approval. The coverage test (`test_napix_coverage.py`) gains the `dc/`
inventory.

**A. Masters**

| API | Path | Table.column |
|---|---|---|
| dc-state | `state.state{n}.state_code`, `state_name` | `states.dc_state_code`, `states.name` (by exact name; Assam only is kept) |
| dc-district | `district.district{n}.dist_code`, `dist_name` | `courts.dc_dist_code`, `courts.dc_dist_name`; `districts.dc_dist_code`, `dc_dist_name` on an exact-name match |
| dc-court-complex | `complex{n}.court_complex_name` | `courts.court_complex_name` |
| | `complex{n}.establishment{n}.est_code` | `courts.est_code`, `courts.ref_code` |
| | `complex{n}.establishment{n}.court_est_name` | `courts.name` |
| dc-casetype-master ⏳ | `casetype{n}.case_type`, `type_name` (spec §10.2) | `case_types.case_type_code`, `case_types.type_name` (+ `short_name`, `full_name` split as for the High Court when a `:` is present) |

**B. Search by CNR (dossier) and Current Status**

| Path | Table.column |
|---|---|
| `cino` | `cases.cnr` |
| `est_code` | `cases.court_id` (by `courts.est_code`) |
| `court_est_name`, `establishment_name` | `cases.court_est_name` (the first non-empty) |
| `state_code`, `state_name` | `cases.state_id` (by `states.dc_state_code`), `cases.state_name_as_listed` |
| `district_code`, `dist_name` | `cases.district_id` (by `districts.dc_dist_code`), `cases.district_name_as_listed` |
| `case_type_id` (status: may be null) | `cases.case_type_id` (by court and `case_type_code`) |
| `type_name` | `cases.case_type_text` |
| `reg_no`, `reg_year` | `cases.reg_no`, `reg_year`, `case_no_text` |
| `fil_no`, `fil_year` | `cases.filing_no`, `filing_year`, `filing_no_text` |
| `date_of_filing`, `dt_regis`, `date_first_list`, `date_last_list`, `date_next_list` | `cases.filing_date`, `registration_date`, `date_first_list`, `last_hearing_date`, `next_hearing_date` (+ `next_dates` source current_status) |
| `purpose_name` | `cases.next_purpose` |
| `pend_disp` | `cases.status` |
| `date_of_decision` | `cases.disposal_date` |
| `disp_name` (CNR), `disp_nature` (status; spec) | `cases.disposal_nature` |
| `date_filing_disp`, `reason_for_rej`, `goshwara_no` | `cases.date_filing_disp`, `reason_for_rej`, `goshwara_no` |
| `ci_cri` | `cases.ci_cri` (new) |
| `court_no` | `cases.court_no` (new; text) |
| `desgname` | `cases.coram_designation` |
| `hide_pet_name`, `hide_res_name`, `hide_partyname_est` | `cases.hide_pet_name`, `hide_res_name`, `hide_party_names` (new) |
| `fir_no`, `fir_year`, `police_station`, `police_st_code`, `uniform_code` | `cases.fir_no`, `fir_year`, `police_station`, `police_st_code`, `uniform_code` |
| `pet_name`, `res_name`, `pet_extra_party.party_no{n}`, `res_extra_party.party_no{n}`, `pet_legal_heir`, `res_legal_heir` | `case_parties` (role, party_no, name, has_legal_heir); `cases.petitioner_summary`, `respondent_summary` |
| `pet_adv`, `res_adv` | `case_advocates` (side, name_as_listed, counsel_code parsed); `cases.pet_advocate`, `res_advocate` |
| `pet_adv_bar_reg`, `res_adv_bar_reg` | `case_advocates.bar_reg_no` (and `advocates.bar_reg_no` when non-empty) |
| `pet_adv_cd`, `res_adv_cd` | `case_advocates.court_adv_code` (new; `'0'` → NULL) |
| `pet_extra_adv`, `res_extra_adv` (seen only as null; not in the spec) | `case_advocates` (one row per name, side as the key) when ever non-null; the verbatim layer meanwhile |
| `acts.act{n}.actname`, `section` | `case_acts` |
| `historyofcasehearing.sr_no{n}`: `business_date`, `hearing_date`, `purpose_of_listing`, `desgname` | `case_hearings` (business_date, hearing_date, purpose, judge_designation) |
| `interimorder` / `finalorder.sr_no{n}`: `order_no`, `order_date`, `order_details`, `order_judge_name` | `orders` (source `napix`) |
| `processes.sr_no{n}`: `process_id`, `process_date`, `process_title` | `case_processes` (new) |
| `objections`: `scrutiny_date`, `objections_compliance_by_date`, `obj_reciept_date`, `objection{n}` 📄 | `case_objections` |
| `iafiling` 📄 (`ia_number`, `ia_pet_name`, `ia_pend_disp`, `date_of_filing`) | `case_applications` |
| `link_cases` 📄 (`filing_number`, `case_number`) | `case_links` (kind linked) |
| `transfer` 📄 (`transfer_date`, `from_court_no_desgname`, `to_court_no_desgname`) | `case_transfers` |
| `writinfo` 📄 (`appellate_case_number`, `appellate_authority`) | `case_writ_info` |
| `lower_court_name`, `lower_court_caseno` (`0` = none), `lower_court_dec_dt` | `case_lower_courts` (level appellate) |
| `main_matter_cino` (16 spaces = none) | `case_links` (kind main_matter, `to_cnr`) |
| *(whole block)* | `case_snapshots.payload` |

**C. Show Business, Show Order and the searches**

| API | Path | Table.column |
|---|---|---|
| dc-show-business | `case_number` (zero-padded), `business_date`, `business`, `short_order_det`, `desgname` | `case_hearings.case_number_text`, `business_date`, `business_text`, `short_order_text`, `judge_designation` |
| dc-order | *(PDF)* | `documents` (kind order) → `orders.document_id` |
| dc-case-number, dc-filing-number ⏳ | `establishment_name` | confirmation only (`courts.name`) |
| | `casenos.case{n}.cino`, `type_name`, `reg_no`, `reg_year`, `pet_name`, `res_name` (Annexure B) | `cases.cnr`, `case_type_text`, `reg_no`, `reg_year`, `petitioner_summary`, `respondent_summary` (filled only where empty), or `case_entry_matches.summary` on a re-check |
| | `fil_no`, `fil_year` (filing rows, if returned) | `cases.filing_no`, `filing_year` |

**D. District Court APIs this feature does not call (homes assigned now; columns added by the design that first
calls them in production, as addendum §E did for Act, Advocate Bar Reg and Caveat)**

| API | Paths | Planned home |
|---|---|---|
| dc-court-list | `court.court{n}.court_no`, `desgname`, `judge_name` | a `court_rooms` master (court_id, court_no, desgname, judge_name) |
| dc-causelist | top `desgname`; `cases.case{n}.sr_no`, `case_number`, `cause_title`, `main_advocate_names`, `purpose_name`, `urgent`, `cino`, `est_code`, `uniform_code`, `police_st_name`, `fir_no`, `fir_year`; spec `time_slot`, `ias` 📄 | `causelists` (court_id, list_date, court_no, `ci_cri`) and `causelist_entries` (sr_no, case_no_text, cnr; new `cause_title`, `purpose_text`, `urgent`, `police_station_text`, `fir_no`, `fir_year`, `uniform_code`) |
| dc-advocate-causelist | `establishment_name`, `casenos.case{n}.cino`, `type_name`, `reg_no`, `reg_year`, `pet_name`, `res_name` | as section C |
| dc-caveat-name and the other caveat APIs | (only 628 seen) | with row 225 |

## Services

**`backend/aslms/integration/napix/dc.py`** (round 1), `NapixDistrictCourt(client, state_code)`:
- `state_master()`, `district_master()`, `court_complexes(dist_code)` and `case_type_master(est_code)`;
- `search_case_number(est_code, case_type, reg_no, reg_year)` and
  `search_filing(est_code, case_type, fil_no, fil_year)`;
- `case_by_cnr(cnr)`, `current_status(cnrs)`, `show_business(cnr, d)` and `show_order(cnr, no, d)`.

Paths are exactly as the stubs and §10 give them (`/dc-cnr-api/cnr`, `/dc-oreder-api/order`,
`/dc-case-number-api/caseSearch`, `/dc-filing-number-api/filingNumber`,
`/dc-casetype-master-api/casetypeMaster`). Wrapper keys are read as observed (`court`, `cases1`).

`client.py`:
- a non-200 answer whose body is `{"status": <Base64>}` is decrypted before raising: 628 → `NapixNotFound`;
  603–606, 619, 620, 623 → `NapixInputError`; others → `NapixProtocolError` with the decrypted status;
- a District Court `response_token` mismatch is recorded as `token_verified = false` and warned at most once per API
  every 10 minutes.

`hc.py` is unchanged except that its callers use `for_codes(est_code)` for `GAHC02`–`GAHC04`.

**`services/master_sync.py`** (round 2) gains `sync_dc_states`, `sync_dc_districts`, `sync_dc_court_complexes` and
`sync_dc_case_types(est_code | None)`, and `sync_case_types(est_code)` for the High Court seats:
- each writes `master_sync_runs` and never deletes;
- an establishment no longer listed is deactivated;
- a code collision is reported and skipped.

Queue kind `masters`, refs `dc_states`, `dc_districts`, `dc_complexes:<dist_code>`, `dc_case_types:<est_code>`, in
the District Court window.

**`services/dossier.py`** (the existing apply, round 2):
- the District Court paths of the addendum (sections B and C);
- `case_processes`;
- the `hide_*` flags;
- advocate codes;
- `0` and space-only sentinels read as absent.

**`services/courts_admin.py`** (round 2), with `admin.courts`, everything audited:
- `list_courts(filters)`;
- `create_forum(name, level, ref_code, short_name, bench_location)`. The level is one of `hc`, `sc`, `tribunal`,
  `other`; `dc` is refused. The code format, uniqueness against courts and offices, and the name (unique without
  regard to case among active forums) are checked;
- `update_forum` (name, short name, place; `ref_code` only while no case uses it);
- `deactivate_forum` and `reactivate_forum` (deactivation refused while a manual case of the forum is Open, with the
  count named);
- `create_case_type`, `update_case_type`, `deactivate_case_type` and `reactivate_case_type`, only on forums;
- `queue_case_types(court)`, only on NAPIX courts: it only enqueues, with `admin.masters_sync` or `admin.courts`.

`services/offices.py` also refuses an office code equal to any court `ref_code`, which already exists for `GHC`.

**`services/case_entry.py`** (round 3):
- `lookup(session, actor, member, court, identity, settings, clients) -> LookupResult`. It validates, runs the local
  checks, applies the guard per family, runs the NAPIX search, and writes the lookup row (decisions 30 to 32 and 53).
  It answers `unavailable` instead of raising for the refusals and failures of decision 53. It never creates a
  manual case.
- `save(session, actor, member, lookup_id, values, *, confirm, office_code, unit_code, officer_user_id)`:
  - it re-checks the lookup (same person, unexpired, unused);
  - it takes `case_dedupe.lock_number` and re-runs the duplicate check (409 `held_elsewhere` or `already_held`);
  - **when found and confirmed**, it claims the found case with `ownership.claim(..., via_entry=True)`, writes the
    entry (state `court`, version `entered`) and queues nothing more, because the lookup already fetched the
    dossier;
  - **otherwise**, it creates the manual case (`get_or_create_case` is bypassed: a new `Case` with
    `first_seen_source = manual`, `ref_no` on the court's `ref_code`), projects the values (decision 36), claims it,
    writes the entry (state `manual`, version 1, the re-check ladder set when the court has a family), and writes the
    `case_entered` event and `case_entry.created`.
- `correct(...)`, `hearing_update(...)` and `ask_holder(...)` (decisions 38, 42 and 33).
- `project(session, case, values)`: the one writer of the projected columns, used by save, correct and hearing
  update. It is never called on a case in state `court`.
- `entry_for_case(session, viewer, case)`: the entry and its versions, for the case detail. The reader's sight of
  the case is checked first.

**The matching flow (inside `lookup`), in order:**
1. **A CNR was given** (High Court or district court only):
   - a case holding it → `found`, `held_elsewhere` or `already_held` (decision 32);
   - an open manual entry with it as `typed_cnr` → `held_elsewhere` or `already_held`;
   - otherwise Search by CNR through the court's family client. A dossier with that `cino` → `fetch_dossier`
     (stores it) → `found`. A 628 or an empty dossier → `not_found`.
2. **A number was given:**
   - the number key (or filing key) in that court, among cases and open manual entries → `found`, `held_elsewhere`
     or `already_held`. A provisional court row without a CNR counts as a found court record ("listed in the
     court's cause list");
   - a court with no family → `not_covered`;
   - otherwise Search by Case Number (or by Filing Number) with the type's `case_type_code`, then
     `store_search_rows`:
     - exactly one row with the same number and year → `fetch_dossier` → `found`;
     - several rows → `found` with `candidates`, and the officer picks one, which is then fetched;
     - none → `not_found`.
3. **Every route ends by reading the acting department's band** from `case_office_scores` for the found case, for
   decision 31.

**`services/case_chain.py`** (round 3):
- `link(actor, member, case_a, case_b, relation, position, note)` and `end(actor, member, link, reason)`;
- `chain(viewer, case)`, ordered by court level and link, with sight checked per case;
- `suggestions(viewer, case)`, from `case_lower_courts` against held cases.

**`services/documents.py`** (round 3). On upload of `uploaded_order`:
- refused unless the case's entry is `manual`;
- the order date, kind and confirmation are required;
- visibility is `counsel_shared`;
- the `orders` row is written (`source = upload`) in the same transaction;
- the existing text, sections, next-date and SourceTrace steps follow.

`services/insights_facts.py` (round 3) is reader version 3 (decision 47). `services/matching.py`,
`services/visibility.py` and `case_dedupe.py` take the hold-back and exclusion rules of decisions 37 and 39 (round 4
for the hold-back, round 3 for the exclusion). `services/data_health.py` gains the `manual_entries` block.

**`services/entry_recheck.py`** (round 4):
- `due(session, now, caps)`;
- `recheck(session, clients, entry)` (the queue handler for `entry_recheck`), which writes `case_entry_matches`,
  the alert and the `court_record_found` event, and sets the next rung;
- `candidates_for_court_row(session, case)`, called from `case_dedupe.check_cases`;
- `confirm(actor, member, match)`, which adopts or reverse-merges (decision 40) and queues the dossier;
- `reject(actor, member, match, remark)`;
- `on_dossier_applied(case)`: state `court`, version `court_linked`, ladder stopped.

**`services/hearing_reminders.py`** (round 4): `raise_due(session, today)`, which creates and closes
`hearing_update_due` alerts (decision 43).

**`services/tracking.py` and `services/runner.py`** (round 4):
- family routing of `dossier`, `order_pdf` and `status_batch` refs;
- the District Court branch of `rolling_refresh_refs` and `enqueue_status_batches` (decision 48).

**`services/case_import.py`** (round 6):
- `check(actor, member, file_bytes, file_name)`: the scan, the read and the row checks; it writes the import, rows
  and fingerprint;
- `start_lookups(import)`, which enqueues `entry_lookup` per ready row;
- the `entry_lookup` queue handler, which runs `case_entry.lookup` as the import's membership;
- `apply(actor, member, import, expect, confirm_rows)`, which runs `case_entry.save` per row in one transaction and
  writes one `case_import.applied` audit row with counts;
- `template()`.

## API

Every endpoint checks the named function in the acting membership and visibility on the server. Every new or changed
operation gets its entry in `backend/aslms/api/apidocs/` (tests refuse a gap) and the regenerated reference
(row 283).

| Method and path | Function | Request / response (short) | Rules |
|---|---|---|---|
| GET `/reference/courts` | signed in | `?level&family&district&q&active` → `{items: [{id, name, short_name, level, family, est_code, ref_code, district, complex, place}]}` | active rows for pickers; no NAPIX call |
| GET `/reference/courts/{id}/case-types` | signed in | → `{items: [{id, short_name, full_name, source}], loaded: bool}` | `loaded` false for a NAPIX court with no master yet |
| GET `/admin/courts` | `admin.courts` | filters, paging; with inactive rows and counts of cases | Super Administrator |
| POST `/admin/courts` | `admin.courts` | `{name, level, ref_code, short_name?, place?}` → the court | forums only; 409 `code_taken`, 400 `bad_level` |
| PATCH `/admin/courts/{id}` | `admin.courts` | `{name?, short_name?, place?, ref_code?}` | forums only; 409 `code_in_use` |
| POST `/admin/courts/{id}/deactivate`, `/reactivate` | `admin.courts` | `{reason}` | forums only; 409 `open_cases` |
| GET/POST `/admin/courts/{id}/case-types`, PATCH `/admin/case-types/{id}`, POST `/admin/case-types/{id}/deactivate`, `/reactivate` | `admin.courts` | `{short_name, full_name?}` | forums only; 409 `name_taken` |
| POST `/admin/courts/{id}/load-case-types` | `admin.courts` or `admin.masters_sync` | → `{queued: bool}` | NAPIX courts only; only enqueues |
| POST `/case-entries/lookup` | `cases.enter` | `{office_code?, court_id, cnr?} or {…, case_type_id, number, year, number_kind}` → `{lookup_id, outcome, reason?, calls, found?: {case summary + court fields}, candidates?, band?, holder?: {department, ref_no, office}}` | decisions 30–32, 53; 400 `bad_field`, `cnr_court_mismatch`, `no_case_types` |
| POST `/case-entries` | `cases.enter` (+ `cases.allot` for Assign Now) | `{lookup_id, office_code?, confirm: bool, candidate_cnr?, values, unit_code?, officer_user_id?}` → `201 {case_id, ref_no, state}` | 409 `held_elsewhere`, `already_held`, `lookup_expired`, `lookup_used`; 400 `bad_values` |
| POST `/case-entries/ask-holder` | `cases.enter` | `{lookup_id, remark}` → `204` | the asker's own unexpired `held_elsewhere` lookup, the case still held by another department; any other lookup 409 `lookup_expired` (third review pass) |
| GET `/cases/{id}/entry` | case sight | → `{state, origin, entered_by, current: values, versions: [...], matches: [...] (holder only), recheck: {next_at, count}}` | 404 when no entry |
| PATCH `/cases/{id}/entry` | `cases.enter` + holder rule | `{values (changed only), reason}` → the entry | 409 `court_field` on linked cases; 409 duplicate codes |
| POST `/cases/{id}/hearing-update` | `next_dates.review` + holder rule | `{hearing_date, what_happened, outcome, next_date?, next_purpose?, no_date_reason?, decision_date?, disposal_nature?}` → the case brief | manual cases only (409 `not_manual`) |
| POST `/cases/{id}/entry/matches/{mid}/confirm`, `/reject` | `cases.enter` + holder rule | reject `{remark}` → the match with `result` | round 4 |
| GET `/cases/{id}/chain`, GET `/cases/{id}/chain/suggestions` | case sight | → `{earlier: [...], later: [...]}` with summaries for cases not visible | |
| POST `/cases/{id}/chain` | `cases.enter` | `{other_case, relation, position: earlier \| later, note?}` | 409 `cycle`, `exists`; sight of both |
| POST `/cases/{id}/chain/{link_id}/end` | `cases.enter` | `{reason}` | |
| POST `/cases/{id}/documents` (existing) | `documents.upload` | + `doc_type = uploaded_order`, `doc_date`, `order_kind`, `court_order_confirmed` | 409 `court_orders_from_court` on court cases |
| GET `/case-entries/imports`, GET `/case-entries/imports/template` | `cases.enter_bulk` | list of the department's imports; the template xlsx | round 6 |
| POST `/case-entries/imports` | `cases.enter_bulk` | multipart xlsx → `{import_id, rows, problems, fingerprint}` | 413 over 5 MB; 400 `bad_file`; 422 `infected` |
| POST `/case-entries/imports/{id}/lookups` | `cases.enter_bulk` | → `{queued}` | |
| GET `/case-entries/imports/{id}` | `cases.enter_bulk` | status, counts, rows (paged, filter by state) | |
| POST `/case-entries/imports/{id}/apply` | `cases.enter_bulk` (+ `cases.enter`) | `{expect, confirm: "all_exact" \| [row_no…]}` → counts | 409 `fingerprint_changed` |

Additive read-only fields:
- `GET /cases/{id}` and the list briefs gain `manual_entry: bool` and `court_family`;
- `GET /cases/{id}/orders` items gain `source` and `uploaded_by_office`;
- `GET /reference/labels` gains the court levels;
- `GET /admin/data-health` gains `manual_entries`.

**The holder rule:** the custody holder membership, or an officer of the owning department (active primary
ownership).

## Jobs

| Job / queue kind | Schedule or trigger | Lane, priority | What |
|---|---|---|---|
| `masters` refs `dc_*` | weekly, Sunday 04:45 IST; and Load Case Types | daily lane, District Court window | the DC masters (decision 27), about 286 District Court calls |
| `entry-recheck` (job) → `entry_recheck` (queue, ref = entry id) | daily 05:40 IST, plus +1 h after an `unavailable` save | daily lane, lowest daily priority | decision 41; caps `ENTRY_RECHECK_DAILY_MAX_HC` 200, `_DC` 500 |
| `hearing-update-reminders` | daily 07:30 IST | no court call | decision 43 |
| `dossier` / `order_pdf` / `status_batch` | existing | by family | District Court routing (decision 48) |
| nightly rolling refresh | existing 22:00 IST | daily lane | + District Court branch, `ROLLING_REFRESH_DAILY_MAX_DC` 300 |
| `entry_lookup` (queue, ref `<import id>:<row no>`) | Check the Court Records | request lane, priority 40 | per-import hourly caps (decision 49) |
| `case-imports-abandon` | daily 03:50 IST | none | imports not applied in 7 days → `abandoned` |

New settings (not secrets, in `config.py` and `.env.example` with defaults):
- `NAPIX_DC_STATE_CODE` 18;
- `NAPIX_DC_SEARCH_FLOOR` 50 (introduced by row 224, `napix-window-per-family` decision 5; this round uses it, it does not add it);
- `NAPIX_DC_STATUS_BATCH` (from round 1);
- `ENTRY_LOOKUP_TTL_MINUTES` 30;
- `ENTRY_RECHECK_DAILY_DAYS` 30 and `ENTRY_RECHECK_WEEKLY_DAYS` 7;
- `ENTRY_RECHECK_DAILY_MAX_HC` and `ENTRY_RECHECK_DAILY_MAX_DC`;
- `ROLLING_REFRESH_DAILY_MAX_DC`;
- `CASE_IMPORT_MAX_ROWS` 500 and `CASE_IMPORT_MAX_BYTES` 5,242,880;
- `CASE_IMPORT_LOOKUPS_PER_HOUR_HC` 150 and `_DC` 400.

`aslms` commands:
- `aslms masters sync --dc [--dry-run]` and `aslms masters sync --hc-case-types GAHC02,GAHC03,GAHC04`;
- `aslms courts list`;
- `aslms case-entries status`;
- `aslms case-entries recheck [--entry REF] [--dry-run]`;
- `aslms case-entries import FILE --as EMAIL --office CODE [--apply --expect FP]`.

## Tests

**Unit**
- `test_dc_client_paths_and_inputs`: every District Court path and input string as §10 and the stubs give them.
- `test_dc_http400_status_decrypted`: 628 → not found, 606 → input error, an unknown status → protocol error.
- `test_dc_token_mismatch_kept`.
- `test_napix_status_names` (604, 605, 606, 619, 620, 623).
- `test_napix_coverage_dc`: every path of the `dc/` inventory has a home in the addendum.
- `test_entry_values_model` (lengths, the minimum rule: court + type + number + year or a CNR, the CNR pattern and
  prefix).
- `test_recheck_ladder` (daily to day 30, then weekly; +1 h after `unavailable`; paused while Closed).
- `test_ref_code_for_dc_is_est_code`.
- `test_import_sheet_reader` (headers by text, 500-row and 5 MB limits, repeats inside the sheet, a non-zip file
  refused).
- `test_new_permissions_seeded` (`cases.enter` for Department Administrator and Department Officer;
  `cases.enter_bulk` for Department Administrator; `admin.courts` for no type).
- `test_audit_actions_registered`.
- The wording guards for the new texts.

**Database**
- Courts and forums:
  - `test_courts_family_checks` (a DC court without a family refused; a family without `est_code` refused);
  - `test_dc_master_sync_scripted` (complexes → courts with `ref_code = est_code`, a collision skipped and
    reported, a district matched only by exact name, an establishment no longer listed deactivated);
  - `test_forum_admin` (create, code rules against offices and courts, `ref_code` locked once used, deactivate
    refused with open manual cases, everything audited, non-super-admin 403);
  - `test_forum_case_types` (admin types only on forums; NAPIX rows read-only);
  - `test_dc_dossier_apply_from_samples` (both CNR samples: `ci_cri`, `court_no`, `hide_*`, advocate codes and bar
    numbers, `processes`, sentinels absent).
- Lookups:
  - `test_lookup_local_first_no_call` (a held CNR or number answers with 0 calls and no guard);
  - `test_lookup_found_hc_seat_gahc03` (the scripted gateway; `for_codes` used; the case stored and scored; one
    `case.search_court` row with `via: entry`);
  - `test_lookup_found_dc_number_then_dossier`;
  - `test_lookup_several_rows_candidates`;
  - `test_lookup_not_found_628_http400`;
  - `test_lookup_unavailable_each_reason` (switch off, budget per family, busy, per-user limit, timeout → outcome
    `unavailable`, never an error);
  - `test_lookup_not_covered_no_call`.
- Duplicates:
  - `test_lookup_held_elsewhere_summary_only` (no details of the other department's case);
  - `test_lookup_already_held`;
  - `test_save_duplicate_rechecked_under_lock` (two saves at once, one wins, the other 409).
- Saving and claiming:
  - `test_save_found_confirm_is_claim` (`ownership.claim` with `via: entry`, the officer as claimant, other
    recommendations closed, the custody leg to the entering membership);
  - `test_save_by_dept_officer_without_cases_claim` (`cases.enter` alone suffices for that case; Case Claim on
    another case still 403);
  - `test_save_manual_case_projection` (number fields, parties, advocates, next date as a manual `next_dates` row,
    `next_hearing_on` set, `first_seen_source = manual`, `ref_no` on the court code, no CNR);
  - `test_typed_cnr_never_in_cases_cnr`;
  - `test_entered_case_never_in_pool`;
  - `test_lookup_reused_from_recent_search`.
- Manual cases and the pipeline:
  - `test_manual_case_not_adopted_by_pipeline` (a cause list or search row with the same number creates its own
    row; `find_provisional` and the sweep skip the manual case);
  - `test_dossier_ref_refuses_manual`.
- Corrections:
  - `test_correct_entry_versions_and_audit` (a new version, reason required, before and after);
  - `test_correct_linked_case_court_field_refused`;
  - `test_versions_append_only` (UPDATE and DELETE refused).
- Update After Hearing:
  - `test_hearing_update_writes_hearing_next_date_version`;
  - `test_hearing_update_disposed` (status and disposal re-projected; `status_changed`);
  - `test_hearing_update_refused_on_court_case`.
- Uploaded orders:
  - `test_uploaded_order_creates_order_row` (source upload, `counsel_shared`, SourceTrace `pending`, text and
    sections read, `Uploaded by` in the order brief);
  - `test_uploaded_order_refused_on_court_case`;
  - `test_internal_documents_still_not_sent`.
- Insights and data health:
  - `test_insights_entry_group_counts` (a manual case in its entered group; the court category wins after linking);
  - `test_data_health_manual_entries_block`.
- Case chain:
  - `test_chain_link_rules` (no self, no cycle, sight of both, the department holds one, end once, never deleted);
  - `test_chain_suggestions_from_lower_courts`;
  - `test_chain_hidden_case_shown_as_summary`.
- Re-check and linking (round 4):
  - `test_recheck_finds_and_alerts_no_case_row_created`;
  - `test_recheck_respects_family_window_and_caps`;
  - `test_pipeline_court_row_raises_candidate_and_is_held_back` (not in the pool, not recommended);
  - `test_confirm_adopts_cnr_and_dossier_overwrites` (same `ref_no`; notes, custody and documents kept; typed values
    in version `court_linked`; ladder stopped);
  - `test_confirm_merges_unowned_court_row` (entries re-pointed, the court row merged into the manual case);
  - `test_confirm_owned_court_row_lists_duplicate`;
  - `test_reject_never_reproposes_cnr`.
- Reminders and District Court routing (round 4):
  - `test_hearing_update_due_raised_and_closed`;
  - `test_dc_refs_routed_to_dc_client` (`dossier`, `order_pdf`, `status_batch`);
  - `test_rolling_refresh_dc_branch_cap`;
  - `test_dc_call_never_moves_hc_window` (with row 224).
- Bulk entry (round 6):
  - `test_import_check_no_calls`;
  - `test_import_lookups_capped_per_hour`;
  - `test_import_apply_fingerprint` (a changed database or file → 409);
  - `test_import_apply_claims_each_row_audited`;
  - `test_import_file_never_stored` (no `documents` row; only the sha256);
  - `test_import_infected_refused`.
- Migrations: `test_migration_0045`, `test_migration_0046` and `test_migration_0047` (up, down refusals, up again;
  seed and migration agree on reference rows).

**API**
- One test per endpoint for function and visibility (403 or 404 for the wrong function or office).
- apidocs entries present.

**Frontend (round 5)**
- Vitest for the Enter a Case steps per court family.
- Comparison differences.
- Badge and rail actions shown by function.
- Chain panel.
- Courts and Forums.
- uicheck states:
  - the form at each step;
  - found, held elsewhere, not found, unavailable and not covered;
  - a manual case page;
  - a found-later notice;
  - Courts and Forums;
  - the sheet review;

  each at 375, 768, 1024 and 1280 px.

## Verification

1. **Round 1, the live check.**
   - The run log shows at most 10 District Court calls, every one in `napix_call_log` with `api LIKE 'dc-%'` and its
     rate count in the District Court window.
   - The High Court window is unchanged before and after (`aslms system-health`).
   - The samples are in `docs/specs/samples/dc/`.
   - The report states the case-number, filing and batch answers.
   - `test_napix_coverage_dc` passes on the new inventory.
   - The owner approves the addendum.
2. **Round 2.**
   - After `migrate` and `init`: `aslms courts list --level sc` shows `SCI`, and the four High Court seats have
     `napix_family = hc`.
   - `aslms masters sync --dc` (switch on for the run) gives about 250 courts with `napix_family = dc` (the exact
     count printed), each with `ref_code = est_code`, 0 collisions (or each one named), and every establishment with
     case types (or listed).
   - `napix_call_log` shows about 286 District Court calls and no High Court window change.
   - Three High Court calls give case types for `GAHC02`–`GAHC04`.
3. **Round 3**, on a test department in development:
   - enter a held High Court case by number: `found`, 0 calls, Confirm and Claim → an `ownership.claim` audit row
     with `via: entry`;
   - enter a Supreme Court case with a forum type: `not_covered`, saved as a Manual Entry with
     `ASLMS/SCI/CASE/2026/000001`, the case in Case Inbox with the badge;
   - Edit Entry twice, giving versions 2 and 3 with reasons;
   - Update After Hearing → a next date in My Calendar;
   - upload a Court Order → text read, and the order cited "Uploaded by …" in an Assistant answer;
   - link a district case as the earlier stage → the chain shown on both pages;
   - try the same number from another department → `held_elsewhere` naming the holder.
4. **Round 4.**
   - `aslms case-entries recheck --dry-run` lists the due entries per family within the caps.
   - The scripted test passes for confirm, merge and reject.
   - Seed one manual High Court case whose real CNR is held. The next re-check raises one "Court Record Found"
     alert; This Is Our Case keeps the ASLMS number and applies the dossier.
   - The 07:30 job raises "Enter What Happened" for a manual case whose date has passed.
   - A found district case is in the 22:00 rolling refresh, counted in the District Court window.
5. **Round 5.** uicheck shows 0 findings on the new routes and states. The owner's browser check of the steps at 375
   and 1280 px.
6. **Round 6.** A 20-row sheet: Check (no calls), Check the Court Records (calls within the caps), Apply with the
   fingerprint → 20 entries, each with its claim and entry audit rows, one `case_import.applied` row, and no
   `documents` row for the sheet.
7. **Every round.** `ruff check` clean, `pytest -q` green, the frontend suite green, and the apidocs and reference
   regenerated (row 283).

**Amended 5 Dec 2026 by the approval of row 224 (`napix-window-per-family`):** round 1's live check may make an 11th call, one Overview call between two District Court calls, to settle which allowance Overview counts against; round 2's design adds the runner's District Court branch (bands, probe, reserves, a queue row's family), which row 224 leaves out; `NAPIX_DC_SEARCH_FLOOR` and the per-family guard come from row 224.

## Open questions

None. Every point the owner decided on 5 Dec 2026 is applied as decided. Four points are design choices, and the
owner confirms them by approving this note:
- the Excel sheet as an upload outside the permitted types, scanned and never stored (decision 49);
- the case-type master and one Current Status batch inside the live check's budget of about 10 calls (decision 56);
- district courts numbered on their `est_code` (decision 25);
- the defaults of `cases.enter_bulk` (Department Administrator only) and the file starting with the person who
  entered it (decisions 49 and 29).

## Deviations

**Round 1 (`dc-client-live-check`, row 293, built 6 Dec 2026):**
- The HTTP 400 status mapping also reads 600 as not found (as the 200 path does) and 607 and 608 (the filing-number
  input errors) as input errors, beside the 628 and 603–606, 619, 620, 623 named in "Services". Any other status is a
  protocol error, as written.
- `NAPIX_STATUS` already held 604, 605 and 606; round 1 adds 619, 620 and 623, with their meanings in
  `services/napix_reference.py` (a test keeps the two tables equal).
- `NAPIX_DC_STATE_CODE` and `NAPIX_DC_STATUS_BATCH` are added in round 1 (the "Jobs" list names them, with no round).
  The batch defaults to 250, not 1: the live check answered a batch of 3, and the ceiling is the same gateway's
  query-string limit as the High Court's (HTTP 414 above about 300). Nothing reads either setting before round 4.
- The live check's input-error call (decision 56, call 5, case type 0) answered 628, so no input-error form was seen
  live; the mapping rests on the specification and the unit tests.
- The probe writes no District Court sample of the Overview answer, and the District Court inventory is its own file
  (`docs/specs/napix_dc_field_inventory.md`, `aslms napix-fields --dc`); the DC addendum is §F of
  `docs/schema/napix_coverage.md` with inventory-style paths, and `test_napix_coverage_dc` checks paths only, because
  its columns come with migration 0045.
- Overview counted against the District Court allowance (998, 997, 996). Moving it into `dc` in `families.py`
  (`napix-window-per-family` decision 2) is not done in round 1; it is left for the owner to place.

**Round 2 (`courts-and-forums`, row 294, built 6 Dec 2026):**
- The services named `services/master_sync.py` and `services/dossier.py` are the existing `services/masters.py` and
  `services/cases.py` (where the masters sync and the dossier, Current Status and Show Business apply already live);
  the new functions are `sync_dc_state_master`, `sync_dc_district_master`, `sync_dc_court_complexes`,
  `sync_dc_case_types`, `sync_hc_case_types`, `sync_dc_masters` and `dc_plan` there, and `apply_show_business` in
  `services/cases.py`. `sync_case_type_master` takes the master kind and touches only `source = napix` rows.
- `ck_courts_dc_napix` is written `court_level <> 'dc' OR napix_family IS NOT NULL` instead of `... OR napix_family =
  'dc'`: a CHECK passes when it is NULL, so the written form let a District Court without a family through (found by
  `test_courts_family_checks`). With `ck_courts_family_level` the meaning is the one the design gives.
- The runner's District Court branch is the smallest one: a `masters` row whose ref starts `dc_` is claimed only while
  the District Court window's remaining count is unknown or at least `NAPIX_LIVE_RESERVE` (`queue.claim(...,
  exclude_dc=True)` otherwise); there is no separate District Court probe (the High Court Bench Master stays the
  probe, row 224) and the High Court bands still apply to every row. Spawned `dc_*` rows and Load Case Types take a
  new queue priority `masters_dc` (65) in the daily lane (a load-lane parent spawns into the daily lane; a request-lane
  parent keeps its person).
- `dc_complexes:<dist_code>` reads the district's name from the result of the latest `dc_districts` row (kept as
  `districts`), else from what is held.
- An establishment listed under a second district while it is active stays where it was first listed and is reported
  `also_listed` (Majuli's `ASJR06`); an inactive one moves. An establishment whose code is an office code, another
  court's `ref_code` or a court of another family is skipped and reported (`collisions`).
- The weekly job `masters-dc-weekly` (Sunday 04:45 IST, `schedules.enqueue_dc_masters`) also queues
  `hc_case_types:<est>` for every active High Court seat other than `NAPIX_EST_CODE` (whose case types come with the
  daily `all`).
- Error codes the API table leaves unnamed: `not_forum` (409) for a change to a court or case type read from NAPIX,
  `not_napix` (409) for Load Case Types on a forum, `bad_code`, `bad_name`, `bad_reason`, `bad_filter` (400), and
  `name_taken` (409) also for a forum's name and for reactivating a forum whose name an active forum now has.
  `bad_level` (400) is also the answer for an unknown level. `/admin/case-types/{id}/deactivate` and `/reactivate`
  take an optional `{reason}`.
- `GET /admin/courts` pages by `limit` (1–200, default 50) and `offset`; inactive rows come last. `GET
  /reference/courts` filters `district` by a district's id. Both search `q` in the name, short name, codes, complex,
  district name and place.
- `GET /reference/labels` gains `court_levels` as `{code, label}` (High Court, District Court, Supreme Court,
  Tribunal, Other Court or Forum) from a fixed list in `services/reference.py`, `court_level` being a database enum.
- The `aslms masters` group holds `sync` (the five High Court masters, as `sync-masters`, which stays), `sync --dc
  [--dry-run]` and `sync --hc-case-types CODES`; `--dry-run` prints `dc_plan` (what is held and the calls a run would
  cost) and makes no call. `aslms courts list` takes `--level`, `--family`, `--q` and `--inactive`.
- The Insights case-type list (`/admin/insights/case-types`) and `aslms insights groups check` list the case types of
  the High Court seats and the forums only, not the District Court masters' per-establishment types; a forum type,
  which has no court code, sorts after the coded ones. `case_filters.matching_case_types` compares short names in SQL
  (the District Court masters add thousands of rows).
- Audit actions `court.created`, `court.updated`, `court.deactivated`, `court.reactivated`,
  `court.case_types_requested` and `case_type.created`, `.updated`, `.deactivated`, `.reactivated` (registry and
  portal names). The seed's `SCI` row writes no audit row (reference data, the 0016 precedent).
- Overview's move into `dc` (row 302) is done here: `families.EXTRA_PATHS` and `extra_paths`, used by
  `napix_window.family_condition`; the Connection test guard and the System Health console read each API's family
  (`ApiEntry.family`) and the family's search floor (`napix_window.search_floor`). `tools/dc_probe.py`'s Overview step
  writes no sample (row 303, point 4).
- `aslms masters sync --dc` and `--hc-case-types` (review finding, 7 Dec 2026): the recorder is built with a session
  factory, so every call row is committed apart and a failed call's row is written whatever happens to the master
  writes; the recorder is flushed once more when the run ends, also on an error. In `sync_dc_masters` a District Court
  call that fails with no data, wrong parameters, the gateway, a protocol error or a time-out is counted in
  `MasterReport.failed`, named in `errors` (`district 322 court complexes: NapixNotFound: ...`) and skipped, as the
  queue runner skips the item; nothing held is changed for it (a district whose court complexes failed keeps its
  establishments, none deactivated). A failed state master is skipped; a failed district master ends the run, as
  there is nothing more to read (the districts already held are not used as a fallback). An authentication error
  stops the run, since every later call would fail alike. The CLI exits 1 when any call failed and was skipped
  (run again to retry them) and 2 when an error stopped it. `aslms masters sync` without options (the five High Court
  masters) still stops at the first failure, as `sync-masters` does, but now with every call row written.

### Round 3 (`manual-case-entry`, backlog row 295, migration 0046)

- **Migration.** Autogenerated against a scratch database at 0045 (the dev database is at 0044: 0045 is merged but
  not deployed), then reviewed. The actor foreign keys are written with their tables: the model's `use_alter`
  left them out of `op.create_table`, which showed as drift. The first draft of the unapplied, untracked file was
  removed and written again in full. The guard hook refuses edits to existing migration files, and the session's
  auto-mode refused an in-place script edit. The guard itself was not changed. The lookups CHECK
  `ck_case_entry_lookups_found` accepts a `found` lookup with `candidates` and no `found_case_id` (several court
  records found). Indexes added for the reads of this round and the next: `ix_case_entry_lookups_user_created`,
  `ix_case_entries_department_created` and the partial `ix_case_entries_recheck_due`.
- **`uploaded_order` is left out of the general upload types** (`GET /documents/types`). It is offered only by the
  court-order form of a manual case (round 5). The upload route takes it with `order_kind` and
  `court_order_confirmed`. A file already uploaded as an order of the case is refused as `duplicate`.
- **Confirming one of several candidates** claims the chosen court record. Its dossier is not fetched inline:
  `ownership.claim` queues the court refresh it queues for any claim (`_queue_court_refresh`, decision 1 of
  `ownership-refinements`). The lookup stays the only route that calls the court.
- **Our advocates' side while `our_side` is not given** is `respondent`, the side a department mostly stands on.
  A proforma party's advocates also go on the respondent side.
- **A filing number entered by hand** goes in the filing columns. Its `case_no_text` is
  `<short type>/<number>/<year> (Filing)`, so its number key never meets a registration number.
- **A lookup's NAPIX input error** (the court refusing the parameters) is `unavailable` with reason `gateway`, like
  any other court failure.
- **The `ask_holder` alert** is deduplicated per case, asking department and IST day (`ownership:ask_holder:<case>:
  <department>:<date>`). It goes to the holding department's `cases.allot` holders and to the custody holder, never
  to the asker. Severity `normal`.
- **The re-check ladder set at save** (the job is round 4): only for a court with a family. The first re-check is
  one hour after an `unavailable` lookup, otherwise the next day. `recheck_daily_until` is today (IST) plus
  `ENTRY_RECHECK_DAILY_DAYS`.
- **The holder rule's "officer of the owning department"** is a membership of the primary owner's department, not
  in `NOT_OFFICERS`, whose sight of the case is the department's `owner` basis (whole-department sight). An officer
  who works only on allotted cases acts through custody or allotment.
- **Lookup refusals are outcomes in the reference.** `Op.refusal_is_outcome` marks the operation
  (`x-aslms-court-refusal: outcome`, the court line without the 503 sentence). `test_openapi_docs` accepts such an
  operation with no 503 answer.
- **`order_no` became nullable** in `DocumentOrderOut`, `NextHearingOrderOut`, `NextDateOrderOut`,
  `NextDateReviewOrderOut` and `AssistantCourtOrderOut`, since an uploaded order has no court number. The next-date
  review row no longer prints "Order No." when the number is absent.
- **Added now so the code sets are complete:** renderers for `entry_match` and `hearing_update_due` (round 4 raises
  them) and the queue label "Rechecks of Cases Entered by Hand".
- **The general request kind `case_type`** has no details schema (`KINDS[case_type] = None`), like the other kinds
  except New User.
- **Chain suggestions** match a lower-court row to a held case by compacted number. The court name narrows the
  match when it names an active court exactly (its name or short name). Rows already linked are left out.
- **Deferred:** the reports' Court and Forum filter (decision 47's last point). It needs a report parameter and a
  portal control, so it goes to round 5.
- **Review fixes (7 Dec 2026).**
  - *Decision 37 in the sweeps.* The Sunday first-fetch sweep (`tracking.never_fetched_refs`, through
    `tracking.not_manual_entry`), Data Gaps' cases and the load report leave out a case entered by hand with no
    court CNR. The load report counts these cases apart, as `cases.entered_by_hand`. `provisional_without_cnr` no
    longer includes them. The Overview's "without details" figure still counts them (it is the cases found minus
    those with details).
  - *Edit Entry (decision 38).* The subject group and the next hearing date are checked only when the correction
    names them. A stored next hearing that has since passed, or a group turned off since, no longer blocks the
    correction of another field. A new next hearing in the past is still refused.
  - *Uploaded orders in the Case Assistant (decisions 44 and 45).* An uploaded court order
    (`sourcetrace_ingest.uploaded_order_nature`: a clean `court_filing` upload that an `orders` row of source
    `upload` points at, never private) is in the court-order corpus: This Case, My Cases and All Court Orders, the
    research search and the court-record view. It is left out of the filing corpus, so it is never read twice. The
    citation and the court-record view's order carry `uploaded_by` (`{code, name}`, additive and null otherwise),
    and the local model's source header reads "Court Order (Uploaded by <office>)". The typed details of a case
    entered by hand (`case_contexts` and `case_details`, through `manual_open`) go only to those who may open the
    case: the focus cases of the asker's own scope, or a citation's case they may open. A court passage of All Court
    Orders never brings them. To anyone else, the court-record view shows only the court and the number as entered.
  - *SourceTrace (decision 44, "as an uploaded court filing").* An uploaded order keeps `pending` and, like every
    uploaded court filing, waits for the case's CNR (sourcetrace-connector, decision 8: SourceTrace keys a case's
    material by CNR). It is sent once the case is linked to the court record. An order uploaded on a forum case,
    which never gets a CNR, therefore stays `pending` (counted as waiting for a CNR). **For the owner:** should such
    orders be sent with no CNR once the real connector's case key is known (row 36)?
  - `GapOrderCheckOut.order_no` is nullable, since Order Reading Checks now list uploaded orders.
- **Review fixes, second pass (8 Dec 2026).**
  - *The projected next hearing (decisions 36, 38 and 42).* `next_dates.project_entry_date` makes the entry's next
    hearing the case's one open manual date. A new date is entered as a manual row and closes the case's other open
    manual rows. No next hearing (the date cleared, or the case disposed) closes them all. Each closure is audited as
    `next_date.superseded_by_entry`. The table keeps one row per date (`next_dates`' unique key), so a date entered
    again after its row was closed reopens that row (`next_date.reopened`) and writes no second `next_date_entered`
    event.
  - *The holder's date and uploaded orders (decision 42).* On a case entered by hand and not linked, an open manual
    date dated today or later wins over a passed date read from an uploaded order (step 3 of `next-date-direct`). It
    also wins over a reading dated today or later that was made before the row was entered or last reopened (its
    `updated_at`), so a date the holder enters again after a reading closed it stands. A reading made after it (an
    order uploaded later) still wins and, being court-given, closes the manual rows as before. Court cases are
    unchanged.
  - *Archiving a wrong uploaded order (decision 44).* `domain.documents.live_order` leaves an archived uploaded order
    out of every next-date read: the reader's candidates and dry run, `is_current`, `current_order_condition`, the
    enter queue, `aslms next-dates direct` and `next_hearing.compute` (the latest order date and the step-2
    candidates). The archive also calls `next_dates.end_archived_order`, which does four things:
    - it closes the order's open rows (`next_date.ended_with_order` for a person's record);
    - it reopens the manual dates whose `next_date.superseded_by_court` audit row names the order (`next_date.reopened`);
    - it reopens the readings of the orders that are current again, if they were closed after the archived order came
      in;
    - it sets those orders back to `pending` (reading columns cleared, as `reread` does), so the 5-minute job reads an
      order that was read while the archived one was the latest. Then it refreshes the case's next hearing.

    The `document.archived` audit row carries the counts as `order_reading_ended`. Three new audit actions are in the
    registry and named in the portal.
  - *District Court lookups held until round 4 (finding 4, the first of the two options given).*
    `case_entry.DC_LOOKUPS_LIVE` is `False`, so a lookup at a District Court makes no court call. It answers
    `unavailable` with reason `napix_off`, writes no `case.search_court` row, and the save starts the re-check
    ladder. While it is `False` no District Court case is fetched or claimed, so the queue runner never calls the High
    Court with a District Court CNR. Round 4 (`manual-case-recheck`), which routes District Court dossier, order and
    status work, sets it to `True`; the District Court search tests set it already. The API reference's lookup text
    is unchanged, since `napix_off` is one of the reasons it names.
- **Review fixes, third pass (9 Dec 2026).**
  - *Edit Entry and the next hearing (decisions 38 and 42).* `case_entry.correct` projects the entry's next hearing
    again (`next_dates.project_entry_date`) only when the correction changes it: the date, or the status that decides
    whether the date counts. A correction of other fields (subject, our side, parties, the next purpose alone) still
    re-projects the case's columns, but it leaves the `next_dates` rows as they are. So a manual date that a later
    uploaded-order reading closed is not reopened, and that reading stays the next hearing. A correction that does
    change the date is entered as before and is the newer word. A change of status projects too, so a disposal closes
    the case's open manual dates even when the entry holds no typed date (a date entered through Next Dates, say).
    Update After Hearing always projects, since it records a new hearing. *Known, left for the follow-up row:* a
    correction of the next purpose alone still sets `cases.next_purpose`. While the next hearing is an uploaded
    order's date, the entry's typed purpose can therefore show beside that date (review advisory 3, recorded rather
    than changed in this pass).
  - *Ask the Holding Department keyed on the lookup (decision 33).* `POST /case-entries/ask-holder` takes
    `{lookup_id, remark, office_code}` in place of `{case_id, ...}`. The duplicate screen's held-elsewhere answer gives
    no case id, and the asker cannot open the case to find one. A raw case id let any `cases.enter` holder send the
    alert, and learn from 204, 409 or 404 whether another department held a case. The lookup must be the asker's own
    (`user_id`), not expired (`ENTRY_LOOKUP_TTL_MINUTES`) and `held_elsewhere`. Its department must be the acting
    department (the lookup's when `office_code` is not given), and the case must still be held by another
    department. Every other case gets one answer, 409 `lookup_expired` ("check the court record again"), so the
    route is no oracle. The 404 and `not_held_elsewhere` answers are gone from the route. Asking does not use up the
    lookup (`used_at` stays for saves), and the alert stays deduplicated per case, department and day. The audit row
    `case_entry.ask_holder` also records `lookup_id`. The API reference and `docs/api` are regenerated, along with the
    portal's `openapi.json` and `schema.d.ts` (no screen calls the route yet; the portal is row 297).

### Round 4 (`manual-case-recheck`, backlog row 296, no migration)

- **Services as named, with these signatures.** `entry_recheck.recheck(session, hc, dc, ref, settings)` takes the
  runner's two clients and the queue ref (the entry id) in place of `(session, clients, entry)`; `confirm` and
  `reject` take the case and the match id (the API's `{ref}` and `{mid}`). `hearing_reminders.raise_due(session,
  today)` as written, with `close_for_update` called by Update After Hearing and `run_job` for the 07:30 job.
- **The ladder also pauses while a link candidate is open** (decision 41 names only Closed): the entry is not due and
  a queued re-check is skipped, so no second call is made while the holder decides. The rung is kept, so the entry is
  due again once the candidate is decided or the case reopened. A Closed case's re-check makes no call and leaves the
  rung as it was.
- **A re-check looks in the database first.** A held court row with the typed CNR, or with the entry's number key or
  filing key in its court (not merged, not a CNR the entry already had as a candidate), raises the candidate with no
  court call (`found_by` `pipeline`, outcome `found_held`). Only otherwise is the one court search made.
- **Re-check outcomes** kept in `last_recheck_outcome`: `found`, `found_held`, `not_found`, `input_error`. The court
  refusing the parameters (`NapixInputError`) and an entry whose case type has no court code (no master loaded) are
  `input_error` and move to the next rung; a gateway failure or time-out raises, so the queue row takes the queue's
  retry ladder and the entry's rung is unchanged. The system `case.search_court` audit row records `outcome` `ok`,
  `not_found` or `failed:input`, `created` 0 and the `entry_id`.
- **The first re-check after an `unavailable` save** is also queued as an `entry_recheck` row with `not_before` one
  hour later (owner decision 21), so it does not wait for the next 05:40 run.
- **Queue.** `entry_recheck` rows take priority 90 in the daily lane (the lowest daily priority), `requeue` and
  `as_new` like the nightly refresh. `aslms case-entries recheck --entry REF` queues one case's re-check at the
  request priority (it refuses a linked, Closed or not-covered entry and one with a candidate open).
- **The hold-back** (`visibility.held_back`, `in_pool`) covers the pool basis, the Pool list (`pool_stmt`), the claim
  lists (`claimable_condition`) and the engine. Beyond the design's two points:
  - a claim of a held-back court row that no department holds answers 409 `held_back` (`ownership._claim_state`), so
    no department claims it from a stale screen or a suggestion while the holder decides; the claim's API reference
    names the code;
  - the engine expires the row's open engine recommendations with the reason "held back: the court record may be a
    case entered by hand" and writes none (a department's suggestion stays); they come back on the rescore that
    follows the decision (confirm as `held_elsewhere`, reject, or supersede rescore the court row);
  - the lookup and the save treat a held-back court row as held by the manual case's department
    (`case_entry._strongest`): `held_elsewhere` for another department, `already_held` for the holder's own.
- **The reverse merge** is `case_dedupe.merge_court_row`. The court row's own documents (group `court_record`, the
  order PDFs the pipeline stored, content-addressed) are not portal records for it (`portal_records(...,
  court_documents_ok=True)`): they move to the manual case with the merge, as do its watchlist rows. Any other record
  (ownership, custody, notes, closures, drafts, department documents, a person's next date, conversations) makes the
  result `held_elsewhere` and lists the pair in Possible Duplicates. The audit row is `case.merged` with `direction:
  "court_row_into_entry"` and the event `case_merged`.
- **A confirmation that ends `held_elsewhere`** is written as status `confirmed` with result `held_elsewhere`: the
  candidate is decided, its CNR is never proposed again for the entry, the hold-back ends and the court row is
  rescored, and the ladder goes on.
- **The link completes** in `court_search.fetch_dossier` (`entry_recheck.on_dossier_applied`), which every dossier
  route uses (the lookup, the queue runner's High Court and District Court paths). An entry links only when its case
  holds the court's CNR and a full record, so a dossier that fails leaves the entry manual with the CNR adopted and
  the dossier on the queue's retry ladder.
- **Alerts.** `entry_match` goes to the owning department's office (dedupe key `entry_match:<match id>`), to the
  custody holders and the department's `cases.enter` holders; it is closed `done` on confirm or reject and `expired`
  when the candidate is superseded. `hearing_update_due` goes to the custody holder's office and holders; with no file
  holder (or none reachable), to the owning department's `next_dates.review` holders. The 07:30 job also closes as
  `expired` an open reminder that is no longer due (the case linked, disposed, Closed or given a later date). The
  passed date is the latest open manual `next_dates` row before today, and a `case_hearings` row of source `manual`
  on or after it counts as the update.
- **Row 306 folded in where round 4 touches the same code:** Edit Entry that changes the court, type, number or year
  of a manual case starts the ladder afresh from the next day (cleared for a court without a family) and supersedes
  an open candidate found for the old identity; `_same_search` reads a Search audit row without a court as the
  configured `NAPIX_EST_CODE` in place of the `GAHC01` literal. The other advisories stay in row 306.
- **District Court routing.** A `dossier` or `order_pdf` ref is the District Court's when its first six characters
  are the `est_code` of a court with the `dc` family (`QueueRunner.family_of`). A District Court dossier is fetched by
  CNR only; a `<est>|<number>` ref is never queued for a District Court (the Sunday first-fetch sweep leaves out typed
  District Court numbers) and is refused if found. District Court status batches are refs `dc:<date>:<n>` in blocks of
  `NAPIX_DC_STATUS_BATCH` (250, from round 1), and the High Court batches leave District Court cases out.
  `queue.DC_ROW_SQL` names these rows and the re-checks of District Court entries, so they wait while the District
  Court window is below its reserve. The High Court bands still apply to every row (round 2's deviation stands): a
  low High Court window also holds District Court work back, but a District Court call never moves the High Court
  window.
- **The nightly refresh's District Court branch** reports its counters under `dc` in the `nightly-refresh` run (the
  same keys as the High Court's), with its own cap `ROLLING_REFRESH_DAILY_MAX_DC` (300; 0 switches the branch off)
  and the same follow-up and early-refresh rules.
- **`DC_LOOKUPS_LIVE` is `True`.** District Court lookups search the court through the District Court client in the
  District Court window; setting it to `False` holds them again (the test of the held form is kept).
- **Schedules.** `entry-recheck` (05:40 IST) is listed in the plain schedule of Data Collection; `hearing-update-
  reminders` (07:30 IST) is not data collection. Both are in `SCHEDULER_JOBS` for the job repair.
- **Audit action names in the portal** (`AUDIT_ACTIONS`): "Case Linked to the Court Record", "Court Record
  Confirmed: This Is Our Case" and "Court Record Marked Not Our Case". The two new enum fields of `CaseEntryMatchOut`
  are listed as not shown until round 5.
- **No link without This Is Our Case (review fix).** `on_dossier_applied` links an entry only when its holder
  confirmed that very CNR (`entry_recheck.confirmed_match`); a manual case holding a CNR and a full record without
  one stays `manual`, with a warning logged and no version, audit row or event. `POST /cases/{ref}/fetch-court`
  answers 409 `manual_entry` before any guard (no court call, no audit row) for a case entered by hand whose entry is
  still `manual`, unless This Is Our Case already gave it a CNR, in which case it fetches that dossier as the queued
  one would (`court_search.refuses_fetch`); the service refuses the same way. The case page hides Fetch From Court
  when `manual_entry` is true. The API reference names the code.
- **A superseded candidate may be proposed again (second review fix).** Only a correction of a field the re-check
  searches by (`case_entry.SEARCH_KEY`: court, case type, number kind, number, year, CNR) restarts the ladder and
  supersedes the open candidate; a change of `number_as_printed` alone keeps both. A superseded candidate is no
  decision: decision 41's "not rejected" reads as every CNR the holder decided (rejected, or confirmed), so the
  re-check and the database step may find a superseded CNR again, and `raise_candidate` reopens that same row (the
  unique `(entry_id, cnr)` of the applied migration 0046 keeps one row per CNR): status `open`, the decision fields
  cleared, `found_by`, summary and court row of the new finding, a fresh `entry_match` alert and `court_record_found`
  event keyed by the superseded row's decision time (the old alert stays `expired`). The earlier supersede stays on
  record in the entry's `corrected` version and its audit row. Not Our Case still bars a CNR for good.
- **Fetch From Court by court family (second review fix, decision 48).** `court_search.fetch_family` names the
  family of the case's court: `POST /cases/{ref}/fetch-court` runs the guard and window of that family, and a District
  Court case is fetched by its CNR through the District Court client (`fetch_court(..., dc=...)`), as the queued
  District Court dossier is; the audit row carries `family: "dc"`. A court with no NAPIX family (a forum) or a
  District Court case without a CNR answers 400 `bad_input` before any guard; a District Court fetch without a District
  Court client is refused 503 `napix_off`, never sent to the High Court. The High Court path is unchanged.
- **The ladder by IST day (extra fix round).** A rung keeps the exact time of the last re-check plus a day (or
  `ENTRY_RECHECK_WEEKLY_DAYS`), but the 05:40 IST job queues every entry whose rung falls before 00:00 IST tomorrow
  (`entry_recheck.due_before`), not only those whose rung has passed: a re-check always runs after 05:40, so a strict
  `rung <= now` made the daily ladder run every other day and the weekly one every 8 days. The same rule covers the
  ladder after the +1 h re-check of an `unavailable` save (still queued at save with its own `not_before`, which the
  job never moves) and after an Edit Entry reset. `waiting_recheck` on data-health still counts rungs already passed.
- **Status batches read per court family (extra fix round).** The data-health snapshot's `status_batches` reads High
  Court refs (`<date>:<n>`) only, as before District Courts; the District Court's `dc:<date>:<n>` batches have their
  own block `status_batches_dc` (additive, optional in `DataHealthOut`, in the API reference). The data-health report
  keeps Status Batches Done and Failed for the High Court and adds District Court Status Batches Done and Failed.
  One helper reads the day after a `dc:` prefix (`reporting_common.batch_day_of`). The portal does not show the new
  block yet.
- **Claim offered only from the pool (extra fix round).** The case page's `claimable`, Search's `in_pool` and
  `claimable`, the cause list's `in_pool` and `unclaimed` facts and counts, and the State dashboard's not-claimed
  counts and hearings read `visibility.in_pool` (never owned and not held back) in place of `never_owned`, so a
  held-back court row is not offered for a Claim that answers 409 `held_back`.

### Round 5 (`manual-case-entry-portal`, backlog row 297, no migration)

- **Enter a Case is a page with the stepper card** (`/case-entries/new`): the Action dialog template's head (Stepper),
  body and footer (Back on the left, one primary on the right) laid on a page, so the address can carry what Search or
  a chain suggestion knows (`court`, `est`, `cnr`, `type`, `type_name`, `number`, `year`, `kind`, `printed`). On phones
  the card fills the page. `/case-entries` alone has no page (`CRUMBS_WITHOUT_PAGE`).
- **The department is chosen in step 1** when the login enters for several departments, because the lookup is made
  for one department (its band and the holder rule depend on it); step 3 shows it as "For: <department>". A login
  with `cases.enter` in no department's membership sees one line saying so.
- **Case Inbox's primary.** Enter a Case is the header's one primary; under it the filters' Search and Apply draw as
  secondary through a kit context (`PagePrimaryTaken` in `layout.tsx`, read by `FilterCard` and the filter bar).
- **Holder actions by the page's sight.** Edit Entry, Update After Hearing, This Is Our Case / Not Our Case, Link
  Another Stage and End Link show by function (`cases.enter`, `next_dates.review` for the hearing) and the holder rule
  as the page can see it (the case is with the reader, or the owning department is one of the reader's); the API
  checks the exact rule and its 403 `not_holder` is put in words. The writes send the owning department as
  `office_code` when it is one of the reader's.
- **The Entry Record** reads `GET /cases/{ref}/entry` on every Details tab and shows nothing on 404, so a case entered
  by hand and later linked to its court record keeps its record. The Insights group is not printed there (the group
  names are readable only with `admin.insights_groups`).
- **Edit Entry** sends only the changed fields: empty lists and blocks of empty lists read as absent, so untouched
  parties and advocates are never sent. On a manual case the court, type, number and year can be corrected too.
- **Update After Hearing** uploads the order of the hearing after the update is saved, dated the hearing date; when the
  upload fails the update stands and the toast says to upload the order from the Orders tab.
- **The order's tick in Update After Hearing** (review fix, 12 Dec 2026). Decision 44's tick "This is the court's
  order as issued" is part of the shared order fields, so Update After Hearing asks for it as Upload a Court Order
  does: it shows once a file is chosen, nothing is saved (neither the update nor the order) until it is ticked, and
  choosing another file clears it. `orderForm` sends `court_order_confirmed` as the person ticked it, never filled in
  by the portal. The first build sent `true` with no tick; no deviation from decision 44 remains.
- **The manual case page** shows "This case was entered by hand…" in place of the provisional and not-fetched banners
  (Fetch From Court is never offered for it), and the rail card "Entered by Hand" (open at every width) with the
  Manual Entry badge as its collapsed fact.
- **The Case Chain panel leads the Linked Cases tab** for every case (an empty chain says so). Link Another Stage
  finds the other case with the local search limited to cases the reader can open; a suggestion's Link presets the
  case and the earlier position.
- **Courts and Forums.** A court with no NAPIX family is a forum (the API answers `family` null). The Case Types page
  (`/admin/courts/{id}`) reads the court's name from the courts reference list (active, then all), as there is no
  single-court read. Load Case Types also shows on a NAPIX court's Case Types page, as a secondary button.
- **Missing Case Type? Ask for It** opens the General Request dialog with the kind `case_type`, the subject and the
  start of the description filled in, and keeps the officer on the form (`RaiseDialog`'s `initial`, `stay` and
  `onRaised`).
- **Confirm and Claim** is the button's whole label, with "For: <department>" printed above the comparison: a
  department's full name ("Directorate of Secondary Education, Kahilipara, Guwahati-19") made the button wider than
  a phone and the screen check wants one-line buttons. The band badge reads "Strong Match for Your Department" /
  "Possible Match for Your Department" so it fits a phone. The list fields' Add buttons are of the normal size (a
  small button outside a row is too small to tap on a phone).
- **The screen check's District Court Allowance states** (row 224) found two sections (the card sits inside Court
  Connections) and failed in strict mode at every width (this branch changes nothing on System Health, so `main` is
  the same); their locator now takes the innermost one. No screen changed.
- **Screen check:** 21 new states (`frontend/e2e/fixtures/entries.ts`) and the three new routes; run
  `20261211-2345` on a private network against temporary images, 1,124 tests at 375, 768, 1024 and 1280 px, 0
  findings.
- **The layout signature** (`layout-signature.json`) is regenerated for the new rules of `entry.module.css`,
  `admin.module.css` and `case.module.css`.
- **Stopped on three server-dependent items (11 Dec 2026), settled by the owner on 12 Dec 2026:** add the Dashboard's
  two attention items and the Insights group choice for officers in this round as small read-only server additions;
  move the reports' Court and Forum filter (decision 47's last point, deferred from round 3) to the follow-up row 311
  `reports-court-forum-filter`. "Enter From a Sheet" waits for `cases.enter_bulk` and the sheet screens (row 298).
- **The Dashboard's attention items** (owner, 12 Dec 2026). `GET /dashboard/me` gains two additive `attention` kinds,
  read-only and not audited:
  - `hearing_update_due` (badge "Enter What Happened"): the 07:30 reminder's rule (decision 43,
    `hearing_reminders.due_stmt`, shared with the job): a case still a Manual Entry, Open, not merged, not disposed,
    whose latest hearing date entered by hand passed with no hearing update since and no date to come. Title "Hearing
    passed, nothing recorded", detail "Hearing of <date>, <n> days ago", `date` the hearing date.
  - `manual_no_next_date` (badge "No Next Date", the design's "Manual cases without a next date"): a case still a
    Manual Entry, Open, not merged, not disposed, with no next hearing on or after today
    (`hearing_reminders.without_date_stmt`). A case due for "Enter What Happened" is listed once, under that kind.
    Title "Give the next hearing date", detail "Entered by hand on <date>", `date` null.

  Both are scoped as the existing "Next Date to Enter" item: the caller holds `next_dates.review` and has a working
  basis on the case through a membership holding it (`next_dates.review_condition`), the case is visible to the
  caller and not merged. They come after "Next Date to Enter" and before "Due Soon", within the same `list_size`, and
  their cases give way in "Case Received". Both link to the case page, where Update After Hearing and Edit Entry are.
  The Case Assistant's My Work names them alike (`assistant_work.ATTENTION_LABELS`).
- **The Insights group for officers** (owner, 12 Dec 2026). `GET /case-entries/subject-groups` behind `cases.enter`
  answers `{items: [{id, label}]}`: the active subject groups in their own order, nothing else (no code, description,
  counts or inactive group). Enter a Case and Edit Entry read it for every officer who may enter a case, in place of
  `GET /admin/insights/groups`. A group turned off since the entry named it stays chosen in Edit Entry as "A Group No
  Longer in Use" and is not sent unless changed (the server checks the group only when the correction names it). The
  Entry Record still does not print the group.
- **Screen check for the additions:** the default dashboard fixture (`/`) lists both new kinds, and the steps that
  show Subject and Grouping open (`/case-entries/new (found, details)`, Edit Entry) now carry the group field from
  the synthetic `GET /case-entries/subject-groups`. The first run found the date of "Entered by hand on <date>"
  breaking over two lines in the narrow attention panel at 1280 px (`date-wrap`, eight states of `/`): the panel now
  keeps every date of a server detail whole (`keepDatesWhole` in `lib/format.ts`, no-break spaces inside "3 Dec
  2026"), which also covers the existing kinds' "Was due <date>" and "By <date>" texts. Run `20261212-0834` on a private
  network against temporary images: 1,124 tests at 375, 768, 1024 and 1280 px (16 skipped, as before), 832
  screenshots, 0 findings.

### Round 6 (`case-entry-import`, backlog row 298, migration 0047)

- **The court lookups' hourly caps** (`CASE_IMPORT_LOOKUPS_PER_HOUR_HC` 150, `_DC` 400) are kept by spreading a
  sheet's lookups over the hours when they are queued: the n-th lookup of a family waits `n // cap` hours
  (`not_before`). The queue's lanes, priorities and the family windows of row 224 then apply as to any work
  (`DC_ROW_SQL` treats a District Court row's `entry_lookup` as District Court work). Check the Court Records answers
  `{queued, by_family, unavailable, hours}`.
- **With the court-data switch off,** Check the Court Records queues nothing: the rows are recorded at once as
  `unavailable` (reason `napix_off`), as the form does, so a sheet is never stuck; they are saved as manual entries and
  re-checked by round 4's ladder.
- **The bulk lookups are not a person's searches.** The lookup's audit row says `via: "import"` with the sheet and row,
  and `court_search.user_searches_last_hour` leaves them out, so a sheet never spends the applying officer's own
  hourly search limit.
- **The row's own lookup at Apply.** A form lookup expires after 30 minutes; a sheet's may be days old. Apply saves a
  looked-up row with the row's own lookup (`case_entry.save(lookup_row=…)`: unused required, the asker and age checks
  left out); a row decided from ASLMS's records (not covered, already held) is given a fresh local lookup (no call)
  for the officer applying. Every save is `origin = import` with `import_row_id`, and `case_entry.created` names the row.
- **What Apply does with each row.** Found and ticked: confirmed and claimed with the court's record. Found and not
  ticked, or found with several court records (not an exact match, never tickable in bulk; entered one by one on Enter
  a Case): `skipped`. Not found, unavailable, not covered: saved as manual entries and claimed. Errors, held elsewhere,
  already yours and repeats keep their state and are counted `left_<state>`. A row whose save fails (for example a
  case claimed meanwhile) is `skipped` with the reason, inside its own savepoint, and the rest apply. The counts are
  `claimed_court_record`, `entered_by_hand`, `skipped` and `left_*`.
- **Apply refuses** while a row still waits for its lookup (409 `lookups_pending`), a second time (409
  `already_applied`) and on a closed sheet (409 `abandoned`); a confirmed row that is not an exact match is 400
  `bad_rows`. On 409 `fingerprint_changed` the refreshed row states and fingerprint are committed, so the review shows
  the new plan. The fingerprint is 12 hex characters of SHA-256 over the file's SHA-256 and each row's number, state,
  found case and lookup.
- **Who.** Every route needs `cases.enter_bulk`; Check, Check the Court Records and Apply also need `cases.enter` in
  the same department's membership (each row is a claim made as the form makes it). A sheet is read by its
  department's `cases.enter_bulk` holders and the Super Administrator; anyone else gets 404.
- **Two more audit actions** beside the design's three: `case_import.refused` (a sheet the virus scanner refused; its
  row is committed with the 422) and `case_import.abandoned` (the 7-day close). Portal names: "Case Sheet Refused by
  the Virus Scanner" and "Case Sheet Closed Unapplied".
- **The 7-day close** is a job of its own, `case-imports-abandon` at 03:50 IST (`job_runs`, audited per sheet as the
  system).
- **Two CHECKs beyond the design:** `ck_case_entry_imports_abandoned` (`(status = 'abandoned') = (abandoned_at IS NOT
  NULL)`) and `ck_case_entry_import_rows_applied` (`(state = 'applied') = (entry_id IS NOT NULL)`).
- **No Assign Now in bulk.** The sheet has no Responsible Unit or Dealing Officer columns and Apply takes none; the
  department assigns the claimed cases afterwards as for any claim.
- **The sheet.** Sheet "Cases" (else the first), the header row found by its "Court" and "Case Type" columns within the
  first 10 rows, columns matched by their header text in any order; empty rows skipped. The template
  (`GET /case-entries/imports/template`) has the Cases header, How to Fill and the Courts list (a court is named by its
  establishment code or ASLMS code). More than `CASE_IMPORT_MAX_ROWS` rows is 400 `bad_file` with the reason; over the
  byte limit is 413 `too_large` (also kept by the request body limit).
- **The CLI** `aslms case-entries import FILE --as EMAIL [--office CODE] [--lookups] [--apply --expect FP] [--confirm
  all_exact|none|3,7,12]`: a re-run with the same file for the same department reads the open sheet again instead of
  checking a new one; exit codes 1 refused, 2 bad input, 3 fingerprint changed, 4 not allowed. Runbook section 31.
- **The sheet screens.** Enter From a Sheet (`/case-entries/imports`): Download Template (secondary), Check a Sheet (the
  one primary, a dialog with the file and, for a login of several departments, the department), a notice of the rules,
  and Sheets Checked. The sheet's page (`/case-entries/imports/[id]`): Summary, Court Lookups progress (read again
  every 15 seconds while lookups wait), What the Apply Did, row filter chips with counts (`?state=`), Tick All Exact
  Matches and Clear Ticks, and the review table (Row, What You Typed, Result, Court Record with Differs on a different
  CNR, Confirm). The page's one primary is the next step: Check the Court Records, then Apply Sheet; the Apply dialog
  counts what it will do. The ticks cover every found row of the sheet (the found rows are read in one call of up to
  500), whatever the page or filter. The Case Inbox shows Enter From a Sheet as a secondary beside Enter a Case for a
  holder of both functions. Row states, sheet statuses and the typed fields are labelled through `enumLabels.ts`.
- **Screen check:** six new states (`frontend/e2e/fixtures/imports.ts`: Check a Sheet, a checked sheet with Check the
  Court Records open, looking up, ticked with Apply open, the held rows, applied) and the two new routes; run
  `20261212-1541` on a private network against temporary images, 1,156 tests at 375, 768, 1024 and 1280 px (16
  skipped, as before), 864 screenshots, 0 findings. No new CSS rule: the sheet screens use the kit and
  `entry.module.css`'s existing classes, so the layout signature is unchanged.
- **Review fixes (12 Dec 2026).** A recent identical search of the importer's that found nothing (`plan.reused`) is
  not a row's own lookup: the row stays `ready` until Check the Court Records queues it, and its queued lookup then
  records the reuse (`source: reused`, no call) or, after 30 minutes, makes the search; a row is never `not_found`
  without a lookup. Apply's 409 `lookups_pending` (now `case_import.LookupsPending`) commits the refreshed rows as
  `fingerprint_changed` does, and Check the Court Records may run again on a `ready` sheet while some row waits again
  (409 `not_checked` otherwise; the portal's `canLookUp` follows), so no sheet is stuck until the 7-day close; the
  CLI prints `lookups_pending` with exit 1 and keeps the refreshed rows. When several unclaimed court records in
  ASLMS share the court, type, number and year, `case_entry.plan_lookup` names none of them: the lookup is `found`
  with the records as `candidates` (new helper `case_entry.unclaimed_records`), as after a court search with several
  rows. This applies to Enter a Case's own lookup too (the officer picks one by its CNR) and to a sheet's row, which
  is then `found` with no court record, never an exact match, skipped at Apply and shown with its candidates (read
  from ASLMS's records when the row has no lookup of its own).
- **Second review fix (12 Dec 2026).** Check the Court Records on a `ready` sheet re-queues a waiting row's
  `entry_lookup` with `requeue=True` and `as_new=True`: its earlier queue row is `done`, and without them it stayed
  done while the row and the sheet were marked `looking_up`, so the sheet waited for the 7-day close. A row's own
  court lookup that named one court record (`found` with no candidates, `held_elsewhere` or `already_held`) now
  decides the row at every refresh when ASLMS's records cannot find that record again by the typed number (a row the
  court listed whose dossier answered not found has no case type): the record is read as it stands now
  (`case_entry._strongest`), so it stays `found` and tickable, or becomes held when another department has claimed it
  since; before, the row went back to `ready` and Apply answered `lookups_pending` every time.

### The guides (`manual-case-entry-guides`, backlog row 299, documents only)

- **Where the chapter and the Annexure sit.** The design names "the guides' chapter on entering cases and the Annexure
  on the court list" without placing them. In the Software Documentation (1.16) the chapter is section 4.18,
  "Entering cases for every court", rewritten in place so the section numbers of chapters 5 to 13 stay as cited
  elsewhere, and the court list is a new Annexure F. The Hosting Guide (1.9) gains section 9.10 for the operator
  (runbook sections 30 and 31). The process workflows' section 4.11 is rewritten as the walk-through.
- **Counts in general words.** The number of District Court establishments and case types changes with the court's
  lists, so Annexure F gives their kind ("about two hundred across all the districts") and points to the Courts and
  Forums screen; the dated figures of 9 December 2026 stay only in the status section 13.1.
- **The sheet command in the Hosting Guide** reads the sheet from standard input (`import -` with `docker compose
  exec -T`), which the CLI supports, so the operator never copies a sheet into a container.
