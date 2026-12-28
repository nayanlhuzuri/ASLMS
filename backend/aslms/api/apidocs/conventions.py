"""The reference's opening text (OpenAPI `info.description`) and its groups (`tags`, in a reader's order, with a
name in words as `x-displayName` and the ReDoc `x-tagGroups`). Tag codes stay as the routers name them."""

from __future__ import annotations

TITLE = "ASLMS API Reference"

INTRODUCTION = """\
The ASLMS API is the programming interface of the Assam State Litigation Management System, the Government of \
Assam's portal for tracking its cases before the Gauhati High Court. The portal uses only this API; this reference \
describes every operation it offers. The court's own NAPIX APIs are not described here: ASLMS calls them only \
through its integration layer, and the operations that can lead to such a call are marked **Court call**.

# Signing in

1. `POST /auth/login` with the e-mail address and password. A six-digit code is e-mailed to the login's address at \
every sign-in; the answer names the challenge.
2. `POST /auth/otp/verify` with the challenge and the code. The answer carries an **access token**, a **refresh \
token** and `next_step`.
3. Send the access token on every request as `Authorization: Bearer <access token>`.
4. Before the access token runs out, `POST /auth/refresh` exchanges the refresh token for a new pair; the old \
refresh token stops working.

A session ends after **30 minutes without the person's own activity** (reported with `POST /me/activity`; no other \
request counts) and **12 hours after the code sign-in** in all. A request on an ended session answers 401 with \
`session_idle` or `session_limit`; the person signs in again.

**First sign-in.** A new login must change its password (`POST /me/password`) and then confirm its profile with a \
mobile number (`POST /me/profile/confirm`). Until both are done every other operation answers 403 with \
`password_change_required` or `profile_confirmation_required`. Operations reachable before that say so.

**The portal.** The ASLMS portal does not hold tokens in the browser: its own server (a backend-for-frontend) keeps \
them in httpOnly cookies and relays each request to this API with the bearer token.

# Who may call an operation

What a person may do is decided by **functions** (for example See the Office's Cases, `cases.view_scope`). A login holds one or \
more **memberships**, each an office with its own designation and user type; a membership has the functions of its \
user type, changed per person where an administrator allowed it. Each operation states who may call it, in words \
and in the extension `x-aslms-access`: a list of function codes (any one of them suffices), `signed-in` (any \
signed-in login past the first-sign-in steps) or `public`. Rules checked inside the operation (the caller's \
offices, membership of a department, working on a case) are stated in words.

**Visibility is enforced on the server.** Every list holds only what the caller may see, by State, department and \
directorate, and by the visibility of each note and document. A case, note, document or other record the caller may \
not see answers **404 exactly as an unknown one does**, so its existence is not revealed.

# Answers and errors

Answers are JSON unless an operation says otherwise (files, Excel and PDF exports). An error answers with the HTTP \
status and a body whose `detail` is either an object with a machine-readable `code` and a `message` (some codes add \
fields, such as `retry_after`, `candidates` or `allowed`) or, for some older answers, a plain sentence. Each \
operation lists the statuses and codes it can answer (`x-aslms-codes` on each error answer).

| Status | Meaning |
| --- | --- |
| 400 | The request is not acceptable as sent (a bad field, filter, search text or sort). |
| 401 | Not signed in, or the token or its session is no longer valid (`session_idle`, `session_limit`). Renew with \
`POST /auth/refresh` or sign in again. |
| 403 | The caller lacks a function or scope, or has first-sign-in steps to do (`password_change_required`, \
`profile_confirmation_required`). |
| 404 | Not found, **or not visible to the caller**. |
| 409 | The current state does not allow it (a warning to confirm, a record already changed, a conflict). |
| 413, 415 | A file too large or of a type not permitted. |
| 422 | The content is not acceptable. A body or parameter that does not fit the schema answers FastAPI's validation \
error (`detail` is a list of problems, each with `loc`, `msg` and `type`). |
| 429 | Too many attempts or requests for now; `retry_after` (seconds) and a `Retry-After` header say when to try \
again. |
| 502, 503, 504 | A service ASLMS depends on failed, is busy or switched off, or took too long. |

# Court calls

Operations marked **Court call** (extension `x-aslms-court-call: true`) can call the court's NAPIX APIs. Each call \
counts against ASLMS's hourly allowance; when every court request slot is busy the answer is 503 `napix_busy` with \
`Retry-After`. Where the operation says so, a question ASLMS can answer from data it already holds is answered \
without a call and is not counted. Court collection has a master switch; while it is off such operations answer \
`napix_off`. All other operations read and write ASLMS's own data only; buttons that ask for court data put the \
work in a queue for the background worker.

# Lists, paging, search and filters

- **Paging.** Lists take `limit` and `offset` and answer `items` with `total` (some count up to a cap and say so \
with `total_capped`); a few long lists use `cursor` and `next_cursor` instead, without a total.
- **Search and sort.** `q` searches a list (too short or too long answers 400 `bad_q`); `sort` (and `dir`) orders \
it from a fixed set of keys (another key answers 400 `bad_sort` with the `allowed` keys).
- **Case filters.** Every case list takes the same filters, which only narrow it: `q`, `listed_from` and \
`listed_to`, `court_no`, `bench`, `next_from` and `next_to`, `case_type`, `year`, `case_status` and others named \
on each operation.

# Dates, numbers and records

- **Dates and times** are in Indian Standard Time (IST). Dates are `YYYY-MM-DD`; times are ISO 8601 with their \
offset.
- **Identifiers.** Records have a UUID `id` and, where people quote them, an ASLMS reference number such as \
`ASLMS/GHC/CASE/2026/000123` (the dash form `ASLMS-GHC-CASE-2026-000123` is accepted in paths). A case's **CNR** \
is the court's own number and always comes from the court; ASLMS never makes one up. A case known only by its \
printed number is **provisional** until the court's record is fetched. Paths with `{ref}` accept a case's id, \
ASLMS reference number or CNR.
- **Nothing is deleted.** Legal records are kept: notes are never edited or deleted (a correction is a new note \
that supersedes the earlier one), documents are archived rather than deleted, ended memberships and closed cases \
stay on record. The only deletion is a person's own unsent draft note.
- **Audit.** Every significant action (ownership decisions, case movements, notes, uploads, user and access changes, \
configuration) writes an audit entry; operations say "Audited".
- **Ownership is recommend-and-claim.** ASLMS recommends cases to departments by score and never assigns a case \
automatically; a case belongs to a department only after the department claims it.

# Examples

Examples use sample data only: masked case numbers such as `WP(C)/XXXX/2026`, no CNR, and no real names.
"""

