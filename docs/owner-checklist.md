# ASLMS: what is still waiting on the owner

Written 18 Dec 2026 from the open backlog rows, their design notes' Verification sections and the runbook
(`docs/operations.md`). Each item names its backlog row in brackets, so Claude can find the detail.

## How to use this list

- **Portal:** http://localhost:3000. Never use 127.0.0.1 for the portal: the sign-in refuses it.
- **Sign-ins you need:** the Super Administrator; a Department Administrator; a Department Officer of that department;
  a second officer (of another department, for item A12); a Department Head (for item A2). Each sign-in needs the
  e-mailed code.
- **Widths:** check at 375 px (phone) and 1280 px (laptop) unless the item names more. In Chrome or Edge press F12,
  then Ctrl+Shift+M for the device toolbar, and type the width at the top. Keep the default mobile device type.
- **Commands** are typed in Git Bash in the ASLMS folder (`D:\Dev Workspace\ASLMS`).
- **Every `docker compose up` must carry the court-data switch in front**, even for one service, or the portal's
  court searches are switched off. For example:
  `NAPIX_ENABLED=true docker compose up -d --no-build --no-deps --force-recreate api`
  Before any `up`, run `git branch --show-current`. If it does not say `main`, a build is in progress: ask Claude to
  do the recreate for you from a clean copy of `main`.
- **`.env`** is yours alone. Edit it in Notepad when an item says so; never paste it to Claude.
- **Real cases only.** Anything saved in these checks (a note, an entered case, an upload) stays for good: legal
  records are never deleted. Use real cases and real case numbers, never made-up ones.
- Tick a box when done and tell Claude (group E).

## A. Browser checks (newest first)

