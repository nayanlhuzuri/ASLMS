# ASLMS: how the system works

**Assam State Litigation Management System: process workflows and data handling**

| | |
|---|---|
| Owner | Government of Assam |
| Describes | The system as built on `main`, 21 October 2026; the court-call slots, renewals, State-plus-department remarks and the no-local-model guard of row 137, 24 October 2026; court data freshness (section 2, items 10 to 12 of section 6) as changed on 24 October 2026; the Case Assistant in preview mode (sections 4.9 and 5), 24 October 2026; and, as built on `main` on 28 October 2026 (rows 135 to 190): the single Case inbox, the Administration hub and Title Case labels, the Office Picker and Filter Layout B, the sixth scoring weight for partial counsel codes (4.1), case numbers on the court's code (2.3), the head of a department chosen from existing logins and a login with no office (3.1), "Assign" in place of "Allot" throughout, the Data Collection tabs (2.5), the next hearing badge (4.5), search and sort on lists (4.2, 4.4), the session timeout (3.3, 5, 6) and the Case Assistant answered by a local model (1, 4.9, 5); and, on branch `feature/assistant-ollama-work` (row 189), the case tab about its own case and the Assistant page's My Work, My Cases and All Court Orders tabs (4.9); and, as built on `main` on 1 November 2026 (rows 173, 206 and 174): the Case inbox in four tabs (4.3), the Problems and Fixes tab and Collect Now requests carried out at once (2.5); and, on branch `feature/rolling-case-refresh` (row 238), the nightly 22:00 refresh at least every 7 days with claimed cases first, the follow-ups after a hearing and the second worker slot (2.2, 2.4, 2.6); and, on branch `feature/causelist-day-gap-sweep` (row 200), the nightly check for cause-list days not asked for and the catch-up after an outage (2.2, 2.5); and, on branch `feature/order-sections` (row 250), the reading of every court order into its parts by rules and What the Order Says (4.9); and, on branch `feature/order-sections-review-advisories` (row 264), the daily full check, the version 2 rules and the reasons an order has no reading (4.9); and, on branch `feature/cause-title-signal` (row 260), the seventh scoring weight for a department named in the cause title (4.1); and, on branch `feature/cause-title-signal-review-advisories` (row 273), no double counting of a respondent and the lasting rescore mark (4.1); and, on branch `feature/research-index` (row 251), meaning search over court orders and the sentence checks on Assistant answers (4.9); and, as deployed on 9 December 2026: the meaning search in service with its filters and passage view (rows 251 and 275, 4.9), general requests (rows 287 and 288, 4.10), one hourly allowance per court family (row 224, 2.1) and cases entered by hand for any court, with their screens still to come (rows 293 to 295, 4.11); and, as built on `main` on 13 December 2026 (rows 293 to 298): entering cases for every court with its screens, the re-check, Court Record Found, the case chain and Enter From a Sheet (2.2, 2.3, 4.11, 5, 6 and 7; Enter From a Sheet in service since 15 December 2026); and, as built on `main` on 21 December 2026 (rows 252, 253, 284, 285, 298, 315, 326, 327 and 329): AI summaries, Similar Cases and Find Cases Like This (2.2, 4.9 and 5), precedent notes switched off until the owner's check (4.9 and 5), the Insights refinements (4.9) and a forum with Open entered cases kept active (4.11) |
| Readers | The product owner, department and State officials, auditors and anyone asked how ASLMS handles data |
| Status | Living document: updated when a workflow changes |

This document describes what the software **actually does today**. It was written from the code, not from the
plan. Where the code and the plan differ, the code is described and the difference is marked.

How to read it:

- Sections 1 and 2 explain where the data comes from and how it is kept up to date.
- Section 3 explains users, sign-in and who can see what.
- Section 4 walks through the work of each kind of user, step by step.
- Section 5 is a one-page summary of data handling, for questions from officials and auditors.
- Section 6 lists the behaviours worth a decision now. Change them before the pilot if you want them to work differently.

Two kinds of boxes appear throughout:

> ⚙️ **You can change this:** a setting the super admin can change in the application, or a default that is easy
> to change.

> ⚠️ **Worth a decision:** the system works this way today, and it may not be what you expect. Each one is
> repeated in section 6.

---

## Contents

