# Design: General requests (raise, route, resolve, with a track the requester sees)

```
slug: general-requests
status: approved
author: architect
date: 2026-11-27
approved_by: owner on 2026-11-27
```

## Context
Backlog row 287 (owner, 27 Nov 2026). The owner's words, lightly tidied:

> "I would want general requests too. For the first level it will go to the department admin. If the department
> admin is unable to resolve then he can forward it to the super admin. Same way if some ticket is raised by the admin
> then it can go to the super admin directly. Also allow the super admin to forward the request back to the admin,
> otherwise the admin will every time forward the request to the super admin only. For example, a new user
> registration ticket raised by an existing user goes to the department admin, who can create the user. If the
> department admin forwards it to the super admin instead, the super admin should be able to send it back to the
> department admin with a remark. All these tickets are followed by a track, so the user who raised the ticket can
> see every update until it is resolved."

**Approval (owner, 27 Nov 2026).** All six open questions are answered as recommended, with one addition in the
owner's words: "if a request has not been resolved within 30 days then an alert is sent to the head of the
department notifying him of the issue. the ticket will not move but only an alert is sent to the HoD." The addition
is decision 27. Build order: next after row 283 `api-reference`, before row 252. Round 2 (the portal) is row 288
`general-requests-portal`.

**The rules this note designs.**
- Any signed-in officer can raise a general request.
- It goes first to the Department Administrator of the requester's department.
- The Department Administrator resolves it, or forwards it to the Super Administrator with a remark.
- A request raised by a Department Administrator goes straight to the Super Administrator.
- The Super Administrator resolves it, or sends it back to the Department Administrator with a required remark.
- Every step (raised, forwarded, sent back, remarks, resolved, closed) is on a track the requester sees in full.

**Plan.** The plan has no help desk or request queue for administrative matters. Its "requests between offices"
(§5, parawise comments with stages and due dates) were replaced by sending the file (custody-workflow, owner's
rule of 7 Oct 2026; the `requests` and `request_messages` tables were dropped in migration 0009). This row is an
**addition** to the plan at the owner's request, not a change to any rule of the plan. It touches no case data, no
NAPIX call and no AI.

**What exists.** The admin ticket mechanism of `user-memberships` (decisions 15 to 20 and 24; migration 0008):
- `admin_tickets` and `admin_ticket_documents`;
- the `admin_ticket` alert kind, the only case-less alert so far (`ck_alerts_case`);
- the documents kind `admin` (no case, group `internal`, private to the office, scanned before storage);
- the `ticket.*` audit actions;
- `services/tickets.py` with its `KINDS` handlers, and `api/routers/tickets.py` under `/admin/tickets`;
- the Tickets tab at `/admin/tickets` (`frontend/src/components/admin/Tickets.tsx`), behind `users.propose_head`
  (department admins) and the reserved `admin.tickets` (the Super Administrator).

It has one kind, `head_change`. That ticket is a proposal of an exact change. The system applies it on approval
after re-checking the world (`ticket_stale`). It is `open` → `approved` | `rejected` | `withdrawn`, and final once
decided (trigger). The person the change names does not see it.

**What the office model gives.**
- Offices form a tree: the State root (`GOA`), then departments (`department`, `central`, `advocate_general`
  kinds), then directorates and the office kinds of row 257 under a department.
- `access.department_of(office)` gives a membership's department, or None at the State root.
- There is one Department Administrator (`dept_admin` membership) per department and one Super Administrator
  (decisions 13 and 14 of `user-memberships`).
- A department may have no administrator (a department imported with No Head Yet, or one whose admin left).
- A login with No Office Yet signs in and sees nothing until it is given an office (row 176).

**What this does not cover.**
- Changing anything for the requester. A handler does the work on the existing screens (New User, Access, the
  case page) with the existing functions and audit, then marks the request resolved.
- Head changes. They stay admin tickets exactly as built.
- Service levels, automatic escalation and SMS (open question 6). The one exception is the owner's 30-day alert to the Head of Department, which moves nothing (decision 27).
- Requests to anyone other than the two administrator levels.

## Decisions

### A. Shape

1. **General requests sit beside admin tickets in tables of their own, and share all the machinery.** New tables
   `general_requests`, `general_request_steps` (the track) and `general_request_documents`. They reuse:
   - reference numbers (a new record type `GRQ`);
   - the documents service and the `admin` document kind (decision 16);
   - the alert machinery, through a second case-less alert kind (decision 18);
   - the audit writer;
   - the reserved-function pattern (decision 21);
   - the Administration hub (decision 25).

   **Alternative, rejected:** extend `admin_tickets` with a kind `general`. Five reasons:
   - (a) Its states, open → approved | rejected | withdrawn, have no levels, no send-back, no resolve and no
     reopen. Adding them would change `ticket_status`, `ck_admin_tickets_decided` and the frozen-row trigger for
     `head_change` as well.
   - (b) A ticket kind is a handler that validates and applies an exact proposal (`validate` / `check` / `apply`).
     A general request is never applied by the system: a person acts elsewhere.
   - (c) A ticket keeps two remark columns, not a track. The owner asked for a full track.
   - (d) A ticket is seen only by the two administrator levels. A general request is always seen by its requester,
     who may be any officer.
   - (e) A built, approved mechanism would be reworked with no gain for head changes.

   **Alternative, rejected:** one new generic table that later absorbs head changes. That rewrites working code
   without need. It can be revisited if the owner ever wants head changes on the same track.

2. **Words.** In the portal and in e-mails the record is a "General Request", or a "Request" where the context is
   clear. "Ticket" stays the word for head changes. The parts are:
   - the **track**, the owner's word: every step in order;
   - the **remark**, the text on a step;
   - the levels **Department Administrator** and **Super Administrator**.

   Labels are in Title Case through the label helper. Words are plain, with no eOffice vocabulary (the wording
   guards of both suites cover the new strings). The table and function names avoid the dropped `requests`
   tables and the retired `REQ` record type: retired codes keep their old meaning (`schema.md`, code sets).

### B. Who raises and where it goes

3. **Anyone signed in may raise a request; no function is needed.** A login with No Office Yet has no membership,
   so it could not hold a function, and the owner said any user. Raising and reading one's own requests are open
   to every signed-in login (`x-aslms-access: signed-in`).
   - The one exception is the Super Administrator. There is no level above them, so `POST /requests` answers 409
     `no_higher_level` and the portal does not offer it.
   - Against flooding, a login may hold at most **20 open requests** (409 `too_many_open`, constant
     `MAX_OPEN_PER_LOGIN`).
   - **Alternative, rejected:** a function `requests.raise` on for every type. It cannot reach No Office Yet logins,
     and it adds a switch nobody asked for.