- [ ] **A1. Manual case entry (rows 297 and 298), about 20 min.** As a Department Officer, then as the Department
  Administrator.
  - Case Inbox → Enter a Case. Type a real High Court case your department already holds and press Check the Court
    Record: you see Court Record Found with the court's record beside What You Typed, then Confirm and Claim.
  - Enter a real case of a court ASLMS cannot check (for example the Supreme Court): it says ASLMS cannot check this
    court automatically; Save and Claim. The case shows in Case Inbox with the Manual Entry badge and an Entered by
    Hand card on the case page.
  - On that case: Edit Entry (give a reason), then Update After Hearing with a next date: the date appears in My
    Calendar. Upload a Court Order (the court's own order): its text is read, and the Assistant can cite it
    "Uploaded by …".
  - Linked Cases shows the Case Chain panel. Administration → Courts and Forums lists the courts and their case
    types; Missing Case Type? Ask for It opens a request.
  - As the Department Administrator: Case Inbox → Enter From a Sheet → Download Template. Fill in a few real cases
    from your register (up to 20), then Check a Sheet (no court calls), Check the Court Records, Apply Sheet. Each
    row becomes its own claimed case.
  - Problem if: a step shows an error, a figure is wrong, the badge or card is missing, or anything runs off the
    screen at 375 px.

- [ ] **A2. Insights page (rows 270 and 315), about 20 min.** Widths 375, 768, 1024 and 1280 px.
  - As the Super Administrator: open Insights (first under Oversight). Change the filters: the address bar keeps
    them, Back and Forward work. The charts are one column at 375 and 768 px, two at 1024 px. Export Excel and
    Export PDF download, and the PDF stops at 2,000 rows with a pointer to Excel.
  - Select By Department, Education, Claimed. Click Education's Overdue in Compliance: the Education chip stays and a
    Compliance chip is added. Click it again: only the Compliance chip goes.
  - Administration → Insights Groups (Subject Groups and Kinds of Case) and Department Mapping → Names in Cause
    Titles with its Unmapped Names panel: both load, search and save.
  - Copy the address of `/insights?kind=contempt` (State view). Sign in as a Department Head who has only the
    department view and open it: you see your department's view, a short note and Clear Filters, and no error.
    Clear Filters leaves the department view with no chip.
  - Problem if: an error page, a chip that disappears wrongly, a number that changes on a phone, a cut-off chart.

- [ ] **A3. General requests (row 288), about 20 min.** Widths 375, 768, 1024 and 1280 px; three sign-ins.
  - As a Department Officer: My Requests → Raise a Request (a New User request).
  - As the Department Administrator: Administration → General Requests shows it; Forward to Super Administrator with
    a remark.
  - As the Super Administrator: Send Back to Department Administrator with a remark.
  - As the Department Administrator: Mark Resolved with a remark.
  - As the officer: the request page shows every step with names, times and remarks; Close Request.
  - The Department Head's read-only view opens from its alert.
  - Problem if: a step is missing from the track, a count is wrong, or an action shows that you should not have.

- [ ] **A4. Filters and the API reference (rows 286 and 283), about 15 min.**
  - Click filters on Insights, the Case Inbox, Search and the Alerts list: a thin moving bar shows and the old
    content dims until the new data arrives (no blank flash). The Insights headline shows five figures, and Cases says
    what it counts.
  - Open `docs/api/ASLMS_API_Reference.html` in the browser and `docs/ASLMS_API_Reference.docx` in Word; read a few
    groups.
  - Problem if: the screen goes blank while loading, or the reference reads wrongly.

- [ ] **A5. Home page and sign-in (row 280), about 15 min.** Chrome or Edge, and Firefox; 375, 768, 1024 and 1280 px.
  Sign out first.
  - The first screen is the hero with the sign-in card only; there is no other Sign In. The pictures look like the
    Case Inbox and the Assistant and are marked Sample Data.
  - After the password the card turns to the code step without the page changing; Back returns. After the code the
    Dashboard fades in briefly.
  - Start Again, an expired code and the session-timeout reason all show in the card. "Forgot password?" goes to the
    reset page.
  - Windows Settings → Accessibility → Visual effects → Animation effects off: every change is instant and the emblem
    is still.
  - Problem if: the card is not in the first view on a laptop, or any wording is not what you want.

- [ ] **A6. Meaning search in the Assistant (row 279), about 15 min.** As the Super Administrator.
  - Data Collection → Overview shows the Research Index section with the model and the coverage. A login without
    the health screens does not see it.
  - Assistant → All Court Orders: open the filters, choose Judgment and Outcome Against the State (Read by Rule), ask
    "orders on regularisation of contractual teachers". The question shows its chips and every source is a judgment.
  - Pick an act from the list and ask. Clear All, then ask again with no filters.
  - Open a source from its marker: the passage is shaded on its page, and Open the Order opens the PDF at that page.
  - Ask a leading question (one that assumes a fact): the answer shows removed sentences or says why it was
    withheld.
  - Problem if: a source is not a judgment, the shaded passage is wrong, or the PDF opens on the wrong page.

- [ ] **A7. Data Collection gutter (row 187, step 2), about 15 min.** First ask Claude for the measuring snippet
  `layout-probe.js`. As the Super Administrator, at 375, 768, 1280 px and your own window width, open:
  `/data/overview` (Waiting Work opened, Month by Month scrolled to its end), `/data/automatic` (schedule and Search
  by Department Names in view), `/data/collect` (one request's items opened), `/data/problems`, `/system#calls`.
  On each, paste the snippet in the Console (F12 → Console; Chrome asks once to "allow pasting") and note the count
  it prints (or 0). Send Claude the table.

- [ ] **A8. Cause-title weight on screen (row 272, point 3), about 10 min.**
  - As the Super Administrator: Department Mapping → Scoring shows Named in Cause Title as the last weight (0.600)
    with its explanation; the history shows a dash for older versions.
  - As a Department Administrator: Case Claim → a possible match found by the cause title → Why This Is Suggested
    names the department and the cause title (or "Named in cause title: …").
  - Problem if: the weight is missing, or the reason is blank or names the wrong department.

- [ ] **A9. What the Order Says (rows 263 and 265), about 45 min.** Ask Claude for the order list first (the 20
  orders of the sample, ten orders with linked cases and five whose first page has no page number).
  - On case pages → Orders: an interim order shows the cleaned body with the next-date sentence marked; a registrar
    (Lawazima) order shows Registrar Order and Procedural; a judgment shows Outcome, Directions, Acts and Judgments
    Cited, and part links open the PDF on the right page; an off-template order shows its notice; a common order
    shows Common Order. An order with no reading says why (Not Read Yet, Text Could Not Be Read, and so on).
  - An officer without document viewing sees no reading.
  - Data Collection → Problems and Fixes → Data Gaps → Order Reading Checks loads, with no order text in it.
  - The sample of 20: compare each What the Order Says with its PDF.
  - For the ten linked-case orders and the five first-page orders run, for each order Claude names:
    `docker compose exec api aslms orders show <order>`; a linked case ends at its last advocates line, and a
    first-page paragraph says page 1.
  - Problem if: a wrong outcome, a wrong direction or a part in the wrong place (tell Claude; it is fixed in code,
    never by changing data).

- [ ] **A10. My Work in the Assistant (row 189), about 20 min.**
  - Run, for a real officer who has claimed cases:
    `docker compose exec api aslms assistant ask --user <an officer who has claimed cases> --my-work "how many cases were claimed by me?"`
    The count equals the rows with the Claimed by Me badge on that officer's Case Inbox → My Cases. Tell Claude
    whether it says `chosen_by model` or `keyword`.
  - In the portal, Assistant → My Work: "How many cases has my department claimed in the last 30 days?" (as a
    Department Administrator), "Which cases are waiting to be claimed?", "What needs my attention today?" each match
    the screen they name. Each answer shows the count first, rows with links and Open the Full List.
  - The case page's Assistant tab is about This Case only, with an Open the Assistant link. In My Cases, "how many
    cases were claimed by me?" suggests Ask in My Work.
  - Problem if: a count differs from the screen.

- [ ] **A11. Nightly refresh on screen (row 255, point 2), about 5 min.** Data Collection → Automatic Collection shows
  the 22:00 row with its sentence; System Health → Queue Worker shows both slots. Problem if: a slot is missing or the
  22:00 row shows a failure.

- [ ] **A12. Case journey, notes and uploads (row 56), about 30 min.** Needs the Department Administrator, an
  officer of a second department and a third officer.
  - On a claimed case, as the Department Administrator: the Journey and Stage tab shows the holder. Send Case to the
    second officer with a pending action, a due date and a remark: the card shows that officer.
  - As that officer: Notes says drafts; write a draft. Documents: upload a small PDF (listed); a text file renamed to
    .pdf is refused in words. Link it to the draft. Send Case on to the third officer: the draft becomes a note, and
    the case shows under Case Inbox → Sent by Me.
  - As the Department Administrator: the note shows with its attachment. Recall Case with a remark: the card shows
    you. Case Inbox → Department lists the case. Run `docker compose exec api aslms alerts run --events`; the third
    officer's bell count rises and Alerts lists the recall.
  - Set Stage: the stage shows on the card; Timeline shows sent, recalled, stage set and note added.
  - Problem if: a step fails, a remark or note shows to someone it should not, or the bell does not change.

## B. Switching on AI summaries and precedent notes

Do these in order. Each switch is one line in `.env` and one recreate; nothing else changes.

- [x] **B1. Switch on AI summaries (row 319, point 3), about 30 min.** Done 18 Dec 2026 (switched on at 14:23). First ask Claude to confirm that the case
  vectors are ready (row 319, point 1).
  - In `.env` set: `SUMMARIES_ENABLED=true`
  - Run: `NAPIX_ENABLED=true docker compose up -d --no-build --no-deps --force-recreate api ai-writer`
  - Confirm: Data Collection → Overview → AI Summaries shows On, with the Summary Writer seen within 2 minutes;
    System Health shows the Summary Writer check; within a quarter of an hour the written count grows; an unclaimed
    case's AI Summary tab moves from writing to the summary.
  - Read a few summaries against their orders before telling officers.

- [ ] **B2. Model checks before precedent notes (row 317), Claude with you, about 20 min.** Claude runs one test call
  of the local model on a masked order (does it return the structured answer) and writes the worked example for the
  guide. You only say "go".

- [ ] **B3. Precedent search check (row 317), about 15 min.** Run:
  `docker compose exec api aslms precedent-notes search "regularisation of contractual teachers" --explain`
  and the same for four issues of your choice (for example pension of provincialised teachers, recovery from
  salary, compassionate appointment, contempt for non-compliance). Each should list 12 orders, one per case, in
  under 5 s. Send Claude the output.

- [ ] **B4. Switch on precedent notes (rows 317 and 321), about 60 min.**
  - In `.env` set: `PRECEDENT_NOTES_ENABLED=true`
  - Run: `NAPIX_ENABLED=true docker compose up -d --no-build --no-deps --force-recreate api`
  - Confirm: Data Collection → Overview → Precedent Notes shows On, and
    `docker compose exec api aslms precedent-notes status` says the same.
  - Write five notes (one on "regularisation of contractual teachers" with the default Search Filters and 12 cases):
    Assistant → All Court Orders → Write a Precedent Note. Each shows the queue, the progress, then the note in about
    1.5 to 2.5 minutes. While one writes, an All Court Orders question still answers.
  - In one note: open every citation (the order's page with the passage shaded); a citation of another department's
    case opens the court-record view; Copy to Note into a real case's notes; Write Again keeps the old version
    readable and the history lists both.
  - Sign in as another officer: your notes are not listed, and the note's address says it is not one of yours.
  - Restart drill: while a note writes, run the recreate line above again. Within 2 minutes the version shows as cut
    short or failed, and Write Again writes a new version.
  - Read one or two notes against their orders before telling officers.

- [ ] **B5. To switch either off again.** Set `SUMMARIES_ENABLED=false` (or `PRECEDENT_NOTES_ENABLED=false`) in
  `.env` and run the same recreate line. Saved summaries and notes stay readable.

## C. Pre-pilot machine steps

- [ ] **C1. Load counts and the sample of 20 cases (row 85), about 45 min.** Run:
  `docker compose exec api aslms ops load-report --format md`
  `docker compose exec api aslms ops sample-cnrs --seed 20261018 --format md`
  Check each of the 20 cases by hand against the court's public case status and send Claude the outputs and your
  verdict, for the decisions log.

- [ ] **C2. Weekly copy of the backups (row 85), 15 min, then weekly.** Copy the whole backup folder (`BACKUP_DIR`
  in `.env`) to an encrypted external drive (BitLocker To Go) and keep it away from the machine. Check the backups
  first: `docker compose exec backup aslms ops backup-status`.

- [ ] **C3. Certificate for the office network (row 85, on the pilot machine), about 30 min.** Run (with the
  machine's network name and fixed address):
  `docker compose run --rm --no-deps -v ./infra/proxy/certs:/certs init aslms ops make-cert --host <name> --ip <address> --out /certs`
  On each pilot PC open `infra/proxy/certs/ca.crt` → Install Certificate → Local Machine → "Trusted Root
  Certification Authorities". Then move `ca.key` off the machine to safe storage.

- [ ] **C4. Virus test through the proxy (row 85, on the pilot machine), 10 min.** Ask Claude for the standard EICAR
  test file (harmless; Windows may quarantine it). Upload it on a case's Documents tab through `https://<host>/`: it
  must be refused as infected, and the refusal is in the Audit Log. Also run
  `docker compose exec api aslms documents scan-check` (it passes).

- [ ] **C5. Monitoring (row 87), about 20 min.**
  - Grafana at http://127.0.0.1:3001 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` from `.env`): the three
    dashboards "ASLMS overview", "PostgreSQL" and "Redis and Celery" show live figures.
  - Test alert: `docker compose stop clamav`; within about 10 minutes the ClamAVDown alert e-mail arrives; then
    `NAPIX_ENABLED=true docker compose up -d clamav`.
  - For the pilot, set `OPS_ALERT_EMAIL` (who gets alerts) and `SMTP_HOST` (the government mail relay) in `.env`.

- [ ] **C6. PgBouncer (row 89), about 10 min.**
  - `docker compose exec api psql -h pgbouncer -p 6432 -U aslms_readonly pgbouncer -c "SHOW POOLS"` (it asks for
    `ASLMS_READONLY_PASSWORD` from `.env`): `aslms_app` shows traffic.
  - `docker compose exec postgres psql -U aslms -d aslms -c "select usename, client_addr, state from pg_stat_activity where usename = 'aslms_app'"`:
    the connections come from pgbouncer.
  - http://127.0.0.1:9090/targets: the pgbouncer exporter is UP.

## D. Decisions

- [ ] **D1. Offices workbook (runbook section 24).** Put your filled workbook at
  `Claude outputs/ASLMS_Offices_From_State_Portal.xlsx`; Claude backs up and runs the dry run, and you approve its
  listing before anything is created.
- [ ] **D2. District Court scope.** Which kinds of District Court establishment ASLMS follows, and the government
  advocates' Bar Registration numbers it should search by.
- [ ] **D3. Majuli's court code.** The court system codes Majuli's CJM court `ASJR06` (Jorhat's prefix); confirm it is
  kept as a Majuli court under that code.
- [ ] **D4. PostgreSQL 16.16.** Whether to move the database from 16.15 to 16.16 (with a newer pgvector); it needs a
  database restart and a short downtime.
- [ ] **D5. Two optional additions for Similar Cases (row 319, point 4).** A passage view for a Find Cases Like This
  result, and case numbers kept with chosen cases (today a reloaded question says only "10 Chosen Cases").
- [ ] **D6. Next-date reader (row 263, point 3).** After the sample of 20 (A9): whether next dates are read from the
  cleaned order body instead of the whole text.
- [ ] **D7. Uploaded orders without a CNR (row 306, point 3).** Whether an uploaded order of a forum case (never a
  CNR) goes to SourceTrace; can wait until SourceTrace's documentation arrives.
- [ ] **D8. Lasting fix for the portal vanishing after a reboot (WinNAT).** In an administrator terminal:
  `netsh int ipv4 set dynamicport tcp start=49152 num=16384`
  `netsh int ipv6 set dynamicport tcp start=49152 num=16384`
  then reboot. Until then, if http://localhost:3000 answers nothing after a reboot, in an administrator terminal:
  `net stop winnat`, `net start winnat`, then `docker restart aslms-web-1`.

## E. How to report back

Tell Claude the item number and what you saw, for example "A5 passed" or "A9: order 7 shows the wrong outcome".
For a problem, a screenshot and the address in the browser help. Claude records the result in the backlog and the
decisions log; a problem becomes a new backlog row.

## Done

- [x] Precedent notes with notes still off (row 285, Verification 4): passed 18 Dec 2026.
- [x] AI Summary and Similar Cases with summaries still off (row 284, Verification 4; the owner's part of row 319, point 1): passed
  18 Dec 2026.