1. [The big picture](#1-the-big-picture)
2. [Where the data comes from: NAPIX](#2-where-the-data-comes-from-napix)
3. [Users, sign-in and who can see what](#3-users-sign-in-and-who-can-see-what)
4. [Walk-throughs by user type](#4-walk-throughs-by-user-type)
5. [Data handling at a glance](#5-data-handling-at-a-glance)
6. [Points worth a decision](#6-points-worth-a-decision)
7. [Glossary](#7-glossary)

---

## 1. The big picture

ASLMS helps Assam government departments track their cases before the Gauhati High Court. The court's data comes
from the **NAPIX** APIs, the official eCourts / High Court interface. ASLMS stores that data in its own database.
Departments then **claim** the cases that are theirs, move the file between officers, write notes, upload filings,
and get alerts before hearings.

```mermaid
flowchart LR
    subgraph People
        U1[Department officers<br/>and admins]
        U2[Super admin]
        U3[State oversight,<br/>Auditor]
    end

    subgraph ASLMS["ASLMS (own servers)"]
        WEB[Portal<br/>web browser screens]
        API[ASLMS API<br/>rules, visibility, audit]
        DB[(PostgreSQL database<br/>cases, users, audit)]
        STORE[(Document store<br/>order PDFs, uploads)]
        WORKER[Worker<br/>fetches from the court]
        SCHED[Scheduler<br/>daily and weekly jobs]
        AV[Virus scanner<br/>ClamAV]
        BK[Backups<br/>every 6 hours]
    end

    NAPIX[(NAPIX<br/>Gauhati High Court data)]
    MAIL[E-mail service]
    ST[SourceTrace<br/>intended AI, not connected yet]
    OL[Local model, Ollama<br/>on the ASLMS host or a<br/>Government server]

    U1 & U2 & U3 --> WEB --> API
    API --> DB
    API --> STORE
    API --> AV
    SCHED -->|queues work| DB
    WORKER -->|reads the queue| DB
    WORKER -->|every call logged| NAPIX
    API -->|court search, on request| NAPIX
    WORKER --> STORE
    API --> MAIL
    BK --> DB & STORE
    STORE -.->|"orders and court filings only,<br/>when connected"| ST
    API -->|"Case Assistant questions only,<br/>over HTTP, when switched on"| OL
```

### The rules the system never breaks

| Rule | What it means in practice |
|---|---|
| **Recommend and claim** | The system only *recommends* a case to a department. A case belongs to a department only after a person in that department claims it. Once claimed, it never goes back to the unclaimed pool. |
| **NAPIX only through one gateway** | Every call to the court goes through one part of the code. That part handles encryption, the access token, retries and the hourly allowance, and it logs every call. A failed call is recorded, never lost. |
| **A master switch for NAPIX** | `NAPIX_ENABLED` is off by default. Nothing calls the court unless an operator switches it on when the services start. |
| **Every court answer is kept** | Each answer from NAPIX is stored exactly as received, and every field also has a proper place in the database. |
| **No made-up identifiers** | A CNR always comes from the court. A case known only by its number, for example from a cause-list line, is *provisional* until the court confirms its CNR. |
| **Visibility on the server** | The server decides what each person may see, for every request. Hiding something on screen is never the protection. |
| **Notes are append-only** | A note is never edited or deleted. A correction is a new note linked to the old one. |
| **Legal records are never deleted** | Cases, orders, documents and notes are kept. Documents can be archived, not deleted. |
| **Everything significant is audited** | Ownership decisions, file movements, notes, uploads, user and configuration changes all write an audit row. |
| **All AI through the Case Assistant connector** | SourceTrace is the intended AI (plan, row 36) and is not connected yet. Only court orders and uploaded court filings may ever go to SourceTrace, never notes or internal documents. **Difference from the plan (owner's decision, 27 October 2026):** until SourceTrace is available, Case Assistant questions may be answered by **one local model served by Ollama** on the ASLMS host or a server the Government controls, reached over HTTP only through `backend/aslms/integration/ollama/`. It is allowed in production, for Case Assistant questions only. There is **no cloud AI service and no cloud model**, and **no model, model runtime or model library inside ASLMS's own programs**: the system checks this, and if an AI runtime (onnxruntime or a PyMuPDF layout package) ever appears in the installed software it refuses to start, in every environment. What the local model may read is set out in section 4.9. |

---

## 2. Where the data comes from: NAPIX

### 2.1 How ASLMS talks to the court

ASLMS never scrapes the court website. All court data comes from the NAPIX APIs, through one gateway in the code
(`backend/aslms/integration/napix/`).

```mermaid
sequenceDiagram
    autonumber
    participant J as ASLMS job or user action
    participant G as NAPIX gateway (ASLMS code)
    participant N as NAPIX (court)
    participant L as Call log and stored answers

    J->>G: "fetch case X"
    G->>G: switch on? allowance left? token valid?
    G->>N: encrypted request
    N-->>G: encrypted answer
    G->>G: decrypt and check
    G->>L: log the call (who, what, result, time)
    G->>L: keep the answer exactly as received
    G-->>J: data for the database
```

- **Access token.** ASLMS signs in to NAPIX with its own credentials, which are kept only in the server's `.env`
  file. It receives a token that lasts about 55 minutes. One token is shared by every part of ASLMS and renewed
  shortly before it expires. If NAPIX rejects a token, ASLMS renews it once and repeats the call. A renewal is not
  a failure: it is kept in the call counts and the hourly allowance, but it is left out of every failure count (the
  data-health screen, the data-health report and the monitoring alert).
- **Encryption.** Every request and answer is encrypted the way NAPIX requires.
- **Retries.** If the court's server is busy, a call is tried up to three times with short pauses. Work that still
  fails goes back to the queue (section 2.6).
- **The call log.** Every attempt is a row in `napix_call_log`: which API, when, how long, success or failure, the
  error, and **the user whose action caused it**. Background work records no user.
- **Answers kept as received.** Every successful answer is stored exactly as received in `napix_responses`. Order and
  cause-list PDFs go to the document store.

**The hourly allowance.** NAPIX allows ASLMS about 1,000 High Court calls per hour, and separately 1,000 District
Court calls per hour (row 224, owner 5 November 2026); each family has its own window, worked out the same way, and the
reserve below is of the High Court allowance. A person's District Court search is refused while fewer than
`NAPIX_DC_SEARCH_FLOOR` (50) District Court calls are left. The hour does not start on the clock hour,
so ASLMS works out when it resets from its own call log. It keeps a reserve so that people's searches are not
blocked by background work:

| Calls left in the hour | What may run |
|---|---|
| 150 or more | Everything, including the historical load and discovery |
| 100 to 149 | Only people's requests and the daily cycle |
| Fewer than 100 | Nothing from the queue; the worker waits for the reset |
| Fewer than 50 | A person's court search is refused with "try again shortly" |

**Many searches at once.** ASLMS makes at most 6 court calls at a time for people's requests (the slots). When all
slots are busy, a person waits up to 20 seconds, and then sees "the court service is busy, try again shortly". That
refusal writes nothing and is not counted against the person's hourly limit of 30 searches. Waiting holds no
database connection, and the record of each call is written on a small connection pool of its own, so a burst of
searches can no longer lose call rows.

> ⚙️ **You can change this:** the reserves (`NAPIX_RATE_RESERVE`, `NAPIX_LIVE_RESERVE`, `NAPIX_SEARCH_FLOOR`) and
> each person's limit of 30 court searches an hour are settings in `.env`, as are the slots (`NAPIX_REQUEST_SLOTS`)
> and the wait (`NAPIX_REQUEST_WAIT_SECONDS`).

### 2.2 The daily and weekly rhythm

The **scheduler** decides *when* work happens and puts it in a queue. The **worker** does the actual fetching from
NAPIX. All times are Indian Standard Time.

| When | Job | What happens | Calls NAPIX? |
|---|---|---|---|
| 06:00 daily | Court masters | Refreshes the court's reference lists: states, districts, benches, case types, acts | Yes |
| 06:30 and 18:30 daily | Cause lists | Fetches the lists for yesterday, today and tomorrow: benches, list details, the list PDFs. Reads each PDF and records every entry. | Yes |
| 18:30 daily (and 06:30 for today's lists) | Cause list re-check | Asks the court again for each list already held for today and tomorrow (at 06:30, today only). A list whose entries changed is kept as a new version (section 2.3). | Yes |
| 20:00 daily | Status refresh | Asks the court for the current status of every case not yet disposed, 250 cases per call; District Court cases through the District Court APIs | Yes |
| Every 5 minutes | Order text | Reads the text of newly stored order PDFs and uploads | No |
| Every 5 minutes | Next dates | Reads "list on…" directions in order text (section 4.5) | No |
| Every 5 minutes | Alerts | Turns new events (new order, file received…) into alerts | No |
| Continuous (the `ai-writer` service) | AI summaries | Writes one AI summary at a time with the local model, beside the court work and never waiting for it; gives way at once to a person's Case Assistant question or a precedent note (section 4.9) | No |
| 05:40 daily | Re-checks of cases entered by hand | Queues the re-checks due today, oldest first, within a daily number for each court family (section 4.11) | No (the worker makes one court search each) |
| 07:30 daily | Enter What Happened | Alerts the holder of a case entered by hand whose hearing date passed with nothing recorded (section 4.11) | No |
| 03:50 daily | Sheets not applied | Closes a sheet of cases not applied within 7 days (section 4.11) | No |
| Sunday 04:45 | District Court reference lists | The District Court states, districts, court complexes, establishments and their case types, and the case types of the High Court benches at Kohima, Aizawl and Itanagar, each in its own allowance | Yes |
| Every hour at :10 | Date alerts | Hearing reminders, due and overdue actions; closes alerts whose date has passed | No |
| Every 2 minutes | E-mail | Sends alert e-mails | No |
| 08:00 daily | Digest | Builds and sends each person's daily summary e-mail | No |
| Every 15 minutes | Rescore | Recalculates recommendations, but only if mapping rules or scoring settings changed | No |
| 03:00 daily | Duplicates | Finds and merges duplicate case records | No |
| 02:30 daily | Disposed cases | Queues a full record for each disposed case within a year of its disposal whose last refresh is more than 28 days old, at most 1,000 a night (section 2.4) | Yes |
| 03:45 daily | Call log purge | Removes call-log rows older than 2 years (section 2.7) | No |
| 04:15 daily | Days not asked for | Queues every past day of the collection period whose cause list no collection has asked for yet: the last 7 days with the daily cause lists, older days with the historical load (section 2.5) | No (the worker fetches them later) |
| Saturday 02:00 | Discovery | Searches the court by each department's "search the court" keywords (section 2.5) | Yes |
| 22:00 daily | Case refresh | Queues a full record for each case heard recently whose order has not arrived (3, 7, 14 and 30 days after the hearing), then for every case not disposed whose last full record is 7 days old, claimed cases first, oldest first (section 2.4) | Yes (the worker fetches overnight) |
| Sunday 02:00 | First fetches and missing orders | Fetches the full record of every case never fully fetched, and tries again the order documents the court had not published | Yes |
| 00:30, 06:30, 12:30, 18:30 | Backups | Database dump and a copy of the document store | No |
| Sunday 04:30 | Restore check | Restores the latest backup into a scratch database and compares it | No |

### 2.3 How a case enters the database

A case can arrive in six ways. Every path ends at the same step, "find or create the case", which never creates a
second copy of a case already held.

```mermaid
flowchart TD
    A1["Cause list<br/>(daily, 06:30 and 18:30)"] --> F
    A2["A person's court search<br/>(Search page)"] --> F
    A3["Department discovery<br/>(Saturday keyword search)"] --> F
    A4["Watchlist<br/>(a CNR a department adds)"] --> F
    A5["Historical load<br/>(super admin, from a start date)"] --> F
    A6["An officer enters it by hand<br/>(Enter a Case or a sheet; section 4.11)"] --> F

    F{"Is the case<br/>already held?"}
    F -->|"yes, by CNR"| U[Update the held case]
    F -->|"yes, provisional<br/>with the same number"| ADOPT[Give the provisional<br/>case its CNR]
    F -->|no| NEW{"Do we have<br/>a CNR from the court?"}
    NEW -->|yes| C1[Create the case]
    NEW -->|"no, only a number<br/>from a cause list"| C2["Create a PROVISIONAL case<br/>and queue a court lookup"]

    U & ADOPT & C1 & C2 --> D["Fetch the full court record ('dossier')<br/>when it is not held yet"]
    D --> S["Store: parties, advocates, acts, hearings,<br/>orders, applications, objections, links..."]
    S --> O[Queue the order PDFs]
    S --> M["Score the case for every department<br/>(recommendations)"]
    S --> DUP[Check for duplicates]
```

What the **full court record** (the "dossier", from NAPIX *Search by CNR*) fills in:

| Database table | Contents |
|---|---|
| `cases` | Case type, number, year, CNR, filing number, status, court and bench, dates (filing, registration, last and next hearing, disposal), petitioner and respondent summaries, plus the whole answer as received |
| `case_parties`, `case_advocates` | Every party and advocate. Those who leave the court record are marked "not current", never deleted. |
| `case_acts` | Acts and sections |
| `case_hearings` | The court's hearing history |
| `orders` | Every interim and final order and judgment, linked to its PDF once downloaded |
| `case_applications`, `case_objections`, `case_transfers`, `case_writ_info`, `case_links`, `case_lower_courts` | Interlocutory applications, registry objections, transfers, writ details, connected cases, lower-court details |
| `case_snapshots` | Every distinct version of the court record, so changes can be traced |
| `causelist_entries` | Every cause-list line exactly as printed (kept forever, never changed). A list the court re-issues with different entries is kept as a new version of the list with its own entries; the earlier version is marked replaced, never edited or deleted, and every screen shows the current version. |
| `documents` + document store | Order PDFs, cause-list PDFs and uploads |

Search results are stored only when they carry a valid CNR. A search row without a CNR is shown to the user but
never stored, so no identifier is ever made up.

A case an officer enters by hand that the court does not confirm is created as a **Manual Entry**, claimed by the
officer's department, with the typed number and details and no CNR. Unlike a provisional case it is never adopted or
merged automatically: when a court record with the same number turns up, the holder decides (section 4.11).

**ASLMS case numbers.** Every stored case also gets an ASLMS reference made by the system, on the court's code, for
example `ASLMS/GHC/CASE/2026/054584` (court code `GHC` for the Gauhati High Court, then the year and a running
number). Earlier numbers began `ASLMS/GOA/CASE/`; on 28 October 2026 the existing cases were renumbered once, keeping
the year and the number, and an old `GOA` number still finds the case in searches, filters and addresses. Cases found by
department discovery are numbered the same way. The reference is a convenience of ASLMS: the court's CNR remains the
case's identity. (Plan difference: the plan names no reference format; this follows the database standard, version 1.3.)

### 2.4 How a held case stays up to date

```mermaid
sequenceDiagram
    autonumber
    participant S as Scheduler
    participant W as Worker
    participant N as NAPIX
    participant D as Database
    participant A as Alerts

    Note over S,A: Every day at 20:00
    S->>W: status refresh for all cases not disposed
    W->>N: current status, 250 cases per call
    N-->>W: next date, status, bench, purpose...
    W->>D: store the status
    alt something changed (next date, status, bench, disposal)
        W->>D: record the change, mark the record out of date
        W->>W: queue a fresh full record
        D->>A: event, so owners get an alert
    end

    Note over S,A: Every night at 22:00
    S->>W: full records: cases heard recently, then every case not refreshed in 7 days (claimed first)
    W->>N: Search by CNR, one call per case
    W->>D: refresh parties, hearings, orders...
    W->>N: download new order PDFs
```

In short:

- **Cases not disposed:** current status **every day**, and a full record **whenever the status changes** and **at
  least once every 7 days**. Each night at 22:00 the system queues the cases whose last full record is 7 days old,
  oldest first, **claimed cases before unclaimed ones**. A case fully refreshed for any reason (a status change, "Fetch
  from court", a claim or transfer) waits a fresh 7 days. If many cases would fall due on one night, a few are
  refreshed a day or two early to level the load; none waits longer than 7 days.
- **A case just heard:** the court's own record of the last hearing date is followed up 3, 7, 14 and 30 days after
  the hearing, with a fresh full record each time, until the order for that hearing is stored; then no more.
- **New orders:** found in the full record. Each new PDF is downloaded in the background, its text is read, and the
  owners get an alert. Case details come first and order documents after them (section 2.6), so an order found
  during the night is downloaded once the night's refreshes are done, before the working day.
- **The next hearing date** comes from the court's own field (`date_next_list`) in the status and the full record.
  Dates read from order text are only suggestions until a person confirms them (section 4.5).
- **Disposed cases:** a case within a year of its disposal is refreshed **monthly**: every day at 02:30 the system
  queues a full record for those last refreshed more than 28 days ago (at most 1,000 a night, after all live work).
  A case the court restores to pending rejoins the daily status refresh and the 7-day refresh, and its owners get a
  "status changed" alert. After a year, a disposed case is no longer refreshed.
- **Corrected cause lists:** at 18:30 the system asks the court again for each list already held for today and
  tomorrow, and at 06:30 for today's lists. A list whose entries changed is kept as a new version; a file that differs
  only in its heading is not. A download that cannot be read never replaces a good list. A case whose listing moved or
  was removed gets a "Cause list corrected" entry on its timeline, and its hearing and "listed for tomorrow" alerts
  follow the current list.
- **Sunday 02:00** is now only for cases never fully fetched and for order documents the court had not yet
  published.
- **What happened at each new hearing:** when the court's own record shows a hearing has taken place (never from
  a cause list alone), the system asks the court for that hearing's business text at 21:30 on the 1st, 3rd, 7th and
  14th day after it, at most 3,000 asks a night, High Court and District Court cases alike (District Court asks use
  that court's separate allowance). The text appears in the Business column of the case's Hearings tab and on its
  timeline, and the Case Assistant can read it. If the court gives nothing by the last ask the hearing shows "Not
  Recorded by the Court"; a hearing still waiting 14 days after it is marked so even when it can no longer be
  asked about (for example the case was merged with a duplicate). Only a refusal of the request itself stops the
  asking early; any other answer from the court counts as nothing recorded yet. The Case Assistant and the meaning
  search read a hearing's text only from the court's records, never from what an officer typed with Update After
  Hearing. Older hearings are not filled in. It starts only when the deploy date is set.
- **A person can ask for a fresh fetch at any time:** "Fetch from court" on a case page, for a case not yet fully
  fetched. Re-fetching a case already fetched is an operator function.

> Claiming a case queues a fresh full record at once (unless one is under a day old), and claimed cases come first
> in each night's refresh. (Section 6, item 1.)

### 2.5 The historical load and department discovery

**The historical load** (Data collection screen, super admin) fills the database with past cause lists, from a start
date the operator chooses (2025-01-01 in development):

- One day at a time, it fetches the cause lists for that day, creates or updates every case listed, then fetches
  each case's full record and its order PDFs.
- It runs only when there is plenty of hourly allowance (150 or more calls left), so it never slows people down.
- The operator can **start**, **pause**, **resume** and choose the **order**: cases first, lists first, or cases
  with their orders. Whatever the order, **case details come first and order PDFs later** (owner, 24 Oct 2026):
  the remaining cause lists and every case's full record are fetched before the order PDFs. "Cases with their
  orders" now behaves as "cases first".
- Before re-fetching days already held, it asks whether to skip them or fetch them again.

**The Data Collection screen** (super admin, with the `admin.data_load` function) has the tabs **Overview**,
**Collect Now**, **Automatic Collection** and **Problems and Fixes**. The older Health, Queue and Calls and
Duplicates tabs are retired; their old addresses lead to Overview or Problems and Fixes.

- **Overview** counts honestly across every queue lane (people's requests, the daily cycle and the historical load):
  cause-list days, cases and order PDFs held, what is left in each lane, problems, and an estimate in **two dates**
  (when every case's details will be held, and when every order PDF will be as well; calls that only re-check cause lists for corrections are not counted in the cost of a cause-list day, so they do not push the dates later). **Month by Month** shows how far
  the past-months collection has reached. It refreshes itself while the tab is visible; that refreshing does not count
  as the person's activity for the session timeout (section 3.3).
- **Automatic Collection** holds Load Control (Start, Pause, Resume; its Status reads the same Running, Paused, Finished or Not Started as the Overview), What Goes First, the Court Allowance, the daily
  schedule in plain words with the last run of each job, the daily updates of the last 7 days, and **Search by
  Department Names** (department discovery).
- **Collect Now** carries requests out **at once**, ahead of all other work, and they keep going if the person leaves
  the page (row 174):
  - **One Case**: tick up to 20 cases and press Collect Everything; each case's details and every missing order PDF
    are fetched before the result is shown, with live progress.
  - **Several Cases**: up to 200 lines of ASLMS numbers, CNRs or case numbers such as WP(C) 123/2025, checked line by
    line (Will Fetch, Already Has Details, Not Held and so on) before anything is fetched.
  - **All Cases Listed on a Day**: only the cases never fetched, or every case listed; cases refreshed in the last
    6 hours are left out, so a second click soon after spends nothing (at most 2,000 cases).
  - One day's cause lists again, and the court's reference lists (case types, benches, acts, states, districts).
  - Several Cases and All Cases Listed on a Day **use the whole allowance**: the confirmation says how many court
    calls, when it should finish, and that other people's court searches wait or are refused once few calls are left
    in the hour, while daily updates and the past-months collection catch up afterwards. Only one such request runs at a time;
    **Stop Using Everything** returns the rest to the normal turn.
  - The **Requests** list shows every request of the last 7 days with who asked, its progress (done, fetching,
    waiting, failed) and its items. Each request and each stop is written to the audit log.
- **Problems and Fixes** gathers what needs a person: the court connection line with its check, **Failed Fetches**
  (the failed work by kind and the failed items, with Retry and Retry All), **Possible Duplicates** (cases to confirm as
  the same) and **Data Gaps** (cases held without details with Collect These, orders not available from the court with
  Try Again, and documents without searchable text). The court's call log, recent quota resets and e-mail figures are
  in the Court Calls section of System Health.
- **Days not asked for** (row 200): the Cause Lists tile names, with their dates, the days of the collection period
  that no collection has asked the court for yet ("Days Not Asked For: 4 · 2 Oct to 5 Oct 2026"). The nightly check
  at 04:15 queues them: a day within the last 7 days with the daily cause lists, an older one with the historical load
  (so it waits while the load is paused). Days held, days with no list and failed days are never touched; failed days
  keep their own retries. **After an outage** the daily cycle catches up by itself: when the scheduler starts again it
  queues the missed recent days and today's and tomorrow's lists at once, and the 06:30 and 18:30 runs fill any recent
  day still missing. An operator can see the same days with `aslms data-load gaps` and queue them with `--apply`.
- None of these reads calls NAPIX.

*Status on 9 December 2026.* Automatic collection has finished: all 708 cause-list days of the collection period are
fetched; 86,626 cases are held, 86,593 with full details and 33 without; 346,392 of 407,346 order PDFs are stored,
60,943 wait, 11 are not available at the court and none has failed. The worker makes about 280 High Court calls an
hour for the remaining PDFs beside the daily cycle and the nightly refresh, so every order PDF should be stored around
18 December 2026.

*Status on 2 November 2026, 00:00 IST.* All 671 cause-list days of the collection period are fetched; 83,203 cases are
held, 83,135 with full details; 200,734 of 389,663 order PDFs are stored and none has failed. The worker makes about
900 court calls an hour of the 1,000 allowed, so every order PDF should be stored around 12 November 2026.

*Status on 28 October 2026, 14:15 IST.* All 666 cause-list days of the collection period are fetched. (The four days
2 to 5 October 2026 had not been queued, because the historical load ended on 1 October and the daily cycle began on 6
October; they were queued and fetched on 28 October; the nightly check for such gaps and the catch-up after an outage were
added by backlog row 200.) The database held 83,205 cases, 83,135 of them with full details. The 70 without are 68 whose CNR the court's
lookup answers with no case record (all filed 2007 to 2019) and 2 interlocutory applications with no CNR; the owner
decided on 28 October to leave them as they are. Order PDFs stored: 142,634 of 389,623. The worker was using about 863
court calls an hour of the 1,000 allowed.

**Department discovery** finds a department's older cases that will not appear in upcoming cause lists:

- A department's keyword or name pattern can be ticked **"Search the court"**.
- Each Saturday the system searches the court by party name for that term, for every year from 2025 to now. A new
  term is searched at once when it is saved.
- Cases found are stored and scored, which may create recommendations. **Nothing is assigned automatically.**
- Discovery uses at most 100 calls per hour, and only when the allowance is high.

### 2.6 The queue: fair order, retries, nothing lost

All court work waits in one queue (`fetch_queue`). Each item has a **priority**, lower numbers first:

| Priority | Work |
|---|---|
| 10 | Court masters |
| 20 | Cause lists for yesterday, today and tomorrow |
| 21 | Cause list re-checks |
| 22 | Cause lists of missed recent days (older than yesterday, within the last 7 days), queued after an outage |
| 30 | The daily status refresh, and **requests made by people** |
| 40 | Full records of live cases, and the **order PDFs of a case a person asked for** (a search, a fetch from the court or a claim refresh) |
| 41–46 | The historical load: cause lists and full records (discovery's records and searches at 41–43) |
| 50 | A full record after a status change, a follow-up after a hearing, and the Sunday first fetches |
| 55 | The monthly refresh of disposed cases |
| 56 / 57 | The nightly 7-day refresh: claimed cases / unclaimed cases |
| 58 / 59 | The same, refreshed a day or two early to level a busy night: claimed / unclaimed |
| 60 | Order PDFs of live cases (daily cycle, historical load and discovery) and the Sunday retry of missing orders |
| 80 | Order PDFs of disposed cases |

**Case details first, order PDFs later** (owner, 24 Oct 2026): order PDFs wait behind every cause list and full
record, so the remaining cause lists and every case's details are completed first. A person's own case still gets
its orders at once (40). Order PDFs queued before the change are moved once by the operator with
`aslms data-load pdfs-after-details` (a dry run) and then `--apply`.

**Two worker slots.** Two workers take items from the queue. The second never takes the daily status check, so while
the first waits on a slow Current Status answer (25 to 42 seconds from the court), order documents, cause lists and
full records keep moving. Both stay within the hourly allowance. A nightly refresh item whose case was refreshed
after it was queued is ended without a court call.

**When an item fails**, it is tried again after 10 minutes, then 1 hour, 6 hours, 24 hours and 72 hours. After six
failures it is marked failed and listed under data health. An operator can put it back in the queue. "Not found" and
input errors are not retried.

If the court's server keeps failing, five items in a row, the worker pauses for 5 minutes. An empty answer from the
court is treated as a temporary fault and retried on the same ladder.

### 2.7 What is not fetched, and how long data is kept

- **Not used:** *Act Details*, *Neutral Citation* and *Advocate Bar Registration*. The court's *Show Business* API
  (the business text of a hearing) is used for what happened at each new hearing (section 2.4) and by the System
  health test.
- **Not stored:** search rows without a valid CNR. Error answers are kept only as short text in the call log.
- **Retention:** nothing is deleted except the call log. Cases, orders, documents, notes, the audit log and every
  answer as received are all kept forever. The **call log is kept for 2 years**: a nightly job at 03:45 removes older
  rows and records what it removed in the job record and the audit log. The setting is in `.env`.
- **Dates:** job dates and "today" in the scheduled jobs are Indian Standard Time dates.

---

## 3. Users, sign-in and who can see what

### 3.1 Offices, logins and memberships

```mermaid
flowchart TD
    GOA["Government of Assam (root)"] --> EDU["Education Department"]
    GOA --> FIN["Finance Department"]
    GOA --> AG["Advocate General (central)"]
    EDU --> DSE["Directorate of Secondary Education"]
    EDU --> DEE["Directorate of Elementary Education"]
    DSE --> U1["Unit / section"]
```

- **Offices** form a tree: the State, then departments, then directorates and units. Offices are never deleted, only
  deactivated.
- **A login** belongs to one person, identified by e-mail. Only the Super Administrator can create a login **with no
  office yet**. It is shown with a **No Office Yet** badge (and has its own filter in the Users list), can sign in,
  change its password and confirm its profile, but holds no function and sees nothing until it is named the head of a
  department or added to an office.
- **A membership** places that login in one office, with a **designation** (from a State-wide list of 18, from Chief
  Secretary to Government Advocate) and a **user type**. One person can hold several memberships, for example in two
  departments, each with its own type.
- Each department has **at most one department head** and **at most one department admin**. There is **one super
  admin** in the whole system.
- **The head of a new or reactivated department is chosen from existing logins** (the User Picker) with a designation
  from the State-wide list. No login is created from the office forms, so create the person first; one person may head
  several departments. Head of the Department is required.
- A **head of department** is changed through an **admin ticket**: the department admin proposes (choosing the new head
  with the same picker), the super admin approves.
- **When a person leaves an office** (the exit step), every case assigned to them and every file they hold must be
  handed to a named officer first, in one recorded step.

### 3.2 User types and what each can do by default

There are ten user types and 51 active functions. The super admin can grant or withdraw single functions for a
person, and can change the defaults for a whole type. The portal shows the types by their full names, which the
Super Administrator can change with **Edit Name** (audited); the table gives the names as the portal shows them. In
the running text of this document the short forms (super admin, department head and so on) are used.

| User type | What they do by default |
|---|---|
| **Super Administrator** | Everything: offices, designations, scoring settings, configuration, the type matrix, the historical load, System health, approving tickets, the audit log |
| **Head of Department** | Sees the whole department. Claims, dismisses, suggests elsewhere, assigns, transfers. Searches the court. Moves the file, writes notes, uploads, sets stages. Department reports. |
| **Department Administrator** | The same as the head, plus: manages the department's users (officers, directorate users, counsel), the department mapping (counsel codes, keywords, watchlist), proposes head changes, **recalls files** |
| **Department Officer** | Works on cases assigned to them or files they hold: moves the file, notes, uploads, stages, searches the court, takes over a colleague's case |
| **Directorate Officer** | Like an officer, within the directorate |
| **Standing Counsel** | Sees cases carrying the department's counsel codes. Writes notes and uploads. |
| **Referral Reviewer** | Reviews files sent to them, adds notes |
| **State Oversight Officer** | Reads every case in the State. State reports and the State dashboard. |
| **Central Operator** | Reads every case. Searches the court, suggests a department, keeps the watchlist, operates court data (masters, re-fetch). |
| **Auditor** | Reads every case and the **audit log** |

**Delegation:** a department admin can create users and grant functions only inside their own department, only for
officer, directorate, counsel and reviewer types, and only functions they hold themselves. Every grant is audited.

> ⚙️ **You can change this:** the type matrix (Settings → Administration → Access) and per-person grants. Only the
> super admin changes the matrix. The user-type pages show plain-language switches grouped by area and save all
> changes together in one batch (one audit row for each changed function; a batch with a retired or reserved function
> is refused whole).

> ✅ **Changed on 23 Oct 2026 (row 121):** department heads can now recall a case by default, like the department
> admin, and the Auditor no longer has the Case Assistant. (Section 6, items 13 and 15.)

### 3.3 Signing in

```mermaid
sequenceDiagram
    autonumber
    actor P as Person
    participant W as Portal
    participant A as ASLMS API
    participant M as E-mail

    P->>W: e-mail and password
    W->>A: check
    A->>M: 6-digit code (valid 10 minutes)
    M-->>P: code by e-mail
    P->>W: enters the code
    W->>A: verify
    A-->>W: signed in (tokens kept in secure cookies)
    alt new device
        A->>M: "new sign-in" notice to the person
    end
    alt first sign-in
        W->>P: must change password, then confirm profile and mobile number
    end
```

- **Every sign-in needs the e-mailed code**, on every device. No device skips the second step.
- Ten wrong passwords or codes lock the login for 15 minutes.
- Passwords need at least 10 characters with a letter and a digit, and are stored as a one-way hash (argon2id).
- The portal keeps the sign-in tokens in secure cookies that page scripts cannot read.
- **Session timeout.** A person is signed out after **30 minutes without their own activity** and in any case **12
  hours after the code sign-in**. Two minutes before the idle limit the portal shows an "Are You Still There?"
  warning with **Stay Signed In**. Clicks, typing, scrolling and moving between pages count as activity; the screens
  that refresh themselves in the background (alerts, Data Collection and the like) do not.
  - The **server** is the only authority. Each code sign-in starts one row in `user_sessions`, which is checked on
    **every request and every token renewal**; a lapsed session is answered "session_idle" or "session_limit" and
    cannot be revived by a request or by an activity ping. The token is renewed only while the session is alive and
    never beyond its end, so the earlier 14-day sliding session no longer exists.
  - A sweep every 5 minutes (`aslms sessions sweep` on demand) ends sessions that lapsed, at their true deadline.
    **Every session end writes an audit row** (idle, 12-hour limit, sign-out, replaced by a new sign-in).
  - The limits are settings in `.env` (`SESSION_IDLE_MINUTES`, `SESSION_WARNING_SECONDS`, `SESSION_MAX_HOURS`).
  - The portal's own countdown is shared across browser tabs. When it runs out the browser only clears its cookies;
    the server records the true end.
- Forgotten password: a code by e-mail. The answer is the same whether or not the e-mail is registered.
- The super admin can sign a person out everywhere from the command line, and disabling a login ends its sessions.

### 3.4 Who can see which case

The server works out, for every request, why this person may see this case (their **basis**). If they have none,
the case does not exist for them: the answer is "not found", not "forbidden".

```mermaid
flowchart TD
    Q{"Can this person<br/>see this case?"}
    Q -->|"super admin, State oversight,<br/>central operator, Auditor"| ALL["Yes: every case in the State"]
    Q -->|"department head or admin"| DEPT{"Is the case..."}
    DEPT -->|"owned or watched by<br/>my department"| Y1[Yes, and may work on it]
    DEPT -->|"recommended to<br/>my department"| Y2[Yes, to read and decide]
    DEPT -->|"in the unclaimed pool"| Y3[Yes, to read and claim]
    DEPT -->|"being transferred<br/>to my department"| Y4[Yes, to read and accept]
    Q -->|"officer, directorate user"| OFF{"Is the case..."}
    OFF -->|"assigned to me<br/>or my unit"| Y5[Yes, and may work on it]
    OFF -->|"is the file with me<br/>or my office?"| Y6[Yes, and may work on it]
    Q -->|"standing counsel"| SC{"Does the case carry my<br/>department's counsel code?"}
    SC -->|yes| Y7[Yes]
    DEPT & OFF & SC -->|otherwise| NO["No: 'not found'"]
```

**Documents and notes** each carry their own visibility, chosen by the person who adds them:

| Setting | Who sees it |
|---|---|
| Everyone on the case | Everyone who can see the case, except standing counsel, who see only their own |
| Shared with counsel | Everyone on the case, including standing counsel |
| Private to my office | The office, the author, and the department's head and admin |

Court records (orders, cause lists) are open to everyone who can see the case.

> ⚠️ **Worth a decision:** State-wide readers (State oversight, central operator, Auditor) can read **private-to-office
> notes and file remarks** of every department. (Section 6, item 9.)

A login that holds both a State-wide membership and a department membership sees the file remarks of the cases it
works on through the department membership, as a department-only login does; its calendar and working alerts
include those cases too. Without a working membership, the State-wide rule above applies.

**General requests** (built in the backend, 1 Dec 2026; the screens come with the portal round). Any signed-in officer can
raise a request to the administrators: a new user, a change to access, a case data correction, a problem with the portal
or anything else, with up to five attachments. It goes first to the Department Administrator of the requester's
department, who resolves it or forwards it to the Super Administrator with a remark. A request from a Department
Administrator, a State-level officer, a login with no office yet, or a department with no administrator goes straight to
the Super Administrator, who resolves it or sends it back to the Department Administrator with a required remark. The
requester sees every step (who, when, the remark) and can add a remark, withdraw, close a resolved request or reopen it
within 14 days; a resolved request nobody closes closes itself after 14 days. A request still open after 30 days sends
one alert to the department's Head of Department, who may read it but not act; the request does not move. Handlers do the
work on the existing screens, then mark the request resolved.

---

## 4. Walk-throughs by user type

### 4.1 A departmental user is recommended a case and claims it

*The departmental user here is any member of a department who holds the "Claim cases" function: by default
the department head and the department admin, or anyone the administrator grants it to. The Education Department
is used as the example department.*

**Step 1: the system recommends the case.** No person takes part in this step.

When a cause list or a court record arrives, the **matching engine** scores the case for every department. It
looks for these signals:

| Signal | Example | Default weight |
|---|---|---|
| Counsel code on the cause list or in the advocates | "SC, EDU" | 0.95 |
| Name pattern in a party name | "Director of Secondary Education" | 0.80 |
| The department's watchlist | a CNR the department added | 0.75 |
| A linked case the department owns | connected matter | 0.70 |
| Keyword in a party name | "school" | 0.40 |
| **Partial counsel code** (the sixth weight) | A printed code that no mapping names exactly but that contains, is contained in, or has the same parts as a department's code, for example "SC, SEBA, Secondary Education and Madrassa Board, Assam" against "SC, SEBA" | 0.600 |
| **Named in the cause title** (the seventh weight) | The department named in the cause title of the case's latest order or among the respondents, for example "The Commissioner and Secretary to the Govt. of Assam, Finance Department" | 0.600 |

The signals combine, so several weak signals together make a stronger match. For example, a name pattern plus a
keyword gives 0.88.

**Partial counsel codes** (row 154, owner's decision of 25 October 2026). The code is compared part by part (the
comma-separated pieces, ignoring the respondent markers). The shorter set must hold at least one part that is not a
generic one, so "SC" or "AG" alone never matches "SC, AG". An exact match always wins, and a department with an exact
signal loses its partial ones. The partial weight is kept by the system inside the possible-match band and below the
counsel-code weight, so no change of settings can push an exact match out of its band. A partial match is therefore
only ever a **possible match**: it raises no alert, nothing is assigned, and the department decides by claiming. Case
Claim's "Why this is suggested" box shows the reason; the unmapped-codes panel of Department Mapping lists a code that
**Partly matches** an existing mapping.

**Named in the cause title** (row 260, owner's decision 8 of State Insights). The engine does not read order text
itself: it uses the departments that the Insights readings (by rules, no AI) found in the cause title of the case's
latest order or in the respondent names, each matched on the department's own name or on a printed name mapped in
Department Mapping → Names in Cause Titles. Each named department gets one signal, with a reason such as "Department
named in the cause title of the order of 12 Oct 2026: FINANCE" or "Department named among the respondents: REVENUE
AND DISASTER MANAGEMENT". The weight is kept inside the possible-match band, so a naming alone is a **possible
match**; with a keyword it gives 0.76, with a partial code 0.84 (still possible), and with a name pattern or an exact
code it reaches the strong band, because two independent signals agree. A cause title often names several
departments, so the department still decides by claiming; nothing is assigned. The same respondent is never counted
twice (row 273): when a keyword or name pattern of a department has already matched a respondent's name, that name
adds no cause-title signal for the same department, so "Commissioner and Secretary, Finance Department" matched by a
Finance name pattern stays at 0.80, a possible match; a name printed only in the cause title adds the signal only when
nothing among the respondents already points to that department. Another department's match never holds a signal
back. When a reading changes (a new order, a new mapping of a printed name, a different name shown), the Insights row
carries a lasting mark until the engine has scored the case again, so a failed job or a restarted worker loses no
rescore; a removed name leaves Case Claim within about 10 minutes.

| Score | Result |
|---|---|
| 0.85 or more | **Strong recommendation.** An alert goes to the department's claimers. |
| 0.50 to 0.85 | **Possible match.** It appears in the list, with no alert. |
| below 0.50 | No recommendation |

> ⚙️ **You can change this:** the seven weights and the two thresholds (Settings → Department mapping → Scoring, super
> admin, with a reason and full history). The department's counsel codes, keywords, name patterns and watchlist
> (Department mapping, department admin).

**Step 2: you open Case claim → Recommended.** You see the department's recommendations, strongest first, with the
next hearing date.

**Step 3: you open the case to look at it before claiming.** A large window opens with the case's details, parties,
hearings, orders (each one opens inline, with Print and Download), linked cases, and a box "Why this is suggested"
showing the signals and the score.

**Everything in this window comes from the ASLMS database. Opening it makes no call to NAPIX.** The orders are the
PDFs already downloaded in the background. An order not downloaded yet shows "Fetch pending" or "Not yet published".

**Step 4: you claim.** You may add a note and, under **Assign Now (Optional)**, name a **Responsible Unit** (left empty
it means the whole department) and a **Dealing Officer** (left empty, none yet) in the same step.

```mermaid
sequenceDiagram
    autonumber
    actor O as Departmental user
    participant W as Portal
    participant A as ASLMS API
    participant D as Database

    O->>W: Case claim → Recommended
    W->>A: list recommendations
    A->>D: read (visibility applied)
    A-->>W: list
    O->>W: opens a case
    W->>A: case details, orders, hearings
    A->>D: read only, no NAPIX call
    A-->>W: details, order PDFs from the store
    O->>W: Claim (optional note, responsible unit, dealing officer)
    W->>A: claim
    A->>D: ownership row: Education is primary owner
    A->>D: recommendation → claimed
    A->>D: audit row "ownership.claim", event "claimed"
    A->>D: the file (custody) moves to Education or the assigned officer
    A-->>W: done
```

**After the claim:**

- The case is Education's. It appears in **Case inbox → Department**, and in **With Me** and **My Cases** for the officer it
  is assigned to.
- It can **never return to the unclaimed pool**.
- If another department claims it later through its own recommendation, that department becomes a **watcher**, not
  the owner.
- The case keeps being refreshed by the daily status check and the 7-day refresh (section 2.4).

**Instead of claiming, you can:**

- **Dismiss** it. The engine never recommends it to your department again.
- **Suggest another department**, with a reason. It appears in that department's Recommended list.

**The Unclaimed pool** lists cases no department has claimed. Any department head or admin can open them and claim.

> ⚠️ **Worth a decision:**
> - Claiming queues a fresh full record at once (unless one is under a day old). A case known only from a
>   cause-list line is fetched in full by the first-fetch cycle or when someone presses "Fetch from court".
> - The **pool is State-wide**: every department's head and admin can open every unclaimed case.
> - When one department claims, other departments' open recommendations **stay open**.
> - Possible matches, and suggestions from another department, **raise no alert**.
>
> (Section 6, items 1, 5, 6 and 7.)

### 4.2 The department admin organises the work

- **Assign:** give a claimed case to a unit or an officer (**Assign This Case**, with a Responsible Unit and a Dealing
  Officer). That officer gets an alert, and the case appears in their **With Me** tab. To pass a case on for an
  action, use **Send Case** instead (section 4.3). *(Wording only: the code, API and audit names still say "allot";
  rows written before the change keep their old text.)*
- **Take over:** an officer of the owning department can take a colleague's case, with no approval. The previous
  officer gets an alert.
- **Transfer to another department:** the owner requests it. The receiving department can see the case while the
  request is open and accepts or declines. On acceptance, ownership moves, and the sender may stay as a watcher.
  Both sides get alerts.
- **Department mapping:** the admin keeps the department's counsel codes (with a panel listing codes seen on cause
  lists that no department has mapped yet), keywords, name patterns and watchlist. Every change is audited and the
  scores are recalculated within 15 minutes.
  - Every mapping save commits at once and starts one rescore (one at a time; a change made during a run gets one
    follow-up run). The screen says "Recommendations will update in a few minutes."
  - **Recommended From Cause Lists** lists every code seen on cause lists that no department has mapped, read in pages
    of 100 inside its own scrolling box, with a search box, sorting (entries, code, last seen) and a count such as
    "1,066 codes not mapped".
  - Counsel Codes, Keywords, Watchlist and Rules With Their Own Weight have a search box and sortable columns, and
    Search by Department Names (discovery) searches and sorts on the server. The forms no longer carry notes or
    per-rule weights; scoring is edited by sliders on the Scoring tab.
- **Users:** the admin creates officers, directorate users, counsel and reviewers in the department, and grants them
  functions. The Users list has a toolbar with filters (office with or without its sub-offices, status, type), the
  **Office Picker** (a search box over the office tree showing each office's path) and a **User Details** page with
  Overview, Offices, Functions and Activity.

### 4.3 An officer works on a case

```mermaid
stateDiagram-v2
    [*] --> WithOwner: claimed
    WithOwner --> WithOfficer: Send Case (remark, action, due date)
    WithOfficer --> WithOtherOfficer: Send Case
    WithOtherOfficer --> WithOfficer: Send Case
    WithOfficer --> WithAdmin: Recall (department admin)
    WithOtherOfficer --> WithAdmin: Recall
    WithAdmin --> WithOfficer: Send Case
```

**The Case inbox** (one menu entry) has four tabs, each answering one question. **With Me** is every case whose file is
with me now, whatever the court's status (a disposed case stays until it is closed), the most urgent due date first,
with the action asked and who sent it; a Show control gives With Me or With My Offices, and the count is on the tab and
the side-menu pill. **My Cases** is every case I am connected to (assigned to me or my unit, claimed by me or through an
accepted transfer, or with me), active and disposed together with disposed after, with the badges Assigned to Me,
Claimed by Me and With Me. **Sent By Me** is the files I sent that are still out, overdue first, with Show Earlier for
the history. **Department** (heads, admins, trackers and State-wide readers) is the department's cases, active first,
with the quick filters Overdue and With Another Office. There is no Disposed tab or switch: a disposed row carries the
Disposed badge. The old Cases and Files addresses redirect to it.

- **The file (custody).** Whoever holds the file can **send it** (**Send Case**) to any officer, in any department. The sender
  writes a remark, chooses a pending action (examine, reply, file, comply, parawise comments…) and may set a due
  date.
  - The receiver gets a "file received" alert.
  - Before the due date the holder gets "due soon"; after it, "overdue", which the department's trackers also see.
  - The department admin can **recall** the file (**Recall Case**).
  - Moving the file **never changes ownership**.
  - Every move is kept in the file's history.
- **Closing a case (Open and Closed).** In the department's terms a case is **Open** or **Closed**, separate from the
  court's status.
  - Only a claimed case whose court status is disposed can be closed. The case page then shows **Ready to Close** and the
    primary button **Close Case**.
  - Who may close: the officer the file is with (if an officer of the owning department), the owning department's head
    wherever the file is, and the Super Administrator. The person needs the function Close Cases.
  - A remark is required. It is kept as an append-only note (kind Closing remark), with an audit row and a timeline event.
    Closing ends the file's movement and clears the pending action, so the case leaves With Me; Send and Recall are gone.
  - A closed case **reopens by itself** when a court record shows it no longer disposed, with an alert to the department.
    It can also be reopened by hand (**Reopen Case**, needs the function Reopen Cases: Department Head, Department Admin and
    the Super Administrator by default) with a reason, also kept as a note.
  - My Cases and Department have an Open / Closed switch. Closing is a record of its own (`case_closures`); the court's
    disposal mark is untouched. The stage list no longer offers "Closed".
- **Stage:** the case's stage is set by hand from 24 stages (notice issued, reply filed, appeal…). It is guided, not
  forced. The system never sets a stage itself.
- **Notes:** the holder of the file writes **drafts**, which become permanent when the file moves on. Anyone else's
  note is permanent at once.
  - Visibility is chosen **every time**.
  - Up to 5 files can be attached; they are virus-scanned and never sent to SourceTrace.
  - A note is never edited or deleted. A **correction** is a new note linked to the old one.
- **Documents:** upload a PDF, Word file or image of up to 20 MB.
  - The type is checked from the file's content, not its name.
  - Every file is **virus-scanned before it is stored**; an infected file is refused and the attempt audited.
  - Each document has its own visibility. Documents can be archived, never deleted.
  - Downloads of uploaded files are audited.
- **The case page** shows a summary header and tabs: Overview, Hearings, Orders, Documents, Notes, Timeline, and
  More (Parties, Linked cases, Custody and stage, Alerts, Details), and an Assistant tab for people holding that
  function (section 4.9). Beside the tabs a sticky **action rail** shows the person's task with the latest remark, "See
  all remarks", the **next hearing** badge (below), quick actions and the case's journey. **All of it is read from the
  database. Opening a case page never calls NAPIX.**

> ⚠️ **Worth a decision:** adding a note and setting a stage **raise no alert** to others on the case. (Section 6,
> item 8.)

### 4.4 Searching for a case

The Search page has **two separate searches**. The first never calls the court. The second does, and only when the
person presses its button.

```mermaid
flowchart TD
    S["Type in the search box:<br/>CNR, case number, party or advocate name"] --> L["1. Search ASLMS<br/>(our database, no NAPIX call)"]
    L --> R{Found?}
    R -->|"yes, exactly one by CNR"| OPEN[Opens the case]
    R -->|yes, several| LIST["List of matches<br/>(cases you cannot open appear<br/>as public court summaries)"]
    R -->|no| HINT["'Search the court' panel<br/>is shown prominently"]
    LIST --> CS
    HINT --> CS["2. Search the court<br/>(person chooses the kind and presses the button)"]
    CS --> G{"Allowed?<br/>switch on, allowance left,<br/>under 30 searches this hour"}
    G -->|no| MSG["Plain message:<br/>try again later"]
    G -->|yes| K{Kind}
    K -->|CNR| C1{Held with full record?}
    C1 -->|yes| LOCAL[Answered from our database,<br/>no NAPIX call]
    C1 -->|no| N1[1 call: full record,<br/>case stored or updated]
    K -->|"case or filing number"| N2[1 call: search,<br/>+ 1 call: full record of the exact match]
    K -->|"party or advocate name + year"| N3["1 call: search<br/>(2 calls for pending and disposed);<br/>rows stored, full record on 'Fetch details'"]
    N1 & N2 & N3 --> STORE["Stored, scored for departments<br/>(may create recommendations),<br/>never assigned automatically"]
```

- **Search ASLMS** reads only our database. A CNR, an ASLMS reference or a case number is matched exactly. Words
  are matched against parties and advocates. Filters are available, and a separate tab searches the **text of
  orders and documents**.
  - The Search page, Department Cases, Cause List, Reports, Audit Log and the Data Collection queue use one filter
    card (hero search box, fields, More Filters, and a strip with the result count and removable chips).
  - The case lists of the Case inbox have a **Search Words** box, and their columns can be sorted. Search words and
    sort are applied **on the server**, inside what the person may already see: neither can widen visibility, and an
    unknown sort key is refused ("bad_sort"). A search needs 2 to 100 characters and accepts words and five date forms.
  - Every Case inbox list, Recommended, the Unclaimed Pool, Transfers, Next Dates to Enter, Alerts and Search also sort
    by the column headers (a Sort By choice on phones and where the list is not a table) with a line above the list
    naming the order. The sort is kept in the address; the third click returns to the default order. Search orders a
    case the person cannot open by the date it shows, never by a date it hides.
  - Administration (Users, Designations, Tickets, the Offices tree), the Audit Log, Conversations in the Case
    Assistant, the Reports sections, Search the Court answers, the Department Hearings agenda, the tracking summaries,
    Data Collection lists (Failed Fetches, a request's items, Possible Duplicates) and the Court Calls log also have a
    search box and sort headers. As on the case lists, the server applies them inside what the person may already
    see, and an unknown key is refused ("bad_sort", "bad_q"). The Audit Log and the Court Calls log can be read
    oldest first as well as newest first.
  - The case page's tabs (Parties and Advocates, Hearings, Listings, Orders, Documents, Notes, Remarks and Movement)
    have a search box and an order too. The server applies them after the visibility rule, so a search never shows a
    note, remark or document the person may not open, and a case the person cannot open answers the same 404 whatever
    the search. Orders and Documents link to **Search Inside These Orders** and **Search All Documents** for the one case.
- **Search the court** needs the "search the court" function: department heads, admins, officers and the central
  operator have it by default. The person picks CNR, case number, filing number, party name or advocate name.
  - A **held case that already has its full record** is answered from our database, with no NAPIX call.
  - A **held case without its full record** is **updated in place**, never duplicated.
  - Results are **stored**, so the next person finds them with a plain ASLMS search.
  - Every court search is audited: who, what, how many calls, how many results.
  - Large advocate searches store the first 25 cases at once and the rest in the background, up to 300.

> ⚠️ **Worth a decision:** this differs from the idea "search our database, and if it is not there, search the
> court". Today the person **chooses** to search the court. The system does not fall back on its own. This was
> decided earlier so that court calls are always deliberate. A search the database answers still counts towards the
> person's 30 per hour. (Section 6, items 2 and 3.)

### 4.5 Hearings, next dates, alerts and the calendar

**Where hearing dates come from, and the one next hearing.** Each case has one next hearing, worked out by the server
in one place and used by every screen, the calendar and the alerts:

1. **The court's own record** wins: the earliest of the court's next date and the current cause-list listings that is
   today or later and after the latest order's date.
2. Otherwise **the latest order's reading**, shown directly with no confirmation.
3. Otherwise the court's last given date, once it has passed, stays as **Date Passed** (court dates are treated as
   ultimatums).
4. Otherwise a date an officer entered by hand, which exists only where the court gave no date at all.

**Next dates from orders.** Every 5 minutes the system reads new order text by fixed rules, with no AI.

- A direction with a written date ("list on 12.11.2026") shows as that exact date.
- A period ("list after four weeks"), a qualified date ("after 15.12.2026", "not before") or a returnable date shows
  as an **approximate** date counted from the order, with the words ("Around 11 Mar 2026, after 3 weeks, order of 18
  Feb 2026"). The court's own date replaces it when it arrives.
- When the court's record and an exact reading of the latest order give different dates, the court's date is shown and
  the difference is **flagged** (an "Order Differs" note, a Department Cases filter and a dashboard count).
- **No one can edit a date the court has given**, whether the court's own record or one read from an order. Only where
  the court gave no date (an unclear order, an order that names no next date, or no order) does the case appear under
  Alerts & Calendar, Next Dates to Enter, and an officer working on the case enters a date by hand. It is replaced
  automatically when the court gives one.
- **A misread order.** An officer holding Report Wrong Next Date reports the reading with a reason; the date stays and
  the Super Administrator is alerted. A holder of Correct Misread Next Date (the Super Administrator by default) then
  corrects it with the right date, or without one, which sends the case to Next Dates to Enter, or keeps it as read.
  Both steps are audited, and the court's own record never changes.
- **While a correction stands.** Once a correction is the date shown, Enter Next Date is refused with a plain message
  (a correction of that date stands; a different date in the order is made by correcting the reading again). The
  correction itself can be reported and corrected again, or withdrawn, which allows entering again. A case entered by
  hand is not refused, since its newer entered date takes effect.
- **History of the date.** Every change of the date a case shows as its next hearing adds a "Next hearing date
  changed" line to the case Timeline: the old and new date, where the change came from (the court's record, an order
  reading, a confirmation, a correction, an entered date), who made it, their office, when, and the reason given.
- Dates read from orders drive My Calendar and the hearing alerts without anyone confirming them.

**How a date is shown (the next hearing badge).** Every screen draws a next hearing date with one badge, always in
words as well as colour:

| Date | Shown as |
|---|---|
| Today, Tomorrow | Strong red |
| 2 to 7 days away | Soft amber, "In n Days" |
| Later | The plain date |
| A date counted from an order (a period or a qualified date) | Labelled **Around** |
| A court date already past | **Date Passed** |
| No date held | **No Date Yet** |
| A disposed case | **Disposed** (the court and item line are hidden, because a date held for a disposed case is stale) |

Days are counted on the Indian Standard Time day. The badge is used on the case header and rail, the case details
window, every Next Hearing column and the dashboard's hearing lists.

**Alerts** go to the people working on the case, in the portal's bell and by e-mail:

| Event | Alert |
|---|---|
| Hearing in the next 7 days | High. **Critical** within 48 hours. |
| New order stored | Yes |
| Next date changed, status changed, disposed | Yes |
| File received, file recalled | To the person concerned |
| Action due soon or overdue | Due soon is high, overdue is critical; also to the department's trackers |
| Strong recommendation | To the department's claimers |
| Assigned, taken over, transfer requested or decided | To the people concerned |
| A next date to enter (the court gave none) | To the officers working on the case |
| A next date reported as wrong | To the holders of Correct Misread Next Date |

- **E-mail:** critical alerts are sent at once. The rest come in a **daily digest** at 08:00, which also lists the
  next 7 days' hearings. Each person can change their preferences. E-mails never contain note text or document names.
- **Alerts only for owned cases.** Case alerts are raised only for cases a department owns or watches, and only for
  court dates in the next 14 days, so the historical load does not flood anyone.
- **My calendar** shows my hearings, the due dates of files I hold, and next dates read from orders.
  **Department hearings** shows the whole department.
- **The Cause list screen** shows any date and bench in court order, with each entry's recommendation or owner, a
  **Claim** button and the original PDF. The High Court publishes a separate list, with its own PDF, for each bench, so
  with **All Benches** a note above the entries says so; **View Cause List** then opens **Choose a Bench** (the day's
  benches in court order with their judges, lists and entries; **View** for the printed entries, **Original PDF** for
  the court's file), or opens the bench at once when only one bench has lists. Each list heading in the entries carries
  **View PDF** and **Download PDF** (with the documents functions). On a day with no list the button is disabled and
  says "No cause list is held for this day." Opening a cause-list PDF calls no court and is not audited.

### 4.6 The super admin runs the system

| Area | What the super admin does |
|---|---|
| Offices and designations | Creates departments with their head (picked from existing logins), directorates, units and designations |
| Users and access | Creates department admins and logins with no office yet, changes the type matrix, edits user-type names, grants single functions, approves head-change tickets. The Administration hub has a Users side panel and one page per user type. |
| Department mapping | Everything a department admin does, for any department. Plus the **scoring weights and thresholds**, and the generic State counsel codes. |
| Data collection | Starts, pauses and orders the historical load (Automatic Collection), watches the Overview, carries out requests at once (Collect Now) and fixes failed fetches, duplicates and data gaps (Problems and Fixes). Sees duplicates, the queue and discovery (section 2.5). |
| System health | Watches the 17 court APIs and ten ASLMS services, and three more when they are switched on (the Case Assistant Model, the Research Index Model and the Summary Writer). "Test now" makes one live court call, limited and audited. |
| Audit log | Searches every audited action, with before-and-after values |
| Reports | All four reports, State-wide, with Excel and PDF export (exports are audited) |

### 4.7 State oversight and the Auditor

- **State oversight** reads every case, the State dashboard (one row per department, the unclaimed count, hearings,
  overdue actions) and State reports. They cannot claim or change anything.
  They also hold View State Insights (row 258): the cross-filtering analysis of the State's cases, worked out as
  the note "State Insights: how the numbers are worked out" at the end of section 4 describes.
- **The Auditor** reads every case and the **audit log**: who did what and when, with before-and-after values and
  links from each case, person and record. Reading the audit log is not itself audited.

### 4.8 Standing counsel

Standing counsel see the cases that carry their department's counsel code, on a cause list or in the advocates. They
can write notes and upload documents. They see notes and documents marked "shared with counsel", and their own.

### 4.9 The Case Assistant

*Built on 24 October 2026 in **preview mode**; answered by a **local model** since 28 October 2026 (`ASSISTANT_MODE=ollama`).
The intended AI, SourceTrace, is still not connected (row 36).*

**What it is today.** A person with the Case Assistant function asks a question in words and gets back an answer
with its sources, shown as excerpts with their page numbers. The system works in one of four modes, set by
`ASSISTANT_MODE`:

| Mode | What answers | Where it may run |
|---|---|---|
| `off` (the default) | Nothing: the Assistant is hidden | Anywhere |
| `preview` | No AI. The system searches the stored court text with PostgreSQL's built-in text search, and the only words it adds are a fixed line, "Preview: passages found in the court records, not an AI answer." | Development and test only; refused in production |
| `ollama` | **A local model served by Ollama**, on the ASLMS host or a server the Government controls (default model `qwen3.5:4b`, changeable by a setting). It words an answer from numbered sources that ASLMS has already found and cites them. | Allowed in production, as the official stand-in until SourceTrace is available (**plan difference, owner's decision of 27 October 2026**) |
| `sourcetrace` | SourceTrace's answers, each with its sources | Not available: nothing to connect to yet, so it behaves as off |

**How the local model is reached.** Only through `backend/aslms/integration/ollama/`, over HTTP, and only for Case
Assistant questions. ASLMS's own programs hold no model, model runtime or model library, and a cloud model or address is
refused (the Assistant then stays off). A cold model answers "still loading, try again" and a busy one "busy, try
again shortly"; an unreachable server says the Assistant is unavailable. **Retrieval stays in ASLMS**: the system finds
the passages, the model only words an answer from them, and the cited excerpts stay visible beside it, because a small
model can slip (the owner's own test read a "returnable" date as the listing date). **Citations are checked on the
server**: only source numbers that were supplied count, and an answer with no valid citation is stored as "no match".
It is a reading aid; it informs and never acts.

**Where it is.** An **Assistant** tab on every case page, and an **Assistant** entry in the menu. Only the people
holding the function see them, and only while the mode is not off. **Split by purpose (owner, 12 November 2026; design
`assistant-ollama-work`):** the case page's Assistant tab is about **that one case** (This case, with other cases' court
orders for comparison, quick facts and the internal-records switch), and under its question box a line and the link
"Open the Assistant" lead to the menu's page. The menu's **Assistant page has three tabs**, each in the address
(`/assistant?tab=my-work`, `my-cases`, `court-orders`) with its own list of conversations: **My Work**, **My Cases** and
**All Court Orders**. My Work is shown only in the local-model and preview modes and opens first when shown; switching
tabs never asks the last question again. Earlier My Cases and All Court Orders conversations started from a case page
are listed on the page's tabs.

**Quick facts (28 October 2026).** On a case's Assistant tab (This case), six questions are answered from the case's
court record **without the AI**: next hearing, parties, advocates, status, last order date and bench. They are
recognised only when the whole question is one of a few fixed English forms (for example "when is the next date"),
or two of them joined by "and"; anything else goes to the model. The answer is one or two lines marked "From the Case
Record", cites the case's Case Details, works even while the model is loading, and counts as one of the 30 questions
an hour. This is a difference from the plan's wording (answers written by the AI): a fact held in the record is stated,
not generated. **Repeated answers.** The model is given the person's earlier questions as context but not its own
earlier answers, because a small model copied them; each answer records how much it repeats the one before, and
`aslms assistant repeat-check` measures it.

**Meaning search and checked answers (row 251, in service since 24 November 2026; its filters panel and passage view, row 275, since 25 November 2026).** When the research
index is switched on (`RESEARCH_INDEX_ENABLED`), the Assistant's All Court Orders and My Cases questions, and the related
orders of a case, are searched in two ways at once: by words (case numbers, citations, section numbers) and by meaning.
Meaning search needs the court orders cut into passages that follow the order's own parts, and one short sheet per case
written from the court's case details (case type, category, acts, parties, status and short orders; never the next hearing,
owner or any internal record). A second local model, `embeddinggemma:300m` on the same Ollama server, turns each passage
into a list of numbers, kept in the database, so a question worded differently from the order still finds it. The two
result lists are merged; judgments and final orders rank above routine procedural orders, one order gives at most two
passages, and the model is shown the surrounding part of the order. A person can narrow a question by form of order,
outcome, an Act, a cited judgment and dates, and by an outcome read by rule as against the State; ASLMS refuses such a
filter while the index is off rather than ignore it. If the question cannot be turned into numbers in a few seconds the
answer is built from the word search alone. Nothing from notes, remarks, internal documents or drafts is ever read, and
the index makes no call to the court.

**Every local-model answer is checked on the server before it is shown** (cases, My Cases and All Court Orders; not My Work
or the quick facts, which ASLMS writes itself). Each sentence must carry a citation if it states a fact; a quoted passage
must match the cited text character for character; and every date, number, case number, citation, name and outcome in it
must appear in the text it cites. A sentence that fails is removed and one line says how many were removed; if the first
sentence, more than half, or every cited sentence fails, no answer is shown and the person is told no answer supported by
the records was found. The checks cannot tell a wrong reading of correctly quoted text, so answers stay labelled as AI
answers and every source stays open beside them. Cited orders keep the order's page, the PDF's and text's fingerprints and
the version of the rules, and an order whose text has changed since is never cited. (Round 2, row 275, brings the filters,
the passage view and the Data Collection section to the portal.)

**The scopes** (the case tab has This case only; the page's tabs are the other three; a one-line note under the
question box names what is searched):

| Scope | What is searched |
|---|---|
| **This case** (the case page's Assistant tab) | The case's own court orders and the court filings the person may see. Court orders of other cases appear apart, under "Related orders in other cases". |
| **My cases** | The court orders and visible court filings of the cases the person works on: assigned to them, the file with them, claimed by them, or their counsel codes. Up to 1,000 cases, newest activity first. |
| **All court orders** | Every court order in ASLMS, whichever department owns the case, plus the court filings the person may see. |
| **My Work** (the page's first tab; local-model and preview modes only) | The person's own lists, never court text, notes, remarks or documents (below). |

The conversation sits in a box of fixed height with its own scroll bar, so the page does not grow; a new answer
scrolls into view.

**My Work (12 November 2026, row 189).** Questions about the person's own work, answered from **twelve fixed
questions**, each read from the service of the screen that shows those facts and run with the person's own rights:

| Question | Read from (the screen) |
|---|---|
| Files with me that have a pending action (overdue, due in the next 7 days, or all) | Case Inbox, With Me (and My Cases for the next 7 days) |
| Files with me | Case Inbox, With Me |
| Files I sent or recalled, and whether they are still where I sent them | Case Inbox, Sent by Me |
| Hearings of my cases (today, tomorrow, this week, next week, or two dates) | My Calendar |
| My cases on tomorrow's cause lists | My Calendar |
| My action due dates and next dates to confirm | My Calendar |
| My unread open alerts | Alerts |
| New orders in my cases, from my new-order alerts (1 to 30 days) | Alerts |
| What needs my attention today | The dashboard |
| Cases I claimed (last 7 days, last 30 days, or all) | Case Inbox, My Cases: the cases with the "Claimed by Me" badge (claimed, or brought by a transfer the person accepted, still held by the department) |
| Cases my department has claimed (same periods) | Case Inbox, Department: every row for a department or unit head, only the rows assigned to the person or their unit otherwise ("that you can see") |
| Cases recommended to my department and waiting to be claimed (Strong, Possible or any) | Case Claim, Recommended (only with the Claim function in that department) |

- **The count comes first, written by ASLMS.** Every answer starts with the count ("You claimed 14 cases in the last 30
  days."), then at most one more figure, then "Showing all 14." or "Showing the first 25 of 41", then at most 25 rows
  in a table with links to the case (or, for a recommendation, to the Case Claim window where the person decides) and
  "Open the Full List". The text names no case; the cases appear only in the rows.
- **The local model only chooses which list.** It is given the question and the twelve choices and picks one with its
  settings; it writes no answer, reads nothing and changes nothing. When the model is loading, busy or down, or its
  choice is not valid, a fixed keyword table chooses at once, so My Work never answers "busy" or "starting". In preview
  mode the keyword table alone chooses, with the same answers.
- **Never shown:** remarks (even one's own), note text, document text or names, alert bodies, recommendation reasons or
  scores. A row is a snapshot "as of" the time asked; a row whose case the person can no longer open says "A case you
  can no longer open" and the rest stays. Reading alerts here marks nothing read, and an answer holds no Claim, Send or
  Assign button: the Assistant informs and never acts.
- **A suggestion, never automatic.** When a question asked in My Cases or All Court Orders looks like one for My Work
  ("how many cases were claimed by me?"), the answer offers "Ask in My Work"; nothing is asked again without the click.
- A My Work question counts as one of the 30 questions an hour; its audit row records which list was chosen, its
  settings and the counts, never the text. My Work is not offered when SourceTrace answers.

**Citations.** An answer carries numbered references (S1, S2) in its text. They are buttons: clicking one opens
that source in a dialog with the document, its date, the order number, the page and the matching excerpt with the
matching words highlighted, and a link that opens the record; a "Sources (n)" button opens the full list. (Answers
that have no numbered references, such as preview passages, keep their list under the answer.) An answer can be **copied into
a case note** with its references written in words; the person edits it and saves an ordinary note. Pressing Enter sends the question
and Shift+Enter starts a new line. Each user may ask 30 questions an hour, one at a time. A question must be 3 to 2,000 characters and must not contain note text.

**Data-handling rules** (enforced on the server; they are the rules auditors should check against):

1. **Court information is the default, in every scope and every mode.** Court orders and judgments, the court filings
   the Assistant is allowed to use, the case details and the hearing and listing history, for the cases in scope that
   the asker may see. This is NAPIX court data and is open to every Assistant user: court orders and judgments of
   every case may be searched and cited, even for a case the person cannot open. Such a source opens in a read-only
   court-record page that says "This is the court's public record. You cannot open this case in ASLMS." It shows only
   public facts (case number, parties, advocates as listed, hearing dates), never the owner, notes, custody or
   documents, and it opens only from a citation in the person's own answer. Each opening is audited.
2. **Internal records of one case: only after the officer switches them on.** Saved notes, the file movement trail
   (shown as the case's journey, with remarks only where the person may see remarks on the custody tab), pending
   actions and department documents (uploads of the department and attachments of notes the person may read) are read
   only when **all** of these hold:
   - the mode is `ollama`;
   - the question is asked from **that case's Assistant tab**, in a conversation whose switch **"Include This Case's
     Internal Records"** the officer pressed (the server keeps the switch as a stored state of that conversation; a
     flag sent by the browser is not trusted);
   - the records belong to **that one case**: never another case, never the sidebar Assistant, never the My Cases or
     All Court Orders scopes;
   - the asker may open them on the case page **at that moment**, under the case page's own visibility rules
     (per-note visibility, private-to-office, counsel-shared, and the State-oversight rule of section 3.4).
   - **Drafts are never read**, not even the asker's own.
3. **The switch** applies to that conversation only, from the moment it is pressed. It is recorded in the audit log
   (`assistant.internal_included`, with identifiers and no text), a banner shows that internal records are included,
   and sources taken from them are labelled internal. There is no "off": to stop, the officer starts a fresh,
   court-only conversation. A conversation with the switch on is visible only to the person who asked. The Assistant
   may suggest the switch when a question mentions notes or the file's whereabouts, by a fixed keyword check, but it
   never switches itself on.
4. **SourceTrace keeps the plan's rule.** The wider reading in items 2 and 3 belongs to the local model only. Nothing
   internal, no case note, no internal document, no attachment and no file remark is ever sent to SourceTrace; only
   court orders and uploaded court filings may be.
5. **No court text or internal record leaves Government infrastructure.** The model runs on the ASLMS host or a server
   the Government controls; there is no cloud model.
6. **Internal material is otherwise private and never searched or sent.** Notes, note attachments, internal and admin
   documents, file remarks, drafts and cause-list files stay out of the Assistant's reach in every other case.
   **Department uploads, court filings included, stay private to the department**: they appear only for people who
   may already see that document, and a filing kept private to an office never appears at all.
7. **Conversations are private to the person.** No one else can read them. A case conversation closes to the person if
   they lose sight of the case, and a citation of a document or record they can no longer see is withheld, with its
   answer (the text is shown again only under the reader's current rights).
8. **Audit.** Every question, answer and court-record opening writes an audit row with lengths, fingerprints and ids,
   never the text. The system refuses to start if a model runtime is installed in ASLMS's own
   programs, and the pre-deployment check (`aslms ops preflight`) refuses a cloud model or address.

> **Next steps:** the real SourceTrace connector (row 36, blocked on SourceTrace's API documentation) replaces the
> local model. My Work (row 189) is built on its branch; the owner's live check records whether the local model
> returns a choice for the twelve questions (otherwise every choice is made by the keyword table, which is still
> correct). The model's reply fields were written from Ollama's published documentation and the owner's own test; the
> owner's live check (row 195) confirms them.


#### How ASLMS reads an order

*Built in row 250 (15 November 2026; migration 0038) and deployed on 17 November 2026. It uses fixed
rules: no AI, no court call, nothing sent to SourceTrace. It varies the plan, which gave the reading of orders to
SourceTrace; the owner chose "local first" on 12 November 2026.*

**What it does, in plain words.** Every order of the Gauhati High Court is printed from one template. ASLMS reads the
stored text of each order the way a clerk would: it finds the header (the CNR, the case number, the parties and their
addresses, the advocates), the judges, the heading, the date, the numbered paragraphs and the judge's sign-off. It
removes the page markers, the stray word "undefined" and the closing line "Comparing Assistant", and joins lines that
were broken across pages. It never changes the stored text. For every part it keeps the page and the exact place in
the text, so a statement can always be traced to the court's own words.

- **Orders are tagged** as a judgment, a final order or an interim order; as a registrar's order or not; and as
  procedural (for example "List after four weeks") or substantive. The tag never changes what the court reported.
- **For judgments and final orders** it also reads the outcome (allowed, partly allowed, dismissed, disposed of,
  withdrawn or closed), the directions to a party with any time limit and the date it falls due, the acts and sections
  cited and the earlier judgments cited, each with its page. A judgment's paragraphs are grouped into its parts
  (facts, the petitioner's submissions, the respondents' submissions, issues, reasoning, conclusion), and a part never
  cuts a paragraph. An interim order is one unit.
- **Checks against the court data:** the CNR, case number and date printed in the order are compared with what ASLMS
  holds. A difference is shown to the Super Administrator on Data Collection, Problems and Fixes, Data Gaps, as "Order
  Reading Checks" (identifiers and printed values only, never the order's text). Nothing held is overwritten.
- **Common orders**, one PDF printed for several cases (20,613 on 15 November 2026, up to 64 cases on one), are
  labelled "Common Order" and are not errors.
- **On the case page,** the Orders tab's "What the Order Says" shows the cleaned order without the cause title and
  addresses, the next-date sentence marked, the labels above, and for judgments and final orders the outcome,
  directions, acts and judgments cited with links that open the PDF at the right page. A person sees it only if they
  may open the case and its documents. An order with no reading says why: Not Read Yet, Scanned Not Read, Text Could Not
  Be Read or Not Read Into Parts; a person who may not open the order's PDF sees only the court's next-date sentence.
- **Traceability.** Each reading keeps the order, the PDF's SHA-256 fingerprint, the fingerprint of the text read and
  the version of the rules. When a PDF, its text or the rules change, the order is read again, and the old reading is
  marked replaced and kept, never deleted.
- **Running it.** A job every 5 minutes reads new orders (no court call, no effect on court work); a one-time catch-up
  reads the roughly 260,000 orders already held. Once a day, from 01:30, a full check reads again any order whose PDF or
  text changed, and the whole set is read again when the rules are improved (version 2, 17 November 2026: the block of a
  linked case ends where it ends, and a page before the first printed marker is counted back). In a test on 3,000 dev orders 98.0% followed the template; the rest
  are kept whole with a note. Scanned orders are not read (no text recognition in Phase 1).

The worked example is Annexure E of the Software Documentation. The meaning search (above), the AI summaries, Similar
Cases and the precedent notes (below) are built on these readings.

#### Reading a case's AI summary (rows 252 and 284; in service since 18 December 2026)

*Written by the local model from court information only; switched on by the owner on 18 December 2026. Only people
holding the Case Assistant see it.*

- **Where it is.** The case page's **AI Summary** tab (second, after Overview) holds the case summary in four parts:
  What the Case Is About, What the Court Has Ordered, Where It Stands and Directions to the State. A judgment or final
  order also has its own summary on the Orders tab, under What the Order Says (What the Court Decided, Main Reasons,
  Directions to the State). Both carry the strip "AI Summary: Check Against the Orders" and are reading aids: they never
  change a court record, a date, a stage or an owner.
- **How to check a sentence.** Every sentence ends with buttons naming its sources (an order's date and page, or Case
  Details). A button opens the passage the sentence cites, with the order at that page; read the order's words there
  before relying on the sentence. ASLMS checks each sentence before it is shown: its quotations, dates, numbers, case
  numbers, names and outcome must be found in the sources it cites. A sentence that fails is removed, and a line under
  the summary says how many were removed.
- **An added source.** When a sentence's date, number, case number or name is found not in the sources the model gave
  but in another source it was shown, ASLMS adds that source (at most two) to the sentence; it shows like any other
  source button. A sentence citing nothing never gets one.
- **What the states mean.** **Writing**: the summary is being written; the page may be left and it appears when ready.
  **Out of Date** and **Refreshing**: a new order has arrived; the earlier version stays shown until the new one is
  written (in the background for a claimed case, on the next opening otherwise). **Withheld**: the checks removed more
  than half the sentences, left none cited or, for an order summary, left nothing of What the Court Decided; nothing is
  shown and the officer reads the orders (the link to the Orders tab is given). Unlike an Assistant answer, a summary is
  not withheld because its first sentence failed: that sentence is simply removed (owner, 20 December 2026).
  **Switched Off**: the last summary is shown but no longer brought up to date. **"Its text has not been read yet"**:
  the newest order was still being read when the summary was written; it shows Out of Date and is written again once
  the order is read.
- **Versions.** Every writing is a new version; **Versions** lists the earlier ones with why each was written. Opening
  the tab asks for the summary once and counts in the person's 20 summary requests an hour.
- **Who writes it, and when.** The separate summary writer writes one summary at a time, a person's request first, then
  every claimed case, then the judgments and final orders of claimed cases. It works beside the court's work, but gives
  way within about half a second to a Case Assistant question or a precedent note. A case whose newest order is still
  being read waits for it in the background for at most a day.

#### Similar cases and Find Cases Like This (rows 252 and 284; in service since 17 December 2026)

- **Similar Cases** (case page, under More) lists the ten cases whose orders and case details read most like this
  one's, closest first, leaving out the case itself and the cases already linked to it. Each shows its status, the
  outcome read by rule and the matching passage of its orders, which is the court's text, never AI text. A case the
  person may not open is marked **Court Record Only** and shows only the court's public facts. **Ask About Similar
  Cases** opens the Assistant on those cases. No model writes this list: ASLMS works it out from the vectors it already
  holds.
- **Find Cases Like This** (Assistant page, All Court Orders) takes a description of an issue (10 to 2,000 characters)
  and lists the ten cases most like it, with their matching passages; the tab's filters apply. **Ask About These Cases**
  then limits the tab to those cases (at most 10, shown as a chip), so the next question is answered from their orders
  only. Each search counts as one of the 30 questions an hour; the audit row records that a search was made, never its
  words.

#### Precedent notes (rows 253 and 285; switched off until the owner's check)

*Built and deployed on 15 and 18 December 2026 and switched off (`PRECEDENT_NOTES_ENABLED`) until the owner's check of
the local model. While switched off, the button is not shown; saved notes would stay readable.*

- **Writing a note.** On All Court Orders, **Write a Precedent Note** asks for the issue (3 to 300 characters) and the
  number of cases at most (12 by default), and uses the tab's Search Filters. ASLMS finds the orders by the meaning and
  word search (substantive judgments and final orders; interim orders only if ticked), one order per case, and the local
  model writes one entry per order, reading only that order. The note is written in the background; the officer may
  leave the page. The **Precedent Notes** card lists the officer's notes with their state, and the note page shows the
  progress ("Reading 4 of 12 Orders").
- **Reading it.** Entries are grouped by year and then by the outcome read by rule. Each has the Holding, Reasoning in
  Brief, Directions to the State and the facts read by rule, every sentence checked like an Assistant answer and cited;
  a citation opens the exact passage, and **Open the Order** opens the order at its page (or the court-record view for
  a case the officer cannot open). **Read and Left Out** lists the orders read and why each was left out.
- **What the words mean.** **Stopped Early**: the note's time ran out, ASLMS was restarted or the model stopped
  answering; the entries already written are kept. **Withheld by the Checks**: no statement supported by the order was
  written, so only the facts read by rule are shown. **Text Has Changed**: an order's text changed after the note was
  written; Write Again brings it up to date.
- **Write Again and Copy to Note.** Write Again writes a new version and keeps the earlier ones under **Versions**.
  **Copy to Note** copies the note, with its label and citations in words, into a note of a case the officer chooses;
  the officer edits it and saves an ordinary note.
- **Limits and privacy.** One note at a time per officer, 10 a day, at most 5 waiting in all ("Many notes are being
  written; try again in a few minutes"). A note is built from court information only and is its officer's own: no one
  else, not the Super Administrator, can open it. The audit log records counts only, never the issue's words.

#### State Insights: how the numbers are worked out (rows 258 and 259)

The Insights page (first under Oversight, before Reports and Audit Log; the screen is row 259) answers "what is the
state of our litigation, and where are the problems". Every figure is counted by the server from the court data ASLMS
holds and the work recorded in ASLMS; nothing is guessed by an AI.

- **Which cases are State cases.** The court does not say, so ASLMS works it out and labels it "worked out". A case is
  a State case when at least one of these holds: a party is the State of Assam or the Government of Assam; a respondent
  is named with a government service tag (IAS, IPS, ACS and the like); a printed counsel code is a government code (a
  State code, a code mapped to a department, or a GA, PP or AG form for Assam); the cause title of its latest order
  names the Government of Assam or a department ASLMS knows; it is a contempt case whose original writ is held and is
  itself a State case; or a department has claimed it. An unmapped standing counsel code alone does not count, because
  standing counsel also appear for Union bodies and universities.
- **Interlocutory applications** are counted inside their main case ("Applications Pending: 2"), not as cases of their
  own, unless "Include Interlocutory Applications" is switched on.
- **Departments in three bands, never added together.** For each department: Claimed (it said the case is its own);
  Recommended, Not Claimed (an open recommendation); Named in the Cause Title or by Counsel Code (neither claimed nor
  recommended). A case is in at most one band for a department, and the bands are shown side by side, never as a total.
- **The readings by rule.** From the cause title of the latest order (the part row 250 locates) and the respondent names,
  ASLMS reads the department phrases ("FINANCE DEPARTMENT" gives FINANCE), the posts named (Principal Secretary,
  Deputy Commissioner and the like) and, for contempt cases, the original writ number. A phrase equal to a department's
  own name points to it at once; any other printed form is mapped once by a department administrator on Department
  Mapping (Names in Cause Titles). A writ is linked only when ASLMS holds that case; nothing is invented.
- **Subject groups and kinds of case** come from the court's own categories and case types, placed in groups the Super
  Administrator can change (Insights Groups). A category the court adds later shows as "Not Grouped" until placed.
- **Who sees what.** View State Insights (State Oversight) shows the whole State; View Department Insights (Department
  Head and Department Administrator) shows one department's three bands, within what that person may open. Other
  departments' recommendations are never named in a department's view. Exports to Excel and PDF are audited and hold
  only cases the viewer may open, never notes, file remarks or documents.
- **Freshness.** The readings are refreshed every 10 minutes for changed cases and rebuilt every night at 04:45; who has
  a case, its status and its next hearing are read live at every click.
- **Using the page (row 259).** Every bar, figure and table row is a filter: a click narrows every other count and the
  case list, a second click removes it, and each filter shows as a chip with Clear All. The status switch (Pending,
  Disposed, All), State Cases Only, Include Interlocutory Applications and the dates (Date Of with From and To, or a
  quick choice such as Next 7 Days) sit on top. Every chart has View As Table, the same numbers with a filter button on
  each row. The whole selection is kept in the page address, so a link can be sent to a colleague, who sees the counts
  of their own view. A link to a view the colleague may not see (for example another department's) opens their own
  view with a short note and Clear Filters, never an error page. A click in the Compliance section keeps the department
  and the Claimed band already chosen. On a phone the charts are shown one below another (row 315). Export Excel and Export PDF open a dialog with the owner's 33 fields in four groups (the choice is
  remembered in the browser); a PDF holds at most 2,000 cases, the Excel file every case up to 100,000.

### 4.10 General requests

Any signed-in officer can ask for something that is not a case action: a new login for a colleague, a change to their
own access, a correction of case data, a problem with the portal, or anything else. No function is needed to raise
one. The request is numbered like any ASLMS record, for example `ASLMS/HOME/GRQ/2026/000012`.

1. **Raising.** The officer opens **My Requests**, presses **New Request**, chooses the kind and writes a subject and a
   description; a New User request also takes the person's name, e-mail, office and designation, and a Correct Case
   Data request may link one case the officer may open. Attachments may be added. Nothing is created from these
   fields.
2. **Where it goes.** A request raised in a department, or in any office under it, goes to the **Department
   Administrator** (anyone holding Handle General Requests in that department). A request from a Department
   Administrator, from a State-level officer, or from a login with No Office Yet goes straight to the **Super
   Administrator**; so does one from a department that has no active administrator, with a "Routed" step saying why.
3. **The Department Administrator** sees it under **Administration, General Requests**, with counts and how long each
   has waited, and a count in the side menu. They add remarks, **Resolve** it (Done, or Not Possible, always with what
   was done or why not), or **Forward** it to the Super Administrator with a required remark. On a New User request a
   handler who may create logins gets **Open New User Form**, filled from the request; the login is still created by
   the usual audited form, and the request is then resolved by hand.
4. **The Super Administrator** resolves it, or **Sends It Back** to the department with a required remark (for
   example "you can create users of your department yourself"). A request may go back and forth; every forward needs a
   remark and the queue shows how many times a request was sent back.
5. **The track.** The requester sees every step in full, with names, designations, times and remarks: raised, routed,
   forwarded, sent back, remarks, resolved, reopened, closed or withdrawn. There are no hidden handler notes. Each step
   alerts the people concerned in the portal and by e-mail, following their preferences.
6. **After resolution.** The requester may **Close** the request, or **Reopen** it with a remark within 14 days; it
   goes back to the level that resolved it. A resolved request that is neither closed nor reopened closes itself after
   14 days. The requester may **Withdraw** an open request at any time. Closed and withdrawn requests are final.
7. **The 30-day alert.** A request still open 30 days after it was raised (or reopened) sends one alert to the
   department's Head of Department, who has a read-only view of the department's requests. The request does not move.

A request never changes a case: a linked case is shown to each reader only as far as they may open it ("A Linked Case
You Cannot Open" otherwise), and corrections of court data stay with the court refresh and the case page's own
correction actions. The daily job at 05:20 IST does the 14-day closing and the 30-day alerts.

> ⚙️ **You can change this:** the reopen window (`GENERAL_REQUEST_REOPEN_DAYS`, 14 days) and the Head of Department's
> alert (`GENERAL_REQUEST_HEAD_ALERT_DAYS`, 30 days) are settings; who handles requests in a department follows the
> function Handle General Requests, which the Super Administrator can grant.

### 4.11 Entering a case for any court

Since 5 December 2026 (the owner's change of plan) an officer can enter a case before **any court or forum**: the four
seats of the Gauhati High Court, the district courts of Assam, the Supreme Court, other High Courts, tribunals and
other forums. ASLMS looks the case up in its own records first and then, for the High Court seats and the Assam
district courts, at the court. **Saving is the officer's own claim** for the department. Nothing is assigned by the
engine, no second record of a held case is made, a typed CNR is never stored as the court's, and nothing is linked
to a court record without the holder's decision.

**Who.** Enter Cases (Department Administrators and Department Officers by default) for one case at a time; Enter
Cases From a Sheet (Department Administrators by default), with Enter Cases in the same department, for a sheet.

```mermaid
flowchart TD
    S["Case Inbox: Enter a Case<br/>(or Search: Not Found? Enter This Case)"] --> W["1. Which Case<br/>court, then CNR or type, number, year"]
    W --> L{"2. What ASLMS Found<br/>(ASLMS's records first, then the court)"}
    L -->|Court Record Found| C["Compare with What You Typed<br/>Confirm and Claim"]
    L -->|Held by Another Department| H["Stop: no second record<br/>Ask the Holding Department"]
    L -->|Already with Your Department| O[Open Case]
    L -->|"Not found / could not be checked /<br/>not a court ASLMS can check"| M["Save as a Manual Entry"]
    C --> D["3. Details (optional)<br/>Save and Claim"]
    M --> D
    D --> CL["Claimed for the department<br/>in the officer's name; file with the officer"]
    CL -->|court case| N[Kept current like any court case]
    CL -->|manual entry| R["Re-check: daily for 30 days, then weekly<br/>(High Court seats and Assam district courts)"]
    R -->|a court record turns up| F["Court Record Found<br/>This Is Our Case / Not Our Case"]
```

1. **Where to start.** **Case Inbox → Enter a Case** (the page's main button), with **Enter From a Sheet** beside it
   for sheet holders. On **Search**, when a High Court search by CNR, case number or filing number finds nothing,
   **Not Found? Enter This Case** opens the form with the court and values filled in; its look-up reuses that search,
   so no second court call is made.
2. **Which Case.** An officer of several departments first chooses **For** which department. The court is chosen from
   one list with a search box, grouped as High Court Seats, District Courts (by district), Supreme Court, and
   Tribunals and Other Forums. For a High Court seat or an Assam district court the case is identified by **Case Type,
   Number and Year** (with **This Is a Filing Number**) or by its **CNR** (16 characters beginning with the court's
   code; a CNR of another court is pointed out with **Use That Court**). For any other forum: its case type, number and
   year, and an optional **Number As Printed**; a missing case type is asked for with **Missing Case Type? Ask for It**,
   which opens a general request (section 4.10) without leaving the form. The button reads **Check the Court Record**,
   or **Continue** for a court ASLMS cannot check.
3. **What ASLMS Found.** ASLMS looks in its own records first (same CNR, or same court, type, number and year, or same
   filing number), with no court call. Only if nothing is held does it search the court. That search counts in the
   person's 30 court searches an hour and the court family's allowance, is audited, and stores what the court returns
   as an unclaimed court case. The answer is one of:
   - **Court Record Found**: the court's record beside **What You Typed**, with **Differs** marked, and **Strong Match
     for Your Department** or **Possible Match for Your Department** when the engine scored it for the department.
     **Confirm and Claim**, or **Not This Case: Edit What I Typed**. Several court records: choose one by its CNR.
   - **Held by Another Department**: the holder, its ASLMS number and the office with the file; no second record.
     **Ask the Holding Department** (a remark of 10 to 500 characters) alerts the people who assign cases there and
     the officer with the file, asking for a suggestion (joint holding) or a transfer. It moves nothing.
   - **Already with Your Department**: **Open Case**.
   - **No Court Record Found**, **The Court System Could Not Be Checked** (the reason in words; ASLMS checks again an
     hour later) or **Not a Court ASLMS Can Check**: save as a Manual Entry.
4. **Details, then Save and Claim.** Four optional sections: Parties and Our Side, Dates, Subject and Grouping (the
   Insights group), Advocates. After Confirm and Claim only Our Side and Subject and Grouping are asked. **Assign Now
   (Optional)** is offered to people who may assign. **Save and Claim** claims the case for the department in the
   officer's name, audited like any claim; the file starts with the officer. The server checks the look-up (valid for
   30 minutes) and the duplicates again. The ASLMS number uses the court's code: `GHC` for the High Court, the
   establishment's own code for a district court (for example `ASLMS/ASKM01/CASE/2026/000001`), `SCI` for the Supreme
   Court, the forum's code for a forum.

**On the case page of a case entered by hand**

- The **Manual Entry** badge in the header and the rail card **Entered by Hand** ("Entered by <office> on <date>",
  and when ASLMS checks the court record again, or that it cannot). A line says the details are as entered, not from
  the court. The typed details fill the case page, inbox, alerts, reports, calendar and Insights like court data.
- **Entry Record** (Details tab): the values as entered and every version (Entered, Corrected, Hearing Update, Linked
  to the Court Record) with what changed, why, by whom and when.
- **Edit Entry**: a correction with a reason (5 to 500 characters), kept as a new version. While the case is a manual
  entry the court, type, number and year can be corrected too (the ASLMS number stays). Once linked to the court's
  record, only Our Side, the subject and the Insights group can be changed; nothing from the court is changed by hand.
- **Update After Hearing** (rail; for a person holding Enter Next Dates who has the file or is an officer of the owning
  department): the hearing date, **What Happened** (3 to 2,000 characters), the outcome (Adjourned, Heard, Reserved,
  Disposed, Other), then the next date and purpose, or **No Date Given** with a reason, or for Disposed the decision
  date and nature of disposal. **The Order of This Hearing (Optional)** takes the order file and its kind; once a file
  is chosen the officer must tick **This is the court's order as issued**, and nothing is saved until it is ticked.
  The officer's hearing record is never changed by the court's record of the same hearing, which is kept beside it.
- **Upload a Court Order** (Orders tab, manual cases only): the same, with the order date. An uploaded order is
  scanned like every upload, seen by everyone who may see the case, shown as "Uploaded by <office>", and read like any
  court order (text, parts, next date, meaning search, Case Assistant).

**The re-check.** For a High Court seat or an Assam district court, ASLMS searches the court again every day for the
first 30 days, then weekly (the 05:40 job; the worker makes the searches within daily numbers and the allowance). It
pauses while the case is closed or a found record waits for a decision, and stops once linked. The Supreme Court and
forums are never checked. The court data ASLMS collects anyway is watched the same way.

**Court Record Found.** When a court record that may be the case turns up, the officer with the file and the
department's Enter Cases holders get the **Court Record Found** alert and notice (with the number, CNR, parties and how
it was found). Meanwhile that court record is held back: not recommended, not in the pool, not claimable by anyone
else.
- **This Is Our Case**: the case keeps its ASLMS number, notes, file movement and documents; the court's details replace
  the typed ones (which stay in the Entry Record); the full court record is fetched and the re-check stops. If another
  department holds that court record, or it has records of its own, nothing moves: the pair goes to Possible Duplicates
  and the existing transfer and suggestion actions apply.
- **Not Our Case** (a remark of 3 to 500 characters): never proposed for this case again.

**The Case Chain** (top of the Linked Cases tab, on every case): the earlier and later stages of the same dispute with
their relation (Appeal, Revision, Review, Writ Against, Transfer, Execution, Other). **Link Another Stage** (Enter
Cases, sight of both cases, the department holds one of them), **End Link** with a reason (kept as ended), and
suggestions from the court's lower-court details with **Link** or **Enter This Case**. A linked case the reader cannot
open is shown by its court and number only.

**Enter From a Sheet** (Case Inbox → Enter From a Sheet):

1. **Download Template**: the Cases sheet with the form's columns, How to Fill, and the courts with their codes.
2. **Check a Sheet**: an .xlsx of up to 5 MB and 500 rows, virus-scanned, read once and **never stored**. No court
   call. Each row gets a state (Needs Correcting, Ready to Look Up, Held by Another Department, Already Yours, Repeated
   in the Sheet…).
3. **Check the Court Records**: one look-up per row, queued a limited number an hour per court family; the page reads
   the sheet again every 15 seconds. These look-ups do not use the officer's own hourly searches.
4. **Apply**: tick the rows whose court record is the case (**Tick All Exact Matches**), then **Apply Sheet**, which
   shows the counts before **Apply and Claim**. Ticked rows are claimed with the court's record, rows not found or not
   checked are saved as manual entries, rows not ticked are skipped, and held, repeated or wrong rows are left. If the
   plan changed since the review, Apply refuses and shows the new plan. A sheet not applied in 7 days is closed.

**Reminders.** At 07:30 a case entered by hand whose hearing passed with nothing recorded raises **Enter What
Happened** to the officer with the file. The Dashboard's **Needs Your Attention** shows **Enter What Happened**
("Hearing passed, nothing recorded") and **No Next Date** ("Give the next hearing date") to people who enter next dates
on the case.

**The court list.** Administration → **Courts and Forums** (the Super Administrator) lists every court: the High Court
seats and the District Court establishments read from NAPIX (read-only, with **Load Case Types** to queue a court's
case types), and the forums the Super Administrator adds with **Add Forum** (name, level, a case-number code of 2 to 10
capitals or digits that cannot change once used, place), each with its own case types (Add, Edit, Deactivate,
Reactivate). A forum with entered cases that are still Open cannot be deactivated: the screen says how many and asks
for them to be closed first. An inactive forum takes no new case; its cases stay.

> ⚙️ **You can change this:** who may enter cases follows the functions Enter Cases and Enter Cases From a Sheet; the
> re-check periods and daily numbers (`ENTRY_RECHECK_*`), the District Court part of the nightly refresh
> (`ROLLING_REFRESH_DAILY_MAX_DC`) and the size and pace of a sheet (`CASE_IMPORT_*`) are settings.

---

## 5. Data handling at a glance

*For questions such as "where does your data come from, where is it kept, who can see it?"*

| Question | Answer |
|---|---|
| **Where does the court data come from?** | Only from the official NAPIX APIs of the eCourts / Gauhati High Court and, for cases entered by hand and the court list, the eCourts District Court APIs of Assam, using ASLMS's own credentials. No website scraping. Cases before courts NAPIX does not cover (the Supreme Court, tribunals) are entered by hand and labelled as such. |
| **What court data do we keep?** | Public court records: cause lists, case details (parties, advocates, acts, hearings), orders and judgments. Every answer is also kept exactly as received. |
| **What do users add?** | Ownership decisions, file movements with remarks, notes, uploaded documents, stages, confirmed dates, and cases entered by hand with their hearing updates and uploaded court orders (each correction kept as a new version). |
| **Where is it stored?** | On ASLMS's own servers: a PostgreSQL database and a document store. Nothing is kept in a public cloud service. |
| **Who can see it?** | Decided by the server for every request, by office and role (section 3.4). Each note and document has its own visibility. A case a person may not see does not appear at all. |
| **How do people sign in?** | Password plus a 6-digit code by e-mail at every sign-in. Lock-out after repeated failures. Passwords stored only as a one-way hash. |
| **When is a person signed out?** | After 30 minutes without their own activity (with a warning 2 minutes before) and at most 12 hours after the code sign-in. The server checks the session on every request and every token renewal; a 5-minute sweep ends lapsed sessions, and every session end is an audit row. |
| **Is every action recorded?** | Yes. Ownership decisions, file movements, notes, uploads, downloads of uploaded files, user and access changes, configuration changes, court searches, exports and sign-ins write audit rows that cannot be changed. |
| **Is every call to the court recorded?** | Yes: which API, when, the result, and the person whose action caused it. The record is kept even if the request fails. |
| **Are uploads checked?** | Type checked from content (PDF, Word, images), 20 MB limit, virus scan before anything is stored. The Excel sheet of Enter From a Sheet is virus-scanned, read in memory and never stored. |
| **Is anything deleted?** | No legal record is deleted. Documents can be archived. Corrections to notes are new notes. |
| **Backups?** | Every 6 hours (database and documents), with a weekly automatic restore test. |
| **Is any data sent to an AI?** | SourceTrace is not connected, so nothing goes to it. Since 28 October 2026 the Case Assistant can be answered by **a local model (Ollama) on the ASLMS host or a Government-controlled server**; no cloud AI is used and nothing leaves Government infrastructure. By default the model reads **court information only**. One case's internal records (saved notes, the file movement trail with remarks, pending actions, department documents; never drafts) are read only after the officer switches on "Include This Case's Internal Records" in that case's Assistant tab, only for that conversation, only what the officer may open on the case page, and the switch is audited. When SourceTrace is connected, only court orders and uploaded court filings may be sent to it: never notes, internal documents, attachments, file remarks or department uploads kept private (enforced in three places, including the database). Details in section 4.9. |
| **What do AI summaries and precedent notes read?** | Court information only: the court's case details and the parts of court orders as ASLMS read them. Never notes, file remarks, internal documents, department uploads or drafts. Both are written by the local model on Government servers, each sentence checked against the order it cites. A precedent note is seen only by the officer who asked for it; its issue's words are not written to the audit log. Similar Cases uses no model at all. |
| **Who can see the Assistant's conversations?** | Only the person who held them. Not the super admin, not the Auditor. Every question and answer is audited by length and fingerprint, never by text. Conversations are kept and not deleted. |
| **What do e-mails contain?** | Case numbers, dates and the kind of alert. Never note text or document names. |
| **Where are secrets kept?** | Only in the server's `.env` file. Never in the code, the database, the logs or the GitHub repository. |

---

## 6. Points worth a decision

These came out of reading the code for this document. Each one is how the system works **today**. None is a fault
against the plan, but some may not be what you want. Tell me which to change, and each becomes a backlog item with a
design for your approval.

**About claiming and recommendations**

1. **Done (changed on 22 Oct 2026, row 120; nightly order added in row 238).** **Claiming does not fetch fresh court data.** A claimed case is not refreshed sooner or more often than any other. (Since row 238 a claimed case is refreshed before unclaimed ones in each night's 7-day refresh.)
   *Option:* on claim, queue a full court record at once (request priority) when the case has none or it is more
   than a day old.
2. **Search does not fall back to the court automatically.** The person chooses "Search the court". *Option:* keep
   it as it is (deliberate calls), or search the court automatically when the local search finds nothing and the
   person holds the function.
3. **Done (changed on 22 Oct 2026, row 120).** **A court search answered from our database still counts** towards the person's 30 per hour, and is refused while
   NAPIX is switched off. *Option:* answer held cases even with NAPIX off, without counting them.
4. **Done (changed on 22 Oct 2026, row 120).** **The ASLMS search lists cases the person cannot open**, as public court summaries, unless "Only cases I can open"
   is ticked. *Option:* tick it by default.
5. **The unclaimed pool is State-wide.** Every department's head and admin can open every unclaimed case. *Option:*
   limit the pool to cases with some signal for the department, and let the central operator see everything.
6. **Done (changed on 22 Oct 2026, row 120).** **Other departments' recommendations stay open after a claim.** They can still claim and become watchers.
   *Option:* expire them on claim and tell those departments.
7. **Done (changed on 22 Oct 2026, row 120).** **Possible matches never raise an alert**, and a suggestion from another department arrives as a possible match,
   so the suggested department gets no alert. *Option:* alert on human suggestions always.

**About alerts and visibility**

8. **Done (changed on 23 Oct 2026, row 121).** **No alert when someone claims a case, adds a note or sets a stage**, and no separate "newly listed" alert (a
   listing appears as a hearing reminder up to 7 days ahead). *Option:* add a "new note on your case" alert, and a
   "listed for tomorrow" alert from the evening cause list.
9. **Done (changed on 23 Oct 2026, row 121).** **State-wide readers see private-to-office notes and file remarks** of every department. *Option:* hide
   private-to-office notes from State oversight and the central operator, and keep them for the Auditor.

**About court data**

10. **Done (changed on 24 Oct 2026).** Disposed cases are refreshed monthly for one year after disposal (a daily slice
    at 02:30).
11. **Done (changed on 24 Oct 2026).** A corrected cause list re-issued under the same list number is re-checked at
    18:30 (and at 06:30 for today's lists) and kept as a new version.
12. **Done (changed on 24 Oct 2026).** The call log is kept for 2 years (nightly purge at 03:45); the answers as
    received are kept forever.

**About roles**

13. **Done (changed on 23 Oct 2026, row 121).** **A department head cannot recall a file by default**; only the department admin can. *Option:* give recall to
    the head too.
14. **Only the super admin can create directorates and units.** *Option:* let the department admin create them
    inside the department.
15. **Done (changed on 23 Oct 2026, row 121).** **The Auditor has the Case Assistant by default.** *Option:* remove it from the Auditor.
16. **Done in part (changed on 28 October 2026, row 169).** Signing out, an idle sign-out and the 12-hour limit now end
    the session on the server, which is checked on every request, so a token of an ended session is refused at once.
    Two small remaining gaps, both accepted: a copied cookie can still work for about a minute after a browser idle
    sign-out (until the server's sweep or the next request ends the session), and signing in again within about the
    last minute after a browser idle sign-out records the old session as "replaced" rather than "idle".
17. **The Case Assistant's local model can read one case's internal records** once the officer switches them on
    (section 4.9). This varies the plan's "AI only through SourceTrace" until SourceTrace is connected. *Option:* keep
    the Assistant court-only (set `ASSISTANT_OLLAMA_INTERNAL_CHARS=0`, which sends no internal records), or switch the
    local model off (`ASSISTANT_MODE=off`).

**About cases entered by hand**

18. **A court order uploaded to a forum case is never sent to SourceTrace.** Uploaded orders go to SourceTrace (when it
    is connected) only once the case has the court's CNR, because SourceTrace keys a case's material by CNR; a
    Supreme Court or tribunal case never gets one. *Option:* send such orders without a CNR once the real
    connector's case key is known (backlog row 36).
19. **The reports have no Court and Forum filter yet.** Entered cases are counted in the reports with the rest.
    *Option:* the filter is backlog row 311.

**Technical gaps noted** (no decision needed; they go to the backlog as fixes):

- On a busy day the daily status batches can skip or repeat a few cases, because the batches are worked out when they
  run.
- Fixed on 24 Oct 2026: `aslms napix-probe-rate` now writes its calls to the call log, and job dates are IST dates.
- Fixed on 24 Oct 2026 (row 137): 15 or more simultaneous court searches could exhaust the API's database
  connections; searches now wait for a slot and the call records use their own pool (section 2.1).

---

## 7. Glossary

| Term | Meaning |
|---|---|
| **CNR** | Case Number Record: the court's unique 16-character identifier, for example `ASHC010012342025` |
| **Provisional case** | A case known only by its number, for example from a cause-list line, whose CNR the court has not yet confirmed |
| **Dossier / full court record** | The complete case data from NAPIX *Search by CNR*: parties, advocates, acts, hearings, orders and more |
| **Cause list** | The court's daily list of cases to be heard, per bench |
| **Recommendation** | The system's suggestion that a case belongs to a department, with a score |
| **Claim** | A department taking ownership of a case. Only a person can do this. |
| **Primary owner / watcher** | The department that owns the case, and other departments following it |
| **Assign** | Giving a claimed case to a responsible unit or a dealing officer inside the department (the code and API names still say "allot") |
| **Custody / the file** | Who currently holds the case file to act on it |
| **Membership** | A person's place in one office, with a designation and user type |
| **Function** | A single permission, such as "claim cases" or "search the court" |
| **NAPIX** | The official eCourts API gateway through which ASLMS reads High Court data |
| **SourceTrace** | The intended AI service for the Case Assistant. Not connected yet; until it is, the Assistant is answered by the local model (or runs in preview mode in development). |
| **Local model (Ollama)** | The model that answers Case Assistant questions until SourceTrace is connected. Served by Ollama on the ASLMS host or a Government-controlled server, reached over HTTP only through one part of the code; no cloud model. |
| **Include This Case's Internal Records** | The switch on a case's Assistant tab that lets the local model read that one case's saved notes, file movement trail, pending actions and department documents (never drafts) in that conversation only. Audited. |
| **Session** | One sign-in with the e-mailed code, ending after 30 minutes without the person's activity or 12 hours after sign-in, whichever comes first; kept and checked on the server. |
| **ASLMS reference** | The system's own number for a case, for example `ASLMS/GHC/CASE/2026/054584` (court code, year, running number). Not the CNR. |
| **Preview mode** | The Case Assistant's stand-in until SourceTrace is connected: PostgreSQL full-text search over stored court text, showing the matching pages as excerpts. No AI, no generated text. Development and test only; refused in production. |
| **Hourly allowance** | The number of NAPIX calls ASLMS may make per hour (about 1,000 High Court calls, and separately 1,000 District Court calls) |
| **Manual Entry** | A case entered by hand whose record the court has not confirmed. It has the full workflow; a typed CNR is never stored as the court's. |
| **Forum** | A court or tribunal NAPIX does not cover, such as the Supreme Court (`SCI`) or a tribunal, kept in the court list by the Super Administrator |
| **Establishment** | One District Court as NAPIX lists it, with its own code (for example `ASKM01`) |
| **Re-check** | ASLMS searching the court again for a case entered by hand: daily for 30 days, then weekly |
| **Court Record Found** | The notice that a court record may be a case entered by hand; the holder answers This Is Our Case or Not Our Case |
| **Case Chain** | The earlier and later stages of the same dispute, linked by officers |