4. **The request belongs to the office it is raised from.** A requester with one active membership raises from it.
   A requester with several chooses one (`membership_id`, required when there is more than one: 400
   `membership_required`; a membership not their own or not active: 400 `bad_membership`). The request records:
   - the membership, and its department (`department_of` the membership's office, or NULL);
   - the requester's actor snapshot at that moment.

   If the requester later leaves that office, the request stays where it is. They still see it on My Requests,
   because it is theirs by login.

5. **Routing at the moment of raising.** A **department handler** is an active login with an active membership in
   the department's subtree that holds `requests.handle` (decision 21). By default that is only the Department
   Administrator.

   | Requester (acting membership) | First level | Track shows |
   |---|---|---|
   | An officer of a department (`dept_officer`, `dept_head`, `standing_counsel` and so on) at the department office | The department's handlers | Raised, to the Department Administrator |
   | A directorate officer, or an officer of any office under a department | The handlers of the parent department (there is no directorate administrator) | Raised, to the Department Administrator of the department |
   | The Department Administrator, or anyone holding `requests.handle` in that department | **The Super Administrator, directly** (owner's rule) | Raised, to the Super Administrator, "raised by the department's administrator" |
   | A State-level officer (a membership at the State root or outside any department: `state_oversight`, `auditor`, `central_operator`) | The Super Administrator | Raised, to the Super Administrator, "no department" |
   | A login with No Office Yet (open question 4) | The Super Administrator | Raised, to the Super Administrator, "no office yet" |
   | An officer of a department with **no active handler** (no administrator yet, or the administrator's login is off) | The Super Administrator | Raised, then a system step **Routed**: "This department has no Department Administrator, so the request went to the Super Administrator." |
   | The Super Administrator | Not offered (409 `no_higher_level`) | |

   The request keeps its department in every row except the last three kinds of requester, which have none. So the
   Super Administrator can still send back a request whose department later gets an administrator.

6. **No request moves without a person's step**, apart from the routing in decision 5 and the reopen routing in
   decision 11. There is no automatic escalation by age and no reminder to the handlers (open question 6, answered
   as recommended). Ageing is shown instead (decision 22). **Amended by the owner's addition (decision 27):** a
   request still open 30 days after it was raised (or reopened) sends one alert to the department's Head of
   Department. The request still does not move, and the handlers get no reminder.

### C. States and steps

7. **States** (Postgres enum `general_request_status`, with the level in `general_request_level`):

   | status | level | shown as | who acts |
   |---|---|---|---|
   | `open` | `department` | With Department Administrator | the department's handlers; the requester (remark, withdraw) |
   | `open` | `state` | With Super Administrator | the Super Administrator; the requester (remark, withdraw) |
   | `resolved` | the level that resolved it | Resolved: Done, or Resolved: Not Possible | the requester (close, reopen within 14 days) |
   | `closed` | unchanged | Closed | nobody (final) |
   | `withdrawn` | unchanged | Withdrawn | nobody (final) |

   "Sent back" is a step, not a state: after a send-back the request is open at the department level again. That
   keeps one meaning per state, and the track says how it got there.

8. **Steps and transitions.** Each step is one row of the track (`general_request_steps`, append-only). Each action
   carries `expected_seq`, the last step number the caller saw. A different number answers 409 `request_changed`
   with the current request, so two handlers never act on a stale view. The request row is locked `FOR UPDATE`.
   The comparison ignores `head_alerted` steps (decision 27), which change nothing, so the daily job never makes a
   person's open form stale. The detail response gives the number to send as `expected_seq`.

   | step | from → to | by | remark | attachments |
   |---|---|---|---|---|
   | `raised` | (new) → open at the level of decision 5 | requester | the description is on the request; step remark empty | yes, with the request |
   | `routed` | department → state (at raise or reopen, no handler) | system | fixed text | no |
   | `forwarded` | open/department → open/state | a department handler | **required** (3 to 2,000 characters: why the department cannot resolve it) | yes |
   | `sent_back` | open/state → open/department | the Super Administrator | **required** (the owner's "citing a remark") | yes |
   | `taken` | open/department → open/state, only while the department has no active handler | the Super Administrator | required | no |
   | `remark` | no change | the requester, or a handler of the current level | required | yes |
   | `resolved` | open → resolved, outcome `done` or `not_possible` | a handler of the current level | **required** (what was done, or why not) | yes |
   | `reopened` | resolved → open at the level that resolved it (decision 11) | requester, within 14 days of resolution | required | yes |
   | `closed` | resolved → closed | requester | optional | no |
   | `auto_closed` | resolved → closed, 14 days after resolution | system (decision 23) | fixed text | no |
   | `withdrawn` | open → withdrawn | requester | optional | no |
   | `head_alerted` | no change; the request stays where it is | system (decision 27) | fixed text: "Open for 30 days: the Head of Department has been alerted." | no |

   Every other combination is refused with 409 `bad_transition`, naming the current status and level. Examples:
   - forwarding a request already with the Super Administrator;
   - sending back a request with no department: 409 `no_department`;
   - sending back to a department with no active handler: 409 `no_department_handler`;
   - a handler of the other level acting: 403.

9. **The owner's example, step by step.** An officer of the Home Department raises a New User request. The Home
   Department Administrator forwards it with "Please create this user". The Super Administrator sends it back with
   "You can create users of your department yourself: Administration, Users, New User". The Department
   Administrator creates the login on the existing New User screen (audited as `user.created` today), then marks
   the request Resolved: Done with "Login created; a welcome e-mail has gone to the officer". The officer sees all
   four steps with names, designations, times and remarks, and closes the request.
   - Ping-pong is possible (forward again after a send-back), but every forward needs a remark.
   - The queue shows how many times a request was sent back (`send_back_count`), so a pattern is visible.

10. **The Super Administrator reads every request but acts only at the State level.** The one exception is
    **Take to State Level** for a request waiting in a department with no active handler, so a request is never
    stranded when an administrator leaves.
    - **Alternative, rejected:** let the Super Administrator resolve any department-level request at any time. That
      is the opposite of the owner's aim, which is that departments do their own first-level work.

11. **Reopen and close (open question 3).** After a resolution the requester may:
    - **Close** at once (optional remark); or
    - **Reopen** within **14 days** (`GENERAL_REQUEST_REOPEN_DAYS`, default 14) with a required remark. The request
      goes back to the level that resolved it. If that level was the department and the department now has no
      active handler, a `routed` step sends it to the Super Administrator.

    A resolved request that is neither closed nor reopened closes itself after 14 days (decision 23). Closed and
    withdrawn are final: a trigger refuses any update of such a row. A new request may say "see
    ASLMS/HOME/GRQ/2026/000012"; the reference is text and is not linked.

12. **Withdraw.** The requester may withdraw while the request is open, with an optional remark. The queue alert is
    closed (decision 18). Nothing is deleted.

### D. What a request holds

13. **Kinds (open question 1).** A reference table `ref_general_request_kind`, so labels can change without a
    release (DB_STANDARD §7). Starting list (approved by the owner, 27 Nov 2026):

    | code | label | extra fields |
    |---|---|---|
    | `new_user` | New User | optional: full name, e-mail, mobile, office, designation (the person to be added) |
    | `access_change` | Change to My Access | none (the description says what) |
    | `case_data` | Correct Case Data | an optional linked case (decision 15) |
    | `portal_problem` | Problem With the Portal | none |
    | `other` | Other | none |

    Kinds route alike; a kind only shapes the form and the queue filter. More kinds later are a seed row and their
    extra fields (if any) in the kind's schema. No table change.

14. **Text.** Every request has:
    - a **subject**, 5 to 150 characters;
    - a **description**, 10 to 4,000 characters;
    - the extra fields, held in `details` jsonb and validated by the kind's Pydantic schema (unknown keys refused).

    For `new_user`:
    - the e-mail is checked for form only;
    - the office is an existing active office code;
    - the designation is an active designation id;
    - nothing is created from these fields.

    In the portal round, a handler who holds `users.create` gets **Open New User Form** on the request. It opens the
    existing form filled from these fields, and the creation stays the existing audited service. This is not an
    automatic action: the handler still marks the request resolved. No identifier is made up: an empty field stays
    empty.

15. **A linked case (`case_data` only).** The requester may link one case that they may open (`case_visible` at
    raise; otherwise 400 `bad_case`). Each reader gets the case by their own visibility:
    - a reader who may open it sees the case number, title and a link;
    - anyone else sees "A Linked Case You Cannot Open", and no number.

    The case is never changed by the request. Corrections of court data stay with the court refresh and the existing
    correction actions (for example Report Wrong Next Date).

16. **Attachments.** These follow the upload rules exactly, through the documents service as for head-change orders
    (`user-memberships` decision 20):
    - kind `admin`, a new `ref_doc_type` `request_attachment` ("Supporting Document", group `internal`);
    - no case, private to the office;
    - permitted types by content (PDF, Word, images);
    - `UPLOAD_MAX_BYTES` (20 MB) per file;
    - a ClamAV scan before storage;
    - at most 5 files per step and 20 per request (409 `too_many_files`);
    - the same file twice on one request answers 409 `duplicate`.

    One refused file refuses the whole step: nothing is written, and the refusal is audited as uploads are today.
    - Each file is linked to its request and the step it came with (`general_request_documents`).
    - The `DOC` number is allocated on the uploader's acting office, or on `GOA` for a login with No Office Yet.
    - Group `internal`, so SourceTrace ingestion is `not_applicable` by the existing CHECK. The Case Assistant and the
      case documents search never read these files (`document_case_condition` needs a case).
    - Downloads go only through the request (`GET /requests/{ref}/attachments/{doc}/file`, with the request's
      visibility) and are audited (`document.downloaded`).
    - Files are never deleted or archived. A wrong file is answered by a remark on the track.
    - **Alternative, rejected:** archiving by the uploader, as head-change tickets allow. It adds a state the
      owner did not ask for, and the track should show what was sent.

17. **Remarks the requester sees (open question 2, approved as recommended).** **Every step and every remark is visible to the
    requester**, including the remarks the two administrators write to each other, as the owner said ("see the full
    update"). There are no internal notes. The forms say so under the remark box: "The person who raised this
    request will see this remark."
    - **Alternative:** a handler-only note beside each step. It would hide exactly the forward and send-back reasons
      the owner wants the requester to see.

### E. Alerts and e-mail

18. **One new case-less alert kind, `general_request`** ("General Request", default severity `normal`,
    sort after `admin_ticket`). `ck_alerts_case` becomes `(case_id IS NULL) = (kind IN ('admin_ticket',
    'general_request'))`, and `alerts.raise_alert` accepts both case-less kinds. Raised in the request's own
    transaction (no event scan):
    - **queue** alert, key `general_request:<id>:queue:<seq>`:
      - raised for the handlers of the level the request has just entered, on `raised`, `routed`, `forwarded`,
        `sent_back`, `taken` and `reopened`;
      - the recipients are the department's handlers (office = the department), or the Super Administrator
        (office = the State root);
      - closed `done` when the request leaves that queue (forward, send back, take, resolve, withdraw).
    - **update** alert to the requester, key `general_request:<id>:update:<seq>`:
      - raised on `forwarded`, `sent_back`, `taken`, a handler's `remark`, `resolved` and `routed`;
      - the requester's earlier open update alert for the same request is closed `done`, so they hold one current
        update per request.
    - **reply** alert, key `general_request:<id>:remark:<seq>`, to the current level's handlers when the requester
      adds a remark.
    - **head** alert, key `general_request:<id>:head:<period seq>`, to the department's Head of Department when the
      request has been open 30 days (decision 27). It is closed `done` when the request is resolved or withdrawn.
    - `closed`, `auto_closed` and `withdrawn` raise no new alert; they close the open ones.

    A case-less alert is visible only to its recipients (as `admin_ticket`). `data` holds `request_id`,
    `request_ref`, `kind`, `kind_label`, `step`, `level`, `department_code`, `actor_name` and `actor_designation`,
    **never** the subject, description, remarks or files. The in-app alert links to the request.

19. **E-mail follows each recipient's own preferences**, as every alert does (immediate, or in the daily digest;
    none for `critical_only` people, since the kind is `normal`). The mail names the reference number, the kind,
    the step, who took it and the portal link (`/requests/<ref>`), never the text. This is the precedent of
    tickets ("never the payload") and notes ("never the note text"): request text may hold personal details and
    stays behind the sign-in. A new formatter in `alert_rules.py` beside the ticket one.

### F. Who sees what

20. **Visibility in SQL** (`general_requests.visible_condition(session, user)`, applied to every list, count, detail
    and download):
    - the requester (`requested_by_user_id` = the caller): their own requests, in full, whatever their memberships
      now;
    - a holder of `requests.handle`: every request of the departments where an active membership of theirs holds it,
      at either level and in every state (the department admin keeps seeing what they forwarded);
    - a holder of `admin.requests` (the Super Administrator): every request;
    - **the Head of Department, for the requests they were alerted about (decision 27), and only those**: read-only
      sight of that request's page, track and files, while they still hold that department's head membership.

    Anyone else gets 404, including the department head for any request they were not alerted about (open question
    5), State oversight and the Auditor. The Auditor sees the `general_request.*` rows in the audit log, as for every
    action.

21. **Functions.**
    - **`requests.handle`** ("Handle General Requests", module `requests`, whose old functions are retired):
      - read, remark on, forward and resolve the requests of the departments where the acting membership holds it;
      - default: enabled for `dept_admin` only;
      - grantable by the Department Administrator to officers of their own department under the delegation rule
        (for a deputy, for example);
      - a State-wide membership holding it has no department queue, so it does nothing there.
    - **`admin.requests`** ("General Requests at the State Level", module `admin`):
      - read every request, and remark, send back, take and resolve at the State level;
      - **reserved** like `admin.tickets` and `admin.insights_groups` (enabled for no type, refused by the matrix
        editor and the override service with 400 `reserved_function`, held by the Super Administrator);
      - the actions also require the caller's acting membership to be the Super Administrator's.
    - **Alternative, rejected:** reuse `admin.tickets` for the State level. It is one reserved function fewer, but
      the API reference (row 283) would name a ticket function on request endpoints, and the two queues are
      separate screens.

### G. Jobs, ageing and screens

22. **Ageing.** Each request keeps two times:
    - `waiting_since`: when it entered its current queue;
    - `created_at`: when it was raised.

    Lists show "Waiting 4 Days" and "Raised 12 Nov 2026". Counts for each queue are: waiting, waiting more than 3
    days, waiting more than 7 days, by kind, and (for the Super Administrator) by department. The 3-day and 7-day
    marks are fixed constants of the counts, with no alert attached (open question 6). The only alert based on age is the 30-day head alert of decision 27.

23. **One daily job** `general-requests-daily` at 05:20 IST (no clash with the night jobs). It first closes resolved
    requests older than `GENERAL_REQUEST_REOPEN_DAYS`, then sends the 30-day head alerts (decision 27). For the
    auto-close:
    - one `auto_closed` step per request, with the system actor;
    - audited as `general_request.auto_closed`;
    - batches of 500;
    - idempotent.

    `aslms general-requests close-resolved [--dry-run]` and `aslms general-requests head-alerts [--dry-run]` run the
    same code by hand. Both day counts are settings in `core/config.py`, like `CAUSELIST_CATCHUP_DAYS`:
    `GENERAL_REQUEST_REOPEN_DAYS` (default 14, 1 to 90) and `GENERAL_REQUEST_HEAD_ALERT_DAYS` (default 30, 1 to
    365).

24. **Audit.** One row for every step, in the same transaction:
    - actions `general_request.raised`, `.routed`, `.forwarded`, `.sent_back`, `.taken`, `.remark_added`,
      `.resolved`, `.reopened`, `.closed`, `.auto_closed`, `.withdrawn` and `.head_alerted` (decision 27; system
      actor);
    - entity `general_request` with the reference number;
    - `after`: step seq, kind, from and to level, status, outcome, the remark and the document references.

    Attachments are part of their step's row. Downloads write `document.downloaded`. Every refusal of an upload is
    audited as today. The codes go into the backend registry `domain/audit_actions.py` (`AUDIT_ACTIONS`, exported to
    `frontend/src/lib/enumCodes.json`). Their Title Case names (`T.audit.actionNames`) and the group label "General
    Requests" (`T.audit.groups`) go in during the backend round, so the audit-name guard stays green.

25. **Screens (portal round).**
    - **My Requests** (`/requests`) is a sidebar entry for every signed-in login except the Super Administrator,
      with a count of the requester's resolved requests that wait for Close or Reopen. It has:
      - tabs Open, Resolved and All;
      - Raise a Request (a dialog with the kind, subject, description, the kind's fields, the office when the
        requester has several, files, and a line saying where it will go, from `GET /requests/routing`);
      - each row with its status in words, its level, the waiting time and the last step.
    - **The request page** (`/requests/[ref]`), shared by requester and handlers. It shows:
      - a summary;
      - the **track** as a vertical timeline: step, who (name, designation, office), when (IST), remark and files;
      - the actions the server allows this caller (`actions` in the response).

      Action buttons (each a dialog on the Action dialog template, with the remark notice of decision 17): Add
      Remark, Forward to Super Administrator, Send Back to Department Administrator, Take to State Level, Mark
      Resolved, Reopen, Close Request, Withdraw.
    - **Administration → General Requests** (`/admin/requests`), a new tab beside Tickets, for `requests.handle` or
      `admin.requests`:
      - tabs Waiting With Me, Forwarded by Us (department) or With Departments (Super Administrator), and Resolved
        and Closed;
      - Filter Layout B with kind, department, status and waiting time;
      - ageing and send-back counts;
      - a count badge on the tab.
    - The Tickets tab is unchanged. The dashboard's administrator block gains a General Requests line. The Alerts
      list links a `general_request` alert to its request.
    - **The head's read-only view** (decision 27): the head alert opens the same request page, with the track and
      files and no action buttons. The page shows a line "You Were Alerted Because This Request Has Been Open For 30
      Days." The head has no list of the department's requests.

### H. Rounds

26. **Two rounds, as rows 258 and 259 were.** The work is about the size of the ticket part of `user-memberships`
    plus a screen set:
    - **Round 1, this row 287 `general-requests`**: the migration, the service, the API, the alerts and e-mails,
      the job and the CLI, the audit names in the registry, and the tests. Backend only.
    - **Round 2, row 288 `general-requests-portal`** (added at approval): decision 25 with the head's read-only view,
      the uicheck states at 375, 768, 1024 and 1280 px, and the owner's browser check.

    Estimate:
    - round 1 is about 1,300 lines of service, router and schemas, a 250-line migration and about 1,200 lines of
      tests;
    - round 2 is about 1,500 lines of screens and their tests.

    Round 1 is useful alone: the API is complete and the CLI can show queues. Nobody can raise a request without
    round 2, so they ship close together.

### I. The 30-day alert to the Head of Department (owner's addition, 27 Nov 2026)

27. **A request open 30 days alerts the Head of Department, once; it does not move.** The owner's words: "if a
    request has not been resolved within 30 days then an alert is sent to the head of the department notifying him
    of the issue. the ticket will not move but only an alert is sent to the HoD."

    **The rule.** A request of a department is still `open` (not resolved, closed or withdrawn)
    `GENERAL_REQUEST_HEAD_ALERT_DAYS` (default 30) days after it was raised. It then sends one `general_request`
    alert to that department's Head of Department: the active `dept_head` membership of the department
    (`memberships.head_of`), whose login is active. The alert is in-app, and by e-mail under the head's own
    preferences (decision 19). It never carries the request's subject, description, remarks or files. **Nothing else
    changes:**
    - the status, level, `waiting_since` and queue stay as they were;
    - the handlers get no reminder;
    - the request gets no new alert other than the head's.

    The requester is not alerted, but sees the step on the track like every step (decision 17).

    **Choices made by the main session within the owner's rule (the owner can correct any of them at review):**
    - (a) **Once per open period.**
      - The count starts at Raised. If the request is resolved and then reopened, a new count of 30 days starts at
        the reopen, and that period can alert once more.
      - Within one open period the alert is never repeated. Forwarding or sending back does not restart the count.
      - The request keeps `period_started_at` (the raise or the latest reopen) and `head_alerted_at` (cleared on
        reopen). The alert's dedupe key carries the seq of the step that opened the period, so a rerun can never
        send a second alert.
    - (b) **What the head gets.**
      - The alert names the reference number, the kind, the requester (name and designation), the level it waits at
        ("With Department Administrator" or "With Super Administrator") and the days open.
      - It gives the head **read-only sight of that one request**: its page, its track and its files (downloads
        audited as `document.downloaded`), with `actions` empty. Every action answers 403 `forbidden`.
      - This is an exception to decision 20 and open question 5, limited to requests the head was alerted about. It
        is enforced in SQL through `general_request_head_alerts`, and only while the caller still holds that
        department's head membership. A new head does not inherit the old head's sight. A head who is also the
        requester sees the request as its requester anyway.
    - (c) **When no alert is sent.** These cases are counted in the job's counters and written to its log:
      - a request with no department (a State-level officer, a login with No Office Yet), counter `no_department`;
      - a department with no head, or whose head's login is off, counter `no_head`;
      - a request raised by the head themselves, counter `requester_is_head`.

      If a head is named later while the request is still open in the same period, the next daily run alerts the
      new head. That is still one alert for the period, and still not a repeat.
    - (d) **How it runs.**
      - It is part of the existing daily job at 05:20 IST (decision 23), after the auto-close.
      - It reads candidates through the partial index on `period_started_at` WHERE `status = 'open' AND
        head_alerted_at IS NULL`, and works in batches of 500, each request in its own transaction under `FOR
        UPDATE`. It is idempotent.
      - For each request it writes: the `head_alerted` step (system actor, fixed text, visible to the requester),
        one `general_request_head_alerts` row (the head's login and membership), the alert, and an audit row
        `general_request.head_alerted` (system actor; `after`: step seq, head membership, days open).
      - The run's counters (`alerted`, `no_department`, `no_head`, `requester_is_head`, `failed`) are kept on its
        `job_runs` row.
      - The day count is the setting `GENERAL_REQUEST_HEAD_ALERT_DAYS`, following the settings pattern of
        `core/config.py`.

    **Alternative, rejected:** an alert every 30 days while the request stays open. The owner asked for "an alert",
    and choice (a) gives one per open period. A repeating alert can be added later as a setting if the owner wants
    one.

## Data

Migration **0045 `general_requests`**, a new migration: 0001 to 0042 are applied and untouched. Rows 252 and 253 hold
0043 and 0044 in their approved designs. If this row is built before them, or another branch takes 0045 first, the
number is the next free one when it is built, and its `down_revision` is the head at that time.

Paragraphs for `docs/schema/schema.md` (a new section "General requests (design `general-requests`, migration
0045)"):

> | `ref_general_request_kind` (reference) | code (PK), label, description, sort_order, is_active, created_at, updated_at | Seeded from `GeneralRequestKind`: `new_user` ("New User"), `access_change` ("Change to My Access"), `case_data` ("Correct Case Data"), `portal_problem` ("Problem With the Portal"), `other` ("Other"). Written by the migration (through `migration_audit`) and `aslms seed`. |
>
> | `general_requests` (transaction) | id (uuid v7 PK), ref_no (varchar 40, unique, `ASLMS/<department code>/GRQ/<yyyy>/<nnnnnn>`, `GOA` when there is no department), kind (varchar 40 → `ref_general_request_kind` RESTRICT), subject (varchar 150 NOT NULL), description (text NOT NULL, ≤ 4,000), details (jsonb NULL; the kind's extra fields), case_id (→ cases RESTRICT, NULL; only for `case_data`), status (`general_request_status`: `open` / `resolved` / `closed` / `withdrawn`), level (`general_request_level`: `department` / `state`; where it is, or was when resolved), department_id (→ offices RESTRICT, NULL for a State-level requester or a login with No Office Yet), requested_by_user_id (→ users RESTRICT), requested_by_membership_id (→ user_memberships RESTRICT, NULL for No Office Yet), actor snapshot of the requester (actor_user_id, actor_name, actor_designation, actor_office_code), last_seq (int NOT NULL, the track's last step number), waiting_since (timestamptz NOT NULL), send_back_count (smallint NOT NULL DEFAULT 0), reopen_count (smallint NOT NULL DEFAULT 0), period_started_at (timestamptz NOT NULL; the raise, or the latest reopen: the start of the 30-day count, decision 27), head_alerted_at (timestamptz NULL; set when the head was alerted in the current period, cleared on reopen), outcome (`general_request_outcome`: `done` / `not_possible`, NULL), resolved_at, resolved_by_user_id (→ users SET NULL), closed_at, withdrawn_at, created_at, updated_at | CHECKs `ck_general_requests_level_dept` (level <> 'department' OR department_id IS NOT NULL), `ck_general_requests_outcome` ((outcome IS NOT NULL) = (status IN ('resolved','closed'))), `ck_general_requests_resolved_at` ((resolved_at IS NOT NULL) = (status IN ('resolved','closed'))), `ck_general_requests_closed` ((status = 'closed') = (closed_at IS NOT NULL)), `ck_general_requests_withdrawn` ((status = 'withdrawn') = (withdrawn_at IS NOT NULL)), `ck_general_requests_case_kind` (case_id IS NULL OR kind = 'case_data'), `ck_general_requests_subject` (char_length(subject) BETWEEN 5 AND 150), `ck_general_requests_description` (char_length(description) BETWEEN 10 AND 4000). Indexes `ix_general_requests_queue` (status, level, department_id, waiting_since), `ix_general_requests_requester` (requested_by_user_id, created_at DESC), partial `ix_general_requests_resolved` (resolved_at) WHERE status = 'resolved', partial `ix_general_requests_head_due` (period_started_at) WHERE status = 'open' AND head_alerted_at IS NULL. Trigger `set_updated_at`; trigger `general_requests_final_frozen` refuses UPDATE of a row whose old status is `closed` or `withdrawn`. Never deleted (no DELETE for `aslms_app`). Written only by `services/general_requests.py`. A reopen sets status `open`, clears outcome, resolved_at and head_alerted_at, and sets period_started_at; the earlier resolution stays on the track. |
>
> | `general_request_steps` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), seq (int NOT NULL), kind (`general_request_step_kind`: `raised` / `routed` / `forwarded` / `sent_back` / `taken` / `remark` / `resolved` / `reopened` / `closed` / `auto_closed` / `withdrawn` / `head_alerted`), from_level, to_level (`general_request_level`, NULL when the step does not move the request), status_after (`general_request_status`), outcome (`general_request_outcome`, NULL except on `resolved`), remark (text NULL, ≤ 2,000), acting_membership_id (→ user_memberships RESTRICT, NULL for the system or a login with No Office Yet), actor snapshot (actor_user_id NULL for system steps), created_at | Unique `uq_general_request_steps_seq` (request_id, seq). CHECKs `ck_general_request_steps_remark` (kind NOT IN ('forwarded','sent_back','taken','remark','resolved','reopened') OR char_length(remark) BETWEEN 3 AND 2000), `ck_general_request_steps_outcome` ((kind = 'resolved') = (outcome IS NOT NULL)), `ck_general_request_steps_system` (kind NOT IN ('routed','auto_closed','head_alerted') OR actor_user_id IS NULL). In `APPEND_ONLY_TABLES` (trigger `aslms_forbid_change`). The track: never edited, never deleted. |
>
> | `general_request_head_alerts` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), step_id (→ general_request_steps RESTRICT; the `head_alerted` step), period_seq (int NOT NULL; the seq of the step that opened the period), head_user_id (→ users RESTRICT), head_membership_id (→ user_memberships RESTRICT), alert_id (→ alerts RESTRICT), created_at | Unique `uq_general_request_head_alerts_period` (request_id, period_seq). Index (head_user_id, request_id) for the sight check of decision 27 (b). In `APPEND_ONLY_TABLES`. Written only by the daily job's head-alert step (design `general-requests`, decision 27). |
>
> | `general_request_documents` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), step_id (→ general_request_steps RESTRICT), document_id (→ documents RESTRICT), actor snapshot, created_at | Unique (request_id, document_id). The document is kind `admin`, type `request_attachment`. In `APPEND_ONLY_TABLES`. |

Changes to existing rows:
- **`ref_record_type`** gains `GRQ` ("General request"). The DB_STANDARD §3 table gains the row `GRQ` |
  general_requests | the requester's department, `GOA` when none.
- **`ref_alert_kind`** gains `general_request` ("General Request", default severity `normal`).
- **`ref_doc_type`** gains `request_attachment` ("Supporting Document", group `internal`). Case uploads refuse it,
  and `upload_types()` leaves it out.
- **`ref_permission`** gains `requests.handle` and `admin.requests` (seed; `admin.requests` in `RESERVED_FUNCTIONS`).
  `role_permissions` enables `requests.handle` for `dept_admin` (seed).
- **`alerts`**: `ck_alerts_case` is dropped and re-created as `(case_id IS NULL) = (kind IN ('admin_ticket',
  'general_request'))`. The `schema.md` alerts row says "NULL only for `admin_ticket` and `general_request`".
- **Four new enum types**: `general_request_status`, `general_request_level`, `general_request_step_kind` and
  `general_request_outcome` (through the `pg_enum` helper).

Grants follow the classes (no DELETE for `aslms_app`; the two append-only tables have the forbid-change trigger).
The downgrade refuses when `general_requests` holds a row, and otherwise drops what it created and restores
`ck_alerts_case`. The reference rows are written through `migration_audit`.

## Services

**`backend/aslms/services/general_requests.py`** (new).
- `KINDS`: the kind's code → its `details` schema (Pydantic, `extra="forbid"`) or None.
- `route(session, member | None) -> (level, department | None, routed_reason | None)`: decision 5.
  `department_handlers(session, department) -> list[User]` (active logins with an active membership in the
  department's subtree holding `requests.handle`).
- `visible_condition(session, user)` and `document_condition(session, user)`: decision 20, as SQL expressions.
- `allowed_actions(session, user, request) -> list[str]`: the same rules as the actions, for the `actions` field.
- Actions, each taking `(session, actor, user, ref, expected_seq, remark, files, ...)`. Each locks the request,
  checks `expected_seq`, the state (decision 8) and the caller's right, writes the step, updates the request, links
  the files, raises and closes alerts (decision 18) and writes the audit row (decision 24), in one transaction:
  - `raise_request` (checks decisions 3, 4, 13 to 16, then routes);
  - `add_remark`;
  - `forward`;
  - `send_back`;
  - `take`;
  - `resolve(outcome=...)`;
  - `reopen`;
  - `close`;
  - `withdraw`.
- `close_resolved(session, now, *, dry_run)`: decision 23.
- `alert_heads(session, now, *, dry_run) -> counters`: decision 27. Candidates come from the partial index, each is
  locked and re-checked, then the step, the `general_request_head_alerts` row, the alert and the audit row are
  written in one transaction per request.
- `visible_condition` also admits the alerted head (decision 27 b), and `allowed_actions` returns none for that
  reader.
- Reads:
  - `list_mine(session, user, filters, sort, page)`;
  - `queue(session, user, tab, filters, sort, page)`;
  - `counts(session, user)`;
  - `detail(session, user, ref)` with steps, files, the linked case by the reader's visibility, and `actions`;
  - `open_document(session, user, ref, doc_ref)`.

  The shared list `q` and allow-listed `sort` follow `list-search` (400 `bad_sort`).
- Files are inspected and scanned before anything is written, reusing the `tickets` helpers `_inspect_files` and
  `_store_file`. These move to a small shared module `services/admin_files.py`, used by both (the ticket behaviour is
  unchanged and its tests stay green). The `DOC` number goes on the uploader's acting office, or `GOA`.

**Touched.**
- `services/alerts.py`: `raise_alert` accepts the case-less `general_request`. The list, counts and detail treat it
  like `admin_ticket` (recipients only).
- `services/alert_rules.py`: the mail and digest formatter (decision 19).
- `services/access.py`: `RESERVED_FUNCTIONS` gains `admin.requests`.
- `services/seed.py`: the reference rows, the two functions with labels and descriptions, and the matrix default.
- `domain/`: the models and enums; `db/base.py`: the three append-only tables (`general_request_steps`,
  `general_request_head_alerts`, `general_request_documents`) in `APPEND_ONLY_TABLES`.
- `core/config.py`: `GENERAL_REQUEST_REOPEN_DAYS` and `GENERAL_REQUEST_HEAD_ALERT_DAYS` (decision 23).
- `domain/audit_actions.py` (`AUDIT_ACTIONS`): the twelve codes, exported to `frontend/src/lib/enumCodes.json`, with
  their names and group label in `frontend/src/lib/messages.ts` (decision 24).
- `jobs/celery_app.py`: the beat entry; `cli`: `aslms general-requests close-resolved`,
  `aslms general-requests head-alerts [--dry-run]` and
  `aslms general-requests list --waiting [--department CODE]` (read-only, prints the queue with ages).

## API

New router `api/routers/general_requests.py`. All answers are in IST. Errors use the usual `{code, message}`. Every
read applies `visible_condition`, and an invisible request answers 404. If row 283 (`api-reference`) has merged,
each operation also carries its summary, description and `x-aslms-access` in a new `apidocs/ops_requests.py`.

| Method and path | Access | Request | Response |
|---|---|---|---|
| `GET /requests/kinds` | signed-in | | active kinds with label, description and the extra fields' schema |
| `GET /requests/routing?membership_id=` | signed-in | | where a request from that office would go: `{level, department {code, name} \| null, reason}` (the dialog's line) |
| `POST /requests` | signed-in (not the Super Administrator) | multipart: `request` JSON `{kind, subject, description, details?, case_ref?, membership_id?}` and up to 5 files | 201 `GeneralRequestDetailOut` |
| `GET /requests/mine` | signed-in | `status`, `kind`, `q`, `sort`, `page`, `page_size` | `{items: GeneralRequestItemOut[], total, page}` |
| `GET /requests/mine/counts` | signed-in | | `{open, resolved_waiting}` (the sidebar count) |
| `GET /requests/{ref}` | signed-in and visible (including the alerted head, read-only, decision 27) | | `GeneralRequestDetailOut` (`actions` empty for the head) |
| `POST /requests/{ref}/remarks` | the requester (open) or a handler of the current level | multipart `{expected_seq, remark}` and files | detail |
| `POST /requests/{ref}/forward` | `requests.handle` in the request's department, level `department` | multipart `{expected_seq, remark}` and files | detail |
| `POST /requests/{ref}/send-back` | `admin.requests`, level `state`, department with a handler | multipart `{expected_seq, remark}` and files | detail |
| `POST /requests/{ref}/take` | `admin.requests`, level `department`, no active handler | `{expected_seq, remark}` | detail |
| `POST /requests/{ref}/resolve` | a handler of the current level | multipart `{expected_seq, outcome, remark}` and files | detail |
| `POST /requests/{ref}/reopen` | the requester, resolved, within the reopen window | multipart `{expected_seq, remark}` and files | detail |
| `POST /requests/{ref}/close` | the requester, resolved | `{expected_seq, remark?}` | detail |
| `POST /requests/{ref}/withdraw` | the requester, open | `{expected_seq, remark?}` | detail |
| `GET /requests/{ref}/attachments/{doc}/file` | visible | | the file (`inline` for PDF and images), audited `document.downloaded` |
| `GET /admin/requests` | `requests.handle` or `admin.requests` | `tab` (`waiting` / `forwarded` / `departments` / `done`), `kind`, `department`, `status`, `waiting_over_days`, `q`, `sort`, `page` | `{items: GeneralRequestItemOut[], total, page}` |
| `GET /admin/requests/counts` | `requests.handle` or `admin.requests` | | `{waiting, waiting_over_3_days, waiting_over_7_days, by_kind[], by_department[] (State only), departments_without_handler[] (State only, those with requests waiting)}` |

`GeneralRequestItemOut`:
- `ref_no`, `kind`, `kind_label`, `subject`;
- `status`, `level`, `status_label` (for example "With Department Administrator");
- `department {code, name} | null`;
- `requester {name, designation, office_code}`;
- `created_at`, `waiting_since`, `waiting_days`;
- `last_step {kind, kind_label, at, actor_name}`;
- `send_back_count`, `outcome`, `attachments`.

`GeneralRequestDetailOut` adds:
- `description`, `details`;
- `case`: `{ref_no, title}`, or `{hidden: true}`, or null;
- `steps[]`: `{seq, kind, kind_label, from_level, to_level, status_after, outcome, remark, actor {name, designation,
  office_code} | {system: true}, at, attachments[]}`;
- `attachments[]`: `{ref_no, filename, mime, size_bytes, step_seq, uploaded_by, at}`;
- `reopen_until` (when resolved);
- `actions[]`, from the allowed set: `remark`, `forward`, `send_back`, `take`, `resolve`, `reopen`, `close`,
  `withdraw`.

Refusals:
- 400: `bad_field`, `membership_required`, `bad_membership`, `bad_case`, `bad_sort`;
- 403: `forbidden` (a handler of the other level);
- 404: `not_found`;
- 409: `bad_transition`, `request_changed`, `no_department`, `no_department_handler`, `no_higher_level`,
  `too_many_open`, `too_many_files`, `duplicate`, `reopen_window_passed`;
- 413, 415, 422 and 503: the upload refusals as today (`too_large`, `type_not_allowed`, `infected`,
  `scanner_unavailable`).

## Jobs

- `general-requests-daily`: Celery beat, daily at 05:20 IST, task `aslms.general_requests_daily`. It runs the
  auto-close (decision 23) and then the 30-day head alerts (decision 27). No queue item and no NAPIX call. It
  records a `job_runs` row with both counter sets, like the other daily jobs.
- No other job. The alerts are raised in the request's transaction, and the e-mails go through the existing
  `notifications-send` and `digests-build`.

## Tests

Database tests (`tests/db/test_general_requests*.py`) on the existing fixtures:

Raising and routing:
- `test_officer_request_goes_to_department_admin`
- `test_directorate_officer_goes_to_parent_department`
- `test_department_admin_request_goes_to_super_admin`
- `test_holder_of_handle_goes_to_super_admin`
- `test_state_level_officer_goes_to_super_admin`
- `test_no_office_login_can_raise_to_super_admin`
- `test_department_without_handler_routed_with_system_step`
- `test_super_admin_cannot_raise`
- `test_several_memberships_require_choice`
- `test_too_many_open_refused`
- `test_kind_details_validated_and_unknown_keys_refused`
- `test_case_link_only_if_visible`

Transitions:
- `test_forward_requires_remark`
- `test_send_back_requires_remark_and_department`
- `test_send_back_to_department_without_handler_refused`
- `test_take_only_when_no_handler`
- `test_resolve_done_and_not_possible_require_remark`
- `test_reopen_within_window_returns_to_resolving_level`
- `test_reopen_after_window_refused`
- `test_reopen_department_without_handler_routes_to_state`
- `test_close_and_withdraw_are_final_trigger_refuses_update`
- `test_every_illegal_transition_is_bad_transition` (a table over every state, level and action)
- `test_expected_seq_mismatch_is_request_changed`
- `test_owner_example_forward_send_back_resolve` (decision 9 end to end, with the track's four steps)

Track and audit:
- `test_steps_append_only_trigger`
- `test_documents_append_only`
- `test_every_step_writes_one_audit_row`
- `test_auto_close_after_window_system_step_and_audit`
- `test_auto_close_dry_run_writes_nothing`
- `test_auto_close_idempotent`

Visibility:
- `test_requester_sees_own_full_track_after_leaving_office`
- `test_department_handler_sees_department_requests_at_both_levels`
- `test_other_department_admin_gets_404`
- `test_department_head_and_auditor_get_404`
- `test_super_admin_sees_all_acts_only_at_state`
- `test_lists_counts_and_downloads_apply_visibility`
- `test_linked_case_hidden_for_reader_without_access`

Attachments:
- `test_upload_rules_type_size_scan_before_storage`
- `test_one_infected_file_refuses_whole_step`
- `test_duplicate_file_refused`
- `test_attachment_never_sourcetrace_and_not_in_case_search`
- `test_download_audited`
- `test_ticket_uploads_unchanged_after_helper_move`

Alerts:
- `test_queue_alert_to_handlers_closed_when_request_leaves`
- `test_update_alert_to_requester_supersedes_previous`
- `test_reply_alert_on_requester_remark`
- `test_ck_alerts_case_allows_only_two_caseless_kinds`
- `test_alert_data_and_mail_never_carry_text`

Functions:
- `test_admin_requests_reserved_refused_by_matrix_and_override`
- `test_requests_handle_default_dept_admin_and_delegable`

Head of Department alert (decision 27):
- `test_head_alert_after_30_days_open_once`
- `test_head_alert_not_repeated_on_next_run`
- `test_head_alert_forward_and_send_back_do_not_restart_count`
- `test_head_alert_new_count_after_reopen`
- `test_no_head_alert_when_resolved_closed_or_withdrawn`
- `test_no_department_and_no_head_counted_not_alerted`
- `test_requester_is_head_counted_not_alerted`
- `test_head_named_later_alerted_once_if_still_open`
- `test_head_alert_request_does_not_move` (status, level, `waiting_since` unchanged; no handler alert)
- `test_head_alerted_step_on_requester_track_and_audited`
- `test_head_alerted_step_does_not_stale_expected_seq`
- `test_head_alert_data_and_mail_never_carry_text`
- `test_head_reads_alerted_request_read_only` (`actions` empty; every action 403)
- `test_head_without_alert_gets_404`
- `test_head_sight_ends_with_head_membership_and_not_inherited`
- `test_head_alert_days_setting_respected`
- `test_head_alerts_dry_run_writes_nothing`

Migration:
- `test_migration_0045_up_down_up` (the downgrade refuses with a row; passes empty)

Unit tests:
- `test_route_table` (decision 5, pure);
- the kinds' schemas;
- the `allowed_actions` table;
- the wording guard over the new labels (Title Case, no eOffice words);
- if row 283 has merged, `test_openapi_docs` covers the new operations.

The full `pytest -q` and `ruff check` stay green.

## Verification

The integrator runs these on the dev stack after the `pre-migrate` backup and the `migrate` step (0045), with the
court-data switch carried on `up`:
1. `docker compose exec api aslms seed`, then `SELECT code FROM ref_general_request_kind` gives 5 rows.
   `admin.requests` is reserved, and `requests.handle` is on for `dept_admin` only.
2. Through the API, with three test logins (an officer of HOME, the HOME Department Administrator and the Super
   Administrator), run the owner's example (decision 9): raise New User, forward, send back with a remark, resolve
   Done, close. Check:
   - `GET /requests/{ref}` as the officer shows 5 steps with every remark;
   - `audit_log` holds 5 `general_request.*` rows;
   - Mailpit holds the update mails with no request text in them.
3. As the HOME Department Administrator, raise a request: it shows at once in the Super Administrator's queue, with
   the step "raised by the department's administrator".
4. As a login with No Office Yet, raise a request: level `state`, department null.
5. As an officer of another department, `GET /requests/{ref}` of step 2 gives 404. As the Auditor, 404, and the audit
   log shows the rows.
6. Upload the EICAR test file with a remark: 422 `infected`, nothing written, the refusal audited.
7. `aslms general-requests close-resolved --dry-run` with a resolved request whose `resolved_at` is set 15 days back
   in a test transaction counts 1.
8. With a test request of HOME whose `period_started_at` is set 31 days back in a test transaction, run `aslms
   general-requests head-alerts --dry-run` (counts `alerted` 1), then run it for real. Check that:
   - the HOME Head of Department has one `general_request` alert, and Mailpit holds the mail with no request text;
   - the request's status, level and `waiting_since` are unchanged;
   - a second run alerts 0;
   - `GET /requests/{ref}` as the head shows the track with `actions` empty, and a forward as the head answers 403;
   - the requester's track shows the `head_alerted` step.
9. After round 2, the owner's browser check of My Requests, the request page and Administration → General Requests
   at 375, 768, 1024 and 1280 px, signed in as each of the three logins, and the head's read-only view from the
   alert.

## Open questions

None remain. The owner answered on 27 Nov 2026: all six as recommended, plus one addition.

1. **Kinds of request:** as recommended. New User (with the optional fields of the person to be added), Change to My
   Access, Correct Case Data (with an optional linked case), Problem With the Portal and Other (decision 13).
2. **Which remarks the requester sees:** as recommended. All of them, including the forward and send-back remarks
   between the two administrators, with no internal notes (decision 17).
3. **After a resolution:** as recommended. The requester may Close it at once or Reopen it within 14 days with a
   remark (back to the level that resolved it). Otherwise it closes by itself after 14 days (decisions 11 and 23).
4. **Logins with No Office Yet:** as recommended. They may raise requests, which go straight to the Super
   Administrator (decision 5).
5. **Who else sees a department's requests:** as recommended. The requester, the department's handlers and the
   Super Administrator; not the department head, State oversight or the Auditor (decision 20). One exception comes
   from the addition: the head reads, without acting, the requests they were alerted about (decision 27 b).
6. **Movement and reminders:** as recommended. A request moves only by a person's step, and no reminder goes to the
   handlers (decisions 6 and 22). **Addition (owner, 27 Nov 2026):** "if a request has not been resolved within 30
   days then an alert is sent to the head of the department notifying him of the issue. the ticket will not move but
   only an alert is sent to the HoD." This is decision 27. Its choices (a) to (d) were made by the main session, and
   the owner can correct them at review.

## Deviations

Recorded by the developer while building round 1 (1 Dec 2026). None changes a rule of the design.

1. **Migration number 0043, not 0045.** Rows 252 and 253 are not built and no branch holds 0043 or 0044, so the
   migration takes the next free number, as the Data section allows (`down_revision` 0042).
2. **Reference rows without an audit row.** The migration inserts the five kinds, `GRQ`, `general_request` and
   `request_attachment` with `ON CONFLICT DO NOTHING` and no `audit_log` row, the precedent of 0016, 0035 and 0039,
   rather than through `migration_audit`; the seed carries the same rows and a unit test holds the two equal.
3. **Take with an active handler** answers 409 `bad_transition` with a message naming the reason (the design names
   no code for it).
4. **Additive response fields** the portal round needs: `head_view` (the alerted head's read-only line),
   `reopen_count`, each step's `note` (the fixed "raised by the department's administrator", "no department" or
   "no office yet" line under a `raised` step that went straight to the Super Administrator, derived from stored
   data, never stored), `case.case_no_text` and an explicit `case.hidden`, `links_case` on each kind, and
   `request_ref` on the alert item (as `ticket_ref`).
5. **Item and detail.** `GeneralRequestItemOut.attachments` is the count; `GeneralRequestDetailOut` is its own schema
   whose `attachments` is the list, so both names stay as the design writes them.
6. **No Office Yet uploads.** `documents.upload()` takes an `office` for an `admin` document with no acting
   membership, so a login with No Office Yet stores its files with the `DOC` number on `GOA` (decision 16).
7. **Shared helpers.** `services/admin_files.py` holds `IncomingFile`, `inspect_files` (with the caller's error
   class, so tickets keep `TicketError` and requests `GeneralRequestError`) and `store_file`; tickets use them
   unchanged in behaviour (`tickets.IncomingFile` still imports). One ticket message now says "this kind of request
   takes no documents".
8. **Alerts.** Nobody is alerted about their own step (a requester who is also a handler, the Super Administrator
   taking a request); an alert with no active recipient is not raised. Reply alerts close with the queue alerts
   when the request leaves the queue. The head alert's data adds `requester_name`, `requester_designation`,
   `days_open` and `level_label`, the facts decision 27 (b) names.
9. **The requester's acting membership** for their own steps is the membership the request was raised from while
   it is active, else their primary membership, else none (No Office Yet).
10. **Period start.** The seq of the step that opened the period (decision 27 a) is read from the track (the latest
    `raised` or `reopened` step); no column is added for it.
11. **Queue tab `done`** lists resolved, closed and withdrawn requests.
12. **Raising refuses unknown fields** of the `request` JSON with 400 `bad_field`; empty kind fields are dropped.
13. **Action routes** depend on a signed-in login (`x-aslms-access: signed-in`) and the service checks the level's
    function, so a non-handler who may see the request gets 403 and anyone else 404, as decisions 8 and 20 say.
14. **Kind descriptions** ("Ask for a sign-in for a person who should use ASLMS." and so on) are the developer's
    words; the labels are the approved ones.
15. **Portal registries.** The backend round adds the twelve audit names and the group "General Requests" to
    `messages.ts` (decision 24) and lists the five new domain enums under `SERVER_LABELLED` in `enumLabels.ts`
    (their words come from the server's `status_label` and `kind_label`), so the portal's guards stay green.

Recorded by the developer while building round 2, the portal (row 288, 3 Dec 2026). None changes a rule of the design.

16. **The dashboard line is a small block of its own.** "General Requests" (one sentence: how many wait with the login
    and how many for more than 7 days, and Open General Requests) sits beside the ticket panel in the same places,
    and shows for any holder of a queue. A delegated holder of `requests.handle` may not hold the ticket functions that
    show the ticket panel, so the line could not live inside it.
17. **The tab's count.** The kit's `SettingsLayout` gains an optional `count` on an item (a pill after the label, and
    "(n)" in the phone select), used by Administration's General Requests tab with `waiting` of
    `GET /admin/requests/counts`. The layout signature is regenerated: additions only (`requests.module.css` and
    `.settingsCount`).
18. **Who sees the queue.** The tab, the sidebar child and the dashboard line show with `admin.requests`, or with
    `requests.handle` in a membership of a department (`handlesRequests`); a State-wide membership holding
    `requests.handle` has no queue (the API answers 403), so it sees none of them. The Administration entry now shows
    only when at least one of its tabs shows, so such a login is not given an empty Administration.
19. **The documents' pre-check** uses the upload rules as written (PDF, DOC, DOCX, JPG, JPEG, PNG; 20 MB each; 5 per
    step), not `GET /documents/types`, which needs document functions a login with No Office Yet does not hold. The
    server checks the content, the size and the scan again and alone decides.
20. **Open New User Form** is offered to a handler of the current level (the server offers `resolve`) holding
    `users.create`. It opens `/admin/users/new?from=request&email=&full_name=&mobile=&office=&designation=&return=`
    with only the fields the request holds (the designation by name, as the form's field takes a name). After the
    login is made the form goes back to the request without `?head=`; the handler then marks it resolved.
    *Changed 5 Dec 2026 (row 292, point 2, before the first deploy):* the address is only
    `/admin/users/new?from_request=<ref>`. The page reads the person's details from `GET /requests/{ref}` under the
    handler's own sign-in (`NewUserFromRequest`), so no e-mail, mobile number or name reaches the proxy's access log or
    the browser history; a request the handler may not see shows its error, never an empty form.
21. **The New User kind's office** is the Office Picker over the active offices of `GET /reference/offices` when the
    login may read it; otherwise (a login with No Office Yet, or without case or user functions) a plain Office Code
    field. The server checks the code either way.
22. **One primary per page.** On the request page: Mark Resolved for a handler, Close Request for a requester whose
    request is resolved, else Take to State Level, else Add Remark; every other allowed action is a secondary button
    (Withdraw in the danger style). On My Requests: Raise a Request.
23. **Order.** Both lists keep the API's default order (My Requests newest first, the queue oldest waiting first); no
    sortable headers in this round. The queue's search (the API's `q`: number, subject or name) is the hero of
    Filter Layout B; the three figures link to the waiting tab and its 3-day and 7-day filters.
24. **Words.** The label guard writes the small word "with" in lower case, so the tab reads "Waiting with Me" (the
    design writes "Waiting With Me"). The Super Administrator opening `/requests` reads that there is no higher level
    and a link to the queue; the sidebar entry stays hidden for them.
25. **The forms check their own fields** (`aria-required` rather than the browser's `required`), so the portal's
    messages show under the fields, and the server's refusals show in words (`REQUEST_ERRORS`); a 409
    `request_changed` or `bad_transition` reads the request again.