TAGS: list[dict] = [
    {
        "name": "auth",
        "x-displayName": "Sign-In and Profile",
        "description": "Signing in with password and e-mailed code or authenticator app, renewing and ending sessions, the first-sign-in "
        "steps, and the person's own login, profile and devices.",
    },
    {
        "name": "cases",
        "x-displayName": "Cases",
        "description": "The cases the caller may open, search across every case held, a case and its tabs "
        "(parties, hearings, orders, cause-list entries, links, timeline), and searches of the court.",
    },
    {
        "name": "case-entries",
        "x-displayName": "Cases Entered by Hand",
        "description": "Cases of any court or forum entered by hand after a lookup in ASLMS and at the court, "
        "claimed by the officer's department; their entries and versions, Update After Hearing and the chain of "
        "a dispute's stages.",
    },
    {
        "name": "inbox",
        "x-displayName": "Case Inbox",
        "description": "The department's recommended, claimed and unclaimed cases and transfers, and the caller's "
        "own cases, with their counts.",
    },
    {
        "name": "ownership",
        "x-displayName": "Ownership: Claim, Assign and Transfer",
        "description": "The human ownership decisions: claim, dismiss, suggest another department, assign, take "
        "over, stop watching and transfers. Nothing is ever assigned automatically.",
    },
    {
        "name": "workflow",
        "x-displayName": "Case Movement, Stages and Notes",
        "description": "Who has a case and sending it on, closing and reopening a case, case stages, and the "
        "append-only notes with the drafts of the person who has the case.",
    },
    {
        "name": "documents",
        "x-displayName": "Documents",
        "description": "A case's uploads and order PDFs, uploading (type checked by content, size limit, virus "
        "scan), downloads, visibility, archiving and text search.",
    },
    {
        "name": "alerts",
        "x-displayName": "Alerts and Calendar",
        "description": "The caller's alerts, a case's alerts, the hearing calendar, the person's own calendar and "
        "notification preferences.",
    },
    {
        "name": "next-dates",
        "x-displayName": "Next Dates",
        "description": "Next hearing dates read from orders: dates to enter or confirm, manual dates, reports of a "
        "wrong date and corrections.",
    },
    {
        "name": "causelists",
        "x-displayName": "Cause Lists",
        "description": "The court's daily cause lists as printed: dates, benches, entries with ASLMS's facts per "
        "row, and the original PDFs.",
    },
    {
        "name": "assistant",
        "x-displayName": "Case Assistant",
        "description": "Questions about cases and court orders, answered with cited sources, and the person's own "
        "conversations. Case notes and internal documents are never sent to SourceTrace.",
    },
    {
        "name": "dashboard",
        "x-displayName": "Dashboard",
        "description": "The first screen after sign-in: the person's own block, department blocks and the State "
        "block.",
    },
    {
        "name": "reports",
        "x-displayName": "Reports",
        "description": "Management reports for departments and State oversight, as JSON or as Excel and PDF "
        "files.",
    },
    {
        "name": "insights",
        "x-displayName": "State Insights",
        "description": "Figures, charts and case lists across the State or a department, read by rules from held "
        "data, with exports; and the groupings behind them.",
    },
    {
        "name": "users",
        "x-displayName": "Users and Memberships",
        "description": "Logins in the caller's offices, their memberships (office, designation, user type), "
        "per-person functions and ending a membership.",
    },
    {
        "name": "access",
        "x-displayName": "User Types and Functions",
        "description": "The functions and the default functions of each user type.",
    },
    {
        "name": "offices",
        "x-displayName": "Offices and Designations",
        "description": "The government hierarchy of offices, department heads and administrators, and the "
        "State-wide designation list.",
    },
    {
        "name": "courts",
        "x-displayName": "Courts and Forums",
        "description": "Every court and forum in one list: the High Court seats and District Courts read from the "
        "court's masters, and the forums the Super Administrator keeps (the Supreme Court, tribunals, commissions), "
        "with their case types.",
    },
    {
        "name": "tickets",
        "x-displayName": "Administrator Tickets",
        "description": "Requests decided by the Super Administrator: naming, replacing or ending a department head, "
        "with their government orders, and resetting a login's authenticator app after a lost phone.",
    },
    {
        "name": "sign-in-security",
        "x-displayName": "Sign-In Security",
        "description": "The optional sign-in methods people may switch on, such as the authenticator app, kept by "
        "the Super Administrator.",
    },
    {
        "name": "requests",
        "x-displayName": "General Requests",
        "description": "Requests any officer raises to the Department Administrator, who resolves them or forwards "
        "them to the Super Administrator, who resolves them or sends them back; every step is on a track the "
        "requester reads in full.",
    },
    {
        "name": "matching",
        "x-displayName": "Department Mapping and Scoring",
        "description": "The rules that point cases to departments (counsel codes, keywords, name patterns, names in "
        "cause titles, watched cases) and the scoring settings.",
    },
    {
        "name": "discovery",
        "x-displayName": "Department Discovery",
        "description": "Court searches for department names, queued for the background worker, and the cases they "
        "found.",
    },
    {
        "name": "reference",
        "x-displayName": "Reference Lists",
        "description": "Display labels, office names, the court's case types and recent benches.",
    },
    {
        "name": "data-load",
        "x-displayName": "Data Collection",
        "description": "Progress, coverage and control of court-data collection: the backdated load, Collect Now, "
        "requests, duplicates and data gaps.",
    },
    {
        "name": "data-health",
        "x-displayName": "Data Health and Court Queue",
        "description": "The data health snapshot, the court connection, the court-data queue, the call log, "
        "failures and the buttons that queue refetches.",
    },
    {
        "name": "system-health",
        "x-displayName": "System Health",
        "description": "Court API cards and the request console, the court access token, the court API documents "
        "and the ASLMS service checks.",
    },
    {
        "name": "sourcetrace",
        "x-displayName": "SourceTrace Sending",
        "description": "The state of sending court orders and court filings to SourceTrace, refused documents and "
        "retries.",
    },
    {
        "name": "audit",
        "x-displayName": "Audit Log",
        "description": "Searching the audit log, for the Super Administrator and auditors.",
    },
    {
        "name": "ops",
        "x-displayName": "Health Check",
        "description": "Whether the API process is up.",
    },
]

TAG_GROUPS: list[dict] = [
    {"name": "Signing In", "tags": ["auth"]},
    {
        "name": "Case Work",
        "tags": [
            "cases",
            "case-entries",
            "inbox",
            "ownership",
            "workflow",
            "documents",
            "alerts",
            "next-dates",
            "causelists",
            "assistant",
        ],
    },
    {"name": "Oversight", "tags": ["dashboard", "reports", "insights", "audit"]},
    {
        "name": "Administration",
        "tags": [
            "users",
            "access",
            "offices",
            "courts",
            "tickets",
            "sign-in-security",
            "requests",
            "matching",
            "discovery",
            "reference",
        ],
    },
    {"name": "Operations", "tags": ["data-load", "data-health", "system-health", "sourcetrace", "ops"]},
]
