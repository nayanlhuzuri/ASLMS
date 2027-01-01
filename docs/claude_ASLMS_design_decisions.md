# ASLMS v2 — Design Decision Log (running)

Last updated: 2026-09-25, second revision (owner confirmed: build from blank, code and data; no migration of the scraper data; repository reorganised)

**Source of truth.** `docs/Legal_Case_Monitoring_Portal_Plan.docx` is the agreed plan. Where this log and the plan differ, the plan wins. This log records the decisions and the reasons behind them.

References:
- Portal plan: `docs/Legal_Case_Monitoring_Portal_Plan.docx`
- Progress report on the scraper-based system: `docs/Legal_Case_Monitoring_Progress_Report.docx`
- UI screens (current, 6 boards, match the plan): https://claude.ai/artifact/7VyaD1VhmPARcJasZQXvsC
- Earlier workflow diagrams: https://claude.ai/artifact/2AP4LiH9mQzup9xMR7vYqy and earlier UI canvas: https://claude.ai/artifact/Pd1iPUXAkyiiezMpsk5ehL (both predate the plan; follow the plan where they differ)
- NAPIX specs: gateway JSON stubs in `docs/specs/napix/hc/` (they describe only the request envelope, not the input or response fields); the e-Committee PDF spec (HC Open API v1.0, 07.09.2023, and the Subscriber Manual) is to be added beside them. Postman test collection in `docs/postman/`.
- Codebase: D:\Dev Workspace\ASLMS, a monorepo: `backend/` (FastAPI, Celery, Alembic), `frontend/` (Next.js), `infra/` (PgBouncer, Prometheus, Grafana, ClamAV, backups), `docs/`, `tools/`, and a git-ignored `data/` (cause-list PDFs under `data/causelists/DD-MM-YYYY/`, document storage under `data/storage/`).
- Reference only, kept outside the workspace and never imported: `D:\Dev Workspace\ASLMS-legacy\v1-legacy` (the first system) and `D:\Dev Workspace\ASLMS-legacy\v2-prototype` (the September 2026 prototype, see below).

## Fresh start (2026-09-25)
- The whole system is rebuilt from scratch, including the database. An earlier v2 prototype (21–23 Sep 2026: ~6.8k lines, a 56-table schema, a working cause-list parser and NAPIX client) does exist; it has been moved to `D:\Dev Workspace\ASLMS-legacy\v2-prototype` together with copies of its `CLAUDE.md`, `DESIGN_LOG.md` and `KICKOFF_PROMPT.md`. Owner's decision (25 Sep): **everything is built from blank, code and data**. The prototype is read for lessons only; no module is copied or imported from it.
- **No starting data.** The new database begins empty and is filled only through the NAPIX daily cycle, user searches and department discovery. The migration of the scraper-based system's data described in the plan (section 7) is not done; no staging tables, importer or `migrate` command are built.
- New schema designed from the plan; fresh Alembic history.
- Repository reorganised on 25 Sep: NAPIX JSON specs moved from `High Court Case Status API/` to `docs/specs/napix/hc/`; the 1,792 cause-list PDFs untracked and moved to `data/causelists/`; `archive/legacy/` and the prototype moved out of the workspace; `.venv-legacy`, `case_documents/`, `order_documents/` removed; `.gitignore` expanded; `docs/DESIGN_LOG.md` and `docs/KICKOFF_PROMPT.md` removed as superseded (copies in the prototype folder).

## Superseded decisions (changed by the portal plan)
- Ownership: auto-confirm threshold and central triage are REMOVED. The system only recommends; a department must claim (see Ownership below).
- AI: Ollama / local model and the in-portal knowledge repository are REMOVED. All AI work goes through SourceTrace, the in-house RAG solution (see SourceTrace below).
- Frontend: "React UI per canvas" is replaced by a Next.js frontend, following the current UI screens.
- Dropped from scope: caveat monitoring; mapping accuracy report; any feedback loop that tunes codes/weights from claims and dismissals.

## Audit verdict on legacy repo (now archive/legacy/)
- ~11k lines FastAPI/SQLAlchemy/Celery/React, AI-generated in layers, never reconciled. Core automation loop non-functional (stub ingestion, mismatched Celery queues, broken scraper task, no refresh loop, bad keyword normalisation, fabricated CINOs, 3x duplicated upserts, unauthenticated causelist endpoints, per-process SECRET_KEY).
- Salvaged: GHC portal JSON endpoints, PDF hyperlink CINO extraction idea.

## Existing scraper-based system (development team) — migration source
- Next.js frontend, Python backend, PostgreSQL. Built first for the Education Department.
- Cause lists Jan 2025 – Aug 2026 downloaded; entries parsed with regex (case number, main parties, petitioner/respondent advocates, court number, division bench, case URL); case details collected through the GHC portal's exposed APIs; linked older cases also captured; orders in file storage with links in DB.
- Holds 86,219 cases, 394,153 orders, 55,128 case links.
- Tables: all_case_api_data, all_causelists, case_advocates, case_orders, case_parties, cases, cases_linked, user.
- Alerts only for orders with a specific next date. Verified by random sample (cause lists, then cases) against the court portal.
- Earlier decision (migrate this data into the new database, then keep it current through NAPIX; ingest existing orders into SourceTrace in batches) is **withdrawn** by the owner on 25 Sep: the new system starts with no data. The figures above remain as background only.

## Decisions
- Greenfield build from the plan; fresh Alembic history; new schema.
- Stack: Python backend (FastAPI), Celery + Redis for background jobs, PostgreSQL + PgBouncer, Next.js frontend, Docker Compose. Monitoring: Prometheus/Grafana, Flower.
- State-wide, multi-department. Visibility tiers: STATE (CM/CS, read-only all) → DEPARTMENT (self + directorates) → DIRECTORATE (own + requests). 2-level hierarchy for now (offices self-ref path; 3rd level possible).
- eOffice-style CUSTODY per case (holder office/officer, pending action, since, due) derived from Requests/Stages/Assignments; tracking card visible to every signed-in user; contents scoped.
- CASE NOTES / NOTING TRAIL: append-only `case_notes` belonging to the case, following it across custody moves. Author snapshot frozen on each note (name, designation, office, role); per-case seq_no; custody leg recorded; kinds general/handover/instruction/opinion/hearing_note/compliance/decision/system; immutable — corrections via `supersedes` (both kept); attachments = documents substrate rows via `case_note_attachments` (sha256 dedupe, reusable across notes); visibility case_scope | counsel_shared | private_to_office; State tier sees all. `hand_over()` = handover note + custody move in one step. Events NOTE_ADDED/FILE_ADDED + audit_log row per note.
- Courts & sources: GHC PRIMARY = NAPIX HC API; SUPPLEMENTARY = GHC website (cross-checks and gaps). District courts = NAPIX DC API (Phase 3). NAPIX credentials approved; kept in `.env`, never committed.
  - Cause lists: Cause List Bench → Cause List Details as the main source; Show Cause List document parsed as a cross-check. Earlier note said HC cause lists arrive only as PDF via hc-show-causelist, so the parser is central — settle this in the live NAPIX test. Keep the parser until Cause List Details is confirmed complete.
  - Case data: Search by CNR (full history, on first sight + weekly refresh); Current Status (daily, many CNRs per call); Show Order (new orders); Show Business (proceedings).
  - Search: portal DB first; if not found, NAPIX Case No./Filing No./Party/Advocate search, then Search by CNR, then store.
  - Department discovery: department party names/keywords run periodically through Search by Party Name.
  - All NAPIX calls go through the integration layer (encryption, tokens, retry, rate limits). Schedules to be confirmed after the live test.
- OWNERSHIP (recommend and claim):
  - Signals: standing counsel code in the cause list advocate column (strongest, e.g. SC, EDU), keywords/name patterns in party names, linked-case history (related case already claimed), department watchlist. Combined into a 0–1 score per department.
  - ≥ 0.85: strong recommendation, top of the department inbox. 0.50–0.85: possible match in the inbox. < 0.50: not recommended; stays in the unclaimed pool, searchable and claimable by any department.
  - NO case is assigned automatically. A case becomes a department's only when the department claims it. Department can dismiss a recommendation and suggest another department (which then gets the recommendation).
  - More than one claimant → one primary owner, others watchers. Central operator follows up unclaimed cases.
  - Inbox tabs: Recommended, Claimed, Unclaimed pool, Transfers. Each recommendation shows the signals behind its score.
- ALERTS: generated from the most recent order. Specific date → read directly. Period ("list after two weeks") → SourceTrace reads the order, date counted from the order date. Unclear direction → flagged for manual review. Dashboard: within 48 h = critical; this week highlighted. Alerts go to case owner and custody holder.
- SOURCETRACE (in-house RAG; replaces Ollama and the knowledge repository):
  - Ingestion API: each court order (automatic on download) and each uploaded court filing, with CNR, case number, court, document date. Portal records ingestion status (pending/ingested/failed) and the SourceTrace reference; failures retried automatically; persistent failures listed on an admin screen. Same mechanism for the one-time backfill of existing orders, in batches.
  - Query API: next-date extraction; Case Assistant questions; general research.
  - Acts, rules and policies are uploaded directly into SourceTrace, not through the portal.
  - Actual endpoint names/shapes not yet available — build the connector behind an interface so they can be filled in later.
  - Never sent to SourceTrace: notes, internal documents.
- CASE ASSISTANT: AI chat window on every case page, backed by the SourceTrace query API. Portal passes case context (CNR, details, orders, court filings). Answers draw on the case's orders and filings, related past cases, and Acts/rules/policies; every answer cites sources that open in the portal. An answer can be copied (with references) into a new case note. Conversation history saved per user per case, visible only to that user. General research without a case is also available.
- CASE DOCUMENTS: users upload documents to a case (writ petition, affidavit-in-opposition, reply, rejoinder, IAs, annexures, compliance reports, parawise comments, instructions to counsel). Each upload records type, date, description, uploader and office. PDF, Word, images; size limit; virus scan before storage. Two groups: court filings (ingested into SourceTrace) and internal documents (never sent). Visibility per document: case_scope | counsel_shared | private_to_office.
- Deployment: Docker Compose on a pilot server → State Data Centre / on-prem. No cloud LLM. Backups and monitoring from the pilot stage.
- Auth: local accounts + OTP. Roles: state_oversight, dept_admin, dept_officer, dept_head, directorate_user, referral_reviewer, standing_counsel, central_operator, auditor.
- Channels: in-app + email baseline; SMS for high priority (e.g. hearing within 48 h); daily digest option. Department lifecycle guided, not enforced.
- Portal modules (plan Section 5): Dashboard; Search; Case detail page (Overview, Hearings, Orders, Documents, Linked cases, Notes & files, Case Assistant); Department case inbox; Alerts & hearing calendar; Orders & case documents; Custody & workflow; Case notes trail; Case Assistant & legal research; Reports (no mapping accuracy report; includes data collection health); Administration (departments/offices, code-to-department mapping, keywords/patterns, users/roles, NAPIX masters); Notifications; Audit log.

## Phasing (from the plan)
- Phase 1 (Core): live NAPIX test; ~~migration of existing data~~ (withdrawn, no starting data); daily data cycle through NAPIX; department mapping and inbox; case tracking; orders archive; case document upload; alerts for specific-date orders; search; case detail page; administration; login and roles; in-app and email notifications; dashboard.
- Phase 2 (Workflow): custody and workflow; case notes trail; automatic ingestion of orders and court filings into SourceTrace (incl. existing orders); SourceTrace-based alerts for period-based orders; SMS; reports.
- Phase 3 (Extension): Case Assistant and legal research through SourceTrace; District Court cases through NAPIX DC API.

## Database (new design)
The schema is designed new from the plan. It must cover at least:
- Organisation: departments, directorates, offices (hierarchy), users, roles.
- Cases: cases (CNR business key), parties, advocates, hearings/proceedings, linked cases.
- Cause lists: daily cause lists and their entries.
- Ownership: codes, keywords/patterns, watchlists; per-department scores and signals; recommendations with status recommended/claimed/dismissed and suggested department; primary owner + watchers; unclaimed pool.
- Workflow: custody, requests between offices, stages, due dates.
- Case notes: append-only notes with author snapshot, supersedes, attachments, visibility.
- Documents: court orders and uploads; group (court_filing | internal), type, visibility, virus-scan status, SourceTrace ingestion status + reference.
- Alerts and notifications: next dates (with source: specific date / period via SourceTrace / manual review), alerts, notifications sent.
- Case Assistant: conversations and messages per user per case, with cited references.
- Audit log (append-only).
- Operations: job runs, NAPIX call log and source failures, so the "data collection health" report has something to read.
Previous designs for reference only: the scraper-based system tables listed above and the prototype's 56-table schema. No migration staging tables.

## NAPIX spec findings (25 Sep, from the JSON stubs and the Postman collection)
- The 22 JSON files are IBM API Connect stubs: every API takes `dept_id`, `request_str`, `request_token`, `version` and returns a string. Input field names (`est_code`, `causelist_date`, `bench_id`, `causelist_id`, `cino`, `order_no`, `order_date`, `business_date`, `case_type`, `reg_no`, `reg_year`, `state_code`) and response keys come from the PDF spec, which must be added to `docs/specs/napix/hc/`.
- Every API in the plan's Table 4 has a stub. Current Status is the only POST. Show Order needs `order_no` and `order_date` (both from the CNR response). Search by Case Number needs the numeric `case_type` code, so **Case Type Master is added to the usage map** (setup + monthly). Act Master is needed only if Search by Act is kept; Advocate Bar Reg, Neutral Citation and the two Caveat APIs are not used. `overview` serves as the credential/connectivity health check.
- To settle in the live test: (1) whether Cause List Details returns case rows or only the list of cause lists per bench (the schema stores entries from `napix_details` and `pdf_parse` separately until then); (2) `est_code` for the Principal Seat (assumed GAHC01) and the outlying benches, `state_code` (assumed 6); (3) auth-key encoding (text / hex / base64); (4) whether PDF APIs return raw `application/pdf` or base64 inside `response_str`; (5) the exact nested-object keys (`case1…`, `sr_no1…`) per API.

## Lessons from the earlier v2 prototype (code not available)
- A cause-list parser read the case number (CNR) correctly on all rows of 5 real cause lists (1,518 rows): the approach works, but the parser must be written again.
- Code-and-keyword matching over the backfilled cause lists produced recommendations across about 20 departments, which supports the scoring approach.
- The standing counsel codes, name patterns and office list used there are not available; they must be compiled again, from the cause lists and with the departments.
- The notes trail design (append-only, author snapshot, hand-over as one step) is recorded under Decisions and still applies.

## Build decisions (26 Sep 2026, Phase 1 backend)
- **Synchronous services.** Services take a sync SQLAlchemy `Session`; FastAPI runs the sync handlers in its thread pool, and Celery tasks and the CLI call the same code. The async NAPIX client is driven with `asyncio.run` from those paths.
- **NAPIX master switch.** `NAPIX_ENABLED` (default false). Nothing calls the gateway until it is true, even when credentials are present in `.env`. Added after the first backfill run reached the gateway with the prototype's leftover credentials (both calls were rejected: an undecryptable status, then `626 INVALID_TOKEN`).
- **NAPIX error shape seen live:** besides encrypted `{"status": …}` bodies, the gateway can answer with a PHP `print_r` dump (`Array ( [status_code] => 626 [status] => INVALID_TOKEN )`). The client maps both to typed errors.
- **Cause-list parser (new, from scratch):** column bounds from each file's header row; CNR only from the case-number hyperlink; `WITH` → connected matter; `in X` → parent case (IA link); wrapped advocate names and wrapped counsel codes joined. Measured on 60 random 2024–2026 lists: 15,049 entries, 15,044 of 15,045 CNR links captured (the one miss is a placeholder CNR dated 1900 on empty space), ~0.15 s per list.
- **Entry numbering:** `causelist_entries.sr_no` is the entry's position in the list (unique); the printed serial is kept in `raw.printed_sr`, because connected matters often have no printed serial.
- **Recommendations go to departments.** Signals on a directorate roll up to its department; the directorate is kept as `suggested_unit` in the signals. Generic State codes (`PP, ASSAM`, `GA, ASSAM`) add nothing to a score. A department's earlier dismissal or claim is never re-opened by the engine.
- **Allotment.** After claiming, a department allots the case to a unit (directorate/section) and/or an officer: `case_ownership.unit_office_id` (migration 0002). Directorate users see cases allotted to their unit; officers see cases allotted to them or their unit.
- **Standing counsel scope.** A standing-counsel user belongs to a counsel office under a department and sees cases where a counsel code mapped to that department appears, plus documents shared with counsel and court records.
- **Next dates from orders (Phase 1).** A specific date in the latest order is read by rule; a period ("after two weeks") produces a counted hint flagged for manual review and an alert; SourceTrace replaces the hint in Phase 2.
- **Security details found by the tests:** OTP attempt counters and refresh-token revocation are committed before the error is returned (the request transaction rolls back on error, which had silently disabled both); `audit_log.ip` stores only valid addresses.
- **Demo data:** `aslms seed-demo` (refused when `APP_ENV=prod`) loads a few real department names, the most frequent counsel codes and one account per role, for development and demonstration only. The real mapping still comes from the departments (Next item 3).

## Build decisions (26 Sep 2026, Phase 2 and 3 backend)
- **Custody is derived.** Claim → the department office; allotment → the unit and/or officer; request sent → the receiving office (with the request's due date as the custody due date); answered or withdrawn → back to the requester; transfer accepted → the new department; release → the next primary owner; hand-over → explicit move with a mandatory hand-over note written in the same step. Each move appends a `custody_history` leg and a tracking-card event, so every signed-in user sees where a case is and since when.
- **Scope widened by workflow.** An office also sees cases it currently holds and cases with a request addressed to it (directorates; referral departments asked for views). For department officers and referral reviewers this access is personal only (held by, or addressed to, them) so an officer in the department office does not inherit every case the department holds.
- **Stages** are the 17-stage lifecycle from the department workflow note; any stage may be set; stages skipped on the main track are returned and shown as a gap.
- **Notes** are append-only in the database (trigger), numbered per case, carry the custody leg, and are corrected by superseding notes. Attachments are internal documents and are excluded from SourceTrace by rule and by query.
- **SourceTrace** ingestion (court orders and virus-clean court filings only; never notes, note attachments or internal documents), retries, period next-date reading (advisory: stored as `order_period` needing confirmation), and the Case Assistant's conversation storage are built against the `KnowledgeService` interface. Everything stays off until `SOURCETRACE_ENABLED=true` and a real connector replaces the stub.
- **Request alerts:** open requests due within two days (high) or overdue (critical) alert the receiving office or addressee; case alerts also go to the custody holder.

## Build decisions (27 Sep 2026, e-mail and sign-in codes)
- **Mail service: Mailtrap** (owner's choice). Two ways, chosen by `MAIL_BACKEND` (default `auto`): the Mailtrap Email Sending API (`MAILTRAP_API_TOKEN`, `MAILTRAP_API_URL`; the sandbox URL for testing) or SMTP (Mailtrap SMTP or any other). `auto` prefers the API token, then SMTP, then the console. The sender (`SMTP_FROM`) must be on a domain verified in Mailtrap for live sending. A mail failure while sending a sign-in code returns a clear 502, never a crash, and the token is never logged.
- **Resend code** on the sign-in and password-reset pages, with a two-minute countdown. The wait is enforced by the server (`OTP_RESEND_SECONDS=120`, 429 with `retry_after`), plus a cap of `OTP_MAX_PER_HOUR=10` codes per account. Resending invalidates the previous code. The password-reset endpoint needs no password, so a repeat request inside the wait sends nothing and answers exactly as before (no inbox flooding, no account disclosure).

## Next
1. ~~Propose project structure and new database schema from the plan; get approval.~~ Done 25 Sep (plan file approved; structure and Phase 1 schema recorded in `CLAUDE.md` and `docs/schema/phase1.md`, now `docs/schema/schema.md`).
2. ~~Backend skeleton and Alembic `0001_phase1_core`~~ Done 25 Sep: 39 tables, 48 enum types created explicitly in the migration, append-only triggers on `events` and `audit_log`, upgrade → downgrade → upgrade verified by `tests/integration/test_migrations.py`; seed creates STATE / CENTRAL / AG offices, GAHC01 and the operator account. NAPIX integration layer (`backend/aslms/integration/napix/`: crypto with the Subscriber Manual known-answer test, client with token/envelope/rate limit/retry/call hook, HC adapter implementing `CourtSource`) and the `aslms napix-check` CLI are written and tested offline against a mocked gateway (25 tests green). **Pending: run `aslms napix-check` with the real credentials** (overview → state → bench → case type → causelist bench/details → show causelist → CNR → current status → show business → order); it saves each decrypted response under `docs/specs/napix/hc/samples/` (git-ignored) and answers the five open points above.
3. Compile the initial code-to-department mapping, name patterns and office list (from cause lists and department input).
4. Phase 1 build: integration layer, daily data cycle, cause-list parser (cross-check), department mapping + recommend/claim inbox, case tracking, orders archive, case document upload with virus scan, specific-date alerts, search, case detail page, administration, auth (local accounts + OTP) and RBAC with visibility tiers, in-app + email notifications, dashboard, Next.js frontend per the current UI screens.
5. SourceTrace connector behind an interface (endpoints pending) — needed from Phase 2.
3b. Phase 2 backend (custody, requests, stages, notes trail, SourceTrace ingestion tracking) and the Phase 3 assistant storage built and tested (26 Sep); 70 tests. Deployment: production compose with nginx, PgBouncer, ClamAV, Prometheus/Grafana, exporters and nightly backups.
3a. Phase 1 backend built and tested (26 Sep): daily cycle, parser, scoring and inbox, auth with OTP, scope in SQL, documents with virus scan, orders and next dates, alerts and notifications, search with NAPIX fallback, dashboard, reports, administration, audit; 63 tests.
- Open: GHC website URL template unverified; PDF spec not yet in the repo; NAPIX live test pending (`NAPIX_ENABLED=true`, then `aslms napix-check`).

## Milestone DB-1 — pre-migration baseline (29 Sep 2026, DB_STANDARD v1.2 §12.2 step 5)

Recorded before any change of this milestone, from the running stack (`postgres:16`, volume `pgdata_v2`,
alembic head `0003`, 49 application tables + `alembic_version`). The owner confirmed the data is test data.

**How the data was produced.** NAPIX was never reached (`NAPIX_ENABLED=false`; the two calls of 26 Sep were
rejected, see the build decisions above). Everything came from the cause-list PDFs on disk under
`data/causelists/DD-MM-YYYY/` through `LocalDirSource` (files whose names contain notice, roster, sitting,
swearing or circular are skipped), with first-sight fetches and order downloads skipped:

| # | When (UTC) | Command | Folder dates | Result |
|---|---|---|---|---|
| 1 | 26 Sep 15:47 | `aslms cycle --date 2025-09-01`, then `--date 2025-09-02` | 2 | both `partial` (one NAPIX failure each; the master switch was added right after) |
| 2 | 26 Sep 16:17 | `aslms backfill --start 2026-07-27 --end 2026-08-05` | 8 | succeeded |
| 3 | 27 Sep 16:18 | `aslms backfill` (from the earliest folder) | 162 (2024-08-01 … 2025-05-01) | interrupted at 2025-05-02 by the Docker rework (its `job_runs` row is still `running`; nothing of that date was committed) |
| – | 27–29 Sep | beat `daily-cycle-*` for 2026-09-27 … 2026-09-30 | 0 | no folders for those dates; ingested nothing |

Seed: `aslms seed` (STATE, CENTRAL, AG; GAHC01; `admin@aslms.local`) and the demo data
(`aslms seed-demo` on 26 Sep before batch 2, again through `aslms bootstrap --demo` on 27 Sep, which also
ran `rescore_all`): 15 demo offices, 22 counsel codes, 7 name patterns, 4 keywords, 9 demo accounts. One
account was created by hand (`nayan.semt@gmail.com`, dept_admin, SEC-EDU).

Of the 449 folder dates on disk (1,791 PDFs), 172 were ingested (518 lists: 167 daily, 177 supplementary,
165 lawazima, 2 vacation, 7 other); the 277 dates from 2025-05-02 to 2026-07-24 were never processed.

**Manual actions through the portal** (not reproduced by ingestion): 1 claim (`GAHC010185692025` by SEC-EDU
on 26 Sep 16:55 UTC), 4 custody moves, 1 request with 2 messages, 2 stage changes, 7 notes with 2
attachments, 3 uploads (1 court filing, 2 internal), 2 assistant conversations, 15 sign-ins.

**Gate step 5 numbers.**

| Measure | Now | Expected after the rebuild (no manual claim) |
|---|---|---|
| cases | 49,568 (12 provisional; all `first_seen_source = causelist`) | 49,568 |
| causelist_entries | 126,036 (all `pdf_parse`; 126,022 resolved, 14 provisional) | 126,036 |
| recommendations by band | high 10,915 (10,914 recommended + 1 claimed); medium 0 | high 10,915, all recommended |
| unclaimed pool (cases with no active ownership) | 49,567 | 49,568 |
| case_office_scores | 10,932 rows over 9,025 cases | 10,932 |

**Every table, for gate step 7 (idempotency).** Rows that only manual actions or sign-ins produce are marked *m*.

| table | rows | table | rows | table | rows |
|---|---|---|---|---|---|
| alerts | 3 *m* | case_types | 0 | notifications | 6 *m* |
| assistant_conversations | 2 *m* | cases | 49,568 | office_keywords | 4 |
| assistant_messages | 6 *m* | causelist_entries | 126,036 | office_name_patterns | 7 |
| audit_log | 31 *m* | causelist_reconciliations | 0 | office_watchlist | 0 |
| benches | 0 | causelists | 518 | offices | 18 |
| case_acts | 0 | counsel_codes | 22 | orders | 0 |
| case_advocates | 245,087 | courts | 1 | otp_codes | 15 *m* |
| case_hearings | 126,000 | custody | 1 *m* | ownership_transfers | 0 |
| case_links | 22,630 | custody_history | 4 *m* | recommendations | 10,915 |
| case_note_attachments | 2 *m* | digests | 0 | refresh_tokens | 15 *m* |
| case_notes | 7 *m* | document_text | 0 | request_messages | 2 *m* |
| case_office_scores | 10,932 | documents | 521 (518 cause lists + 3 *m*) | requests | 1 *m* |
| case_ownership | 1 *m* | events | 335,173 (≈ 22 *m*) | source_failures | 4 |
| case_parties | 0 | job_runs | 191 | sourcetrace_ingestions | 0 |
| case_snapshots | 0 | master_sync_runs | 0 | user_notification_preferences | 3 *m* |
| case_stages | 2 *m* | napix_call_log | 2 | users | 11 (10 seeded + 1 *m*) |

Events by type: next_date_extracted 125,998; listed 111,964; case_created 49,569; case_linked 22,630;
listed_supplementary 14,069; recommendation_made 10,915; source_failed 4; the rest are manual.

**Reproduction after the rebuild** (`docker compose down -v && docker compose up -d --build`; `init` runs
`alembic upgrade head` and `aslms bootstrap --demo`, so the demo mapping exists before ingestion), in the
original order:

```bash
docker compose exec api aslms backfill --start 2025-09-01 --end 2025-09-02
docker compose exec api aslms backfill --start 2026-07-27 --end 2026-08-05
docker compose exec api aslms backfill --start 2024-08-01 --end 2025-05-01
```

Differences that are expected and are not drift: batch 1 originally ran through `cycle` (alerts raised) and
before the demo codes existed, so its recommendations came from the later `rescore_all`; `job_runs`,
`source_failures` (the two NAPIX rows) and everything marked *m* are not reproduced. Any other difference in
the step-5 numbers is a regression to explain before anything is changed.

## Build decisions (29 Sep 2026, Milestone DB-1 — DB_STANDARD v1.2)

Executed §11 steps 1–7, one commit per step (`DB-1 step N` in the log), after the baseline above.

- **Fresh migration history.** `0001_phase1_core`, `0002_ownership_unit` and `0003_phase2_workflow` are replaced by
  one `0001_core` (67 tables). The baseline data was rebuilt from the same cause-list PDFs (gate step 5).
- **Code sets stay Python enums in the ORM.** The eight `ref_*` columns are `varchar(40)` with a foreign key, mapped
  with `sa.Enum(native_enum=False)`, so services, tests and the API keep the enum members; only the storage changed.
  A ninth set, `ref_record_type`, backs reference numbers. The test database fixture seeds the code sets after
  every truncate, because no row can be written without them.
- **Reference numbers in URLs.** `/` in `ASLMS/GOA/CASE/2026/000001` cannot travel in a path segment, so the API also
  accepts the same number with `-` (`ASLMS-GOA-CASE-2026-000001`); office codes may contain `-`, so the number is
  parsed from the right (type, year, serial are the last three parts). `resolve_case_ref` takes an id, either
  form of the number, or a CNR, and every `/cases/{case_ref}` route uses it.
- **Two master mixins.** `MasterMixin` (`is_active`, `deactivated_at`, `valid_from`, `valid_to`) on the versioned
  organisation masters (`offices`, `designations`); `DeactivateMixin` (the first two) on the other masters, which
  the standard does not version.
- **Designations.** `users.designation_id` points at the master; `users.designation` keeps the text shown at write
  time (author snapshots freeze it), and stays free text for designations not yet in the master.
- **LGD codes are not guessed.** `states` and `districts` are seeded by name (Assam, LGD 18, and its 35 districts;
  Sribhumi for the former Karimganj). The LGD district codes could not be fetched (the LGD and data.gov.in portals
  refuse automated access) and are entered under Administration when supplied; the NAPIX district master fills
  `ecourts_code` through `master_sync`, which now also syncs states and acts (act master added to the API map).
- **Creation cycle.** `offices.created_by` → `users` and `users.office_id` → `offices` (and `users` ↔
  `designations`) form a cycle; the fifteen audit foreign keys are declared `use_alter` and the migration adds them
  after the tables (SQLAlchemy omits `use_alter` keys from a single-table CREATE, so the post-processor emits them).
- **Roles.** `aslms_owner` (NOLOGIN, granted to the migrating user), `aslms_app` and `aslms_readonly` are created by
  `0001_core` only if absent (roles are cluster-wide) with passwords from `ASLMS_APP_PASSWORD` /
  `ASLMS_READONLY_PASSWORD`; downgrade revokes their privileges in the database (`DROP OWNED BY`) and leaves the
  roles. Compose runs the API and workers as `aslms_app`, `init` and PgBouncer's pool credentials follow; the
  nightly backup adds `pg_dumpall --roles-only`.
- **Alerts allocate a number only when new.** The daily generator looks the dedupe key up before inserting, so
  re-runs do not burn serials (gaps are allowed, but not one per existing alert per day).
- **`closed_at`** is set when a case is first seen disposed (CNR or Current Status); "owner closure" has no
  separate action yet.
- **`other` document type** is grouped as `court_filing` in `ref_doc_type`; the uploader still says whether an
  `other` file is internal, as before.
- **Dossier fixture.** `tests/fixtures/cnr_dossier_shape.json` carries the documented field names of every §10
  block but is constructed, not recorded; the live `aslms napix-check` replaces it.
- **Party history.** The dossier apply upserts parties on (case, role, party_no) and marks the missing ones
  `is_current = false`; advocates are matched to the `advocates` master only when a bar registration number is
  known (none in the current dossier fields).
- **Deletion.** No service deletes any more; the four mapping DELETE endpoints deactivate and return the row.
  Documents have no delete endpoint; `archived_at` is the retirement column for when one is needed.
- Open: the real dossier field names (live test), the LGD codes, PostgreSQL schemas per bounded context (§9,
  revisit with Phase 3), retention/archive policy (§6, policy owner to confirm).

## NAPIX live-test basis (29 Sep 2026, product owner)
- **Three foundational documents govern NAPIX testing and integration:** eCourts Open API Specifications NAPIX
  v1.3 (22.04.2025), High Court Open API Specifications v1.0 NAPIX (07.09.2023) and the NAPIX Subscriber Manual
  v1.5 (22.04.2025). Where they differ from the gateway JSON stubs or the earlier Postman collection, these win.
- Points taken from them for the Postman test: token URL is `…/nic/ecourts//oauth2/token` (double slash, Subscriber
  Manual Annexure A); token lasts 1 hour; Basic Auth username/password = the NAPIX app's **Key/Secret**; the
  header `Content-Type: application/x-www-form-urlencoded` is set explicitly; `Authorization` must be exactly
  `Bearer <token>` (no newline); SSL verification is switched off in Postman per the manual (test only — the
  backend keeps verification on); an app must be subscribed to the API product before calls succeed (631 otherwise).
- **First live result (29 Sep, Postman, dept_id `itdepartment-as`).** Token call succeeds. Overview GET returns
  HTTP 200 from the eCourts backend (cookie path `/high_court`, domain `api.ecourts.gov.in`) with an encrypted
  `{"status": …}` body of 48 bytes that does **not** decrypt with the issued Authentication Key (not as text key,
  not in any obvious encoding; even CBC blocks 2–3 stay unreadable, so it is the key, not the IV). Request
  encryption was verified against the Subscriber Manual known-answer test. Open: whether the HC backend holds a
  different key for this dept_id (HC spec §3: key issued "by e-Committee or respective High Court"); next test is
  the SM's own DC District call (`state_code=27`) to tell a DC key from an HC key.
- **Key diagnosis (29 Sep, 13:00–13:05 IST).** (A) DC District `state_code=27` → gateway 401 "Cannot find valid
  subscription" (app not subscribed to the DC product; no key information). (B) HC Bench Master `state_code=6` →
  HC backend `626 INVALID_TOKEN` in plain text, with request_str/request_token verified. (C) Overview with
  `request_str=` blank → the same encrypted status as the first call, byte for byte (deterministic, so it is a fixed
  error message under a key we do not hold). 626 rather than 627 means the dept_id is recognised. Conclusion: the HC
  backend holds a different Authentication Key for `itdepartment-as`; raised with e-Committee / Gauhati HC CPC.
  Transaction IDs: e0b5ce896abbb685935bdd85 (B), e0b5ce896abbb6c4936065a5 (C), e0b5ce896abbb6670976b793 (A).

## NAPIX integration layer — design against the live notes (1 Oct 2026)
- `docs/napix_integration_design.md` fixes the target shape of `backend/aslms/integration/napix/` from
  `docs/napix_integration_notes.md`: variable names follow the notes (`NAPIX_BASE_URL`, `NAPIX_EST_CODE`; the old
  `NAPIX_BASE` / `NAPIX_HC_EST_CODE` stay accepted as aliases for one release; `NAPIX_AUTH_KEY_MODE` is dropped,
  the key is trimmed UTF-8 text cut or zero-padded to 16 bytes); the token URL keeps the manual's `//oauth2/token`;
  no-input APIs encrypt the empty string; the gateway's `httpCode` body and 631 are a `NapixGatewayError`; 626 /
  627 are `NapixAuthError` and are no longer retried; the token is cached per process and mirrored in Redis;
  the limiter reads `X-RateLimit-*`. Only `.env.example` changed with the design; the code follows after approval.
- Verified on 1 Oct: the Authentication Key now in `.env` decrypts both samples in `docs/specs/samples/` and their
  `response_token` verifies; the notes' `HMAC("")` vector reproduces. The 29 Sep key problem is resolved.

## Full system reset (1 Oct 2026, product owner)
- The owner asked for a full system reset with the new database design. Decisions: the September build (Phase 1
  and 2 backend, Next.js portal, infra, the DB-1 migration `0001_core`, 89 tests) moves to
  `D:\Dev Workspace\ASLMS-legacy\v3-sept-build` as reference only, like v1 and v2; the workspace keeps the documents;
  git history is kept (one reset commit); the rebuild starts from `docs/DB_STANDARD.md` v1.2 and
  `docs/schema/schema.md` as the approved design, with no new schema proposal round; the first module is the NAPIX
  integration layer per `docs/napix_integration_design.md`, followed by the live `napix-check`.
- **Every NAPIX field is kept** (owner). The gateway stubs in `docs/specs/napix/hc/` define only the envelope, so
  field names come from the live samples and the e-Committee PDF specifications. Two layers guarantee coverage:
  every response is stored verbatim as JSON, and a field inventory built from the samples (`aslms napix-fields`
  → `docs/specs/napix_field_inventory.md`) is mapped field by field in a coverage table added to `schema.md`
  before migration 0001; a test fails on any inventoried key path without a home.
- The DB-1 acceptance gate stays recorded as it ended: steps 1–4 and 6 passed, step 5 reproduced every count but
  nine recommendations and 71 advocate rows, traced to the baseline's first two dates having been ingested from
  uncommitted code on 26 Sep; steps 7–10 were not run because the build was reset instead.
- Still open from before: the LGD district codes, the SourceTrace API shapes, the NAPIX DC specification, the
  three NAPIX PDF specifications to be added under `docs/specs/pdf/`.

## Deployment target for the pilot (1 Oct 2026, product owner)
- The pilot / PoC runs on the owner's local machine only: one Docker Compose stack (`compose.yml`) with Postgres,
  PgBouncer, Redis, API, workers, beat, frontend and monitoring on one host.
- The later on-premise layout (a data VM with PostgreSQL, PgBouncer and the document store; a stateless app VM
  with Docker Compose) is deferred, not designed now. To keep that move a configuration change, the pilot code
  must: take every connection from `.env` (`DATABASE_URL`, `ASLMS_MIGRATE_URL`, `REDIS_URL`, storage settings),
  never hard-code container hostnames; reach stored files only through the storage interface; keep Postgres and
  the document store as the only stateful services, on named volumes.

## NAPIX live test (1 Oct 2026, `aslms napix-check`, 14 APIs verified)
- The Authentication Key issued for `itdepartment-as` now decrypts every response; 38 live calls, all verified
  against `response_token`. Facts recorded in `docs/napix_integration_notes.md` §1–§9 and the field lists in
  `docs/specs/napix_field_inventory.md` (142 paths across 14 APIs; samples in `docs/specs/samples/`).
- **Cause List Details returns list metadata, not case rows** (`bench, bench_id, causelist_id, cause_list_type`):
  the cause-list PDF (Show Cause List, a Base64 PDF in a JSON string) stays the source of entries and the parser
  stays primary, as the plan allowed for.
- **`NAPIX_STATE_CODE` is 18**, not 6: the state master is a list of High Courts (18 = Gauhati); 6 returned
  Chhattisgarh's bench and Haryana's districts. Bench master: `GAHC01` Principal Seat, `GAHC02` Kohima, `GAHC03`
  Aizawl, `GAHC04` Itanagar.
- **Current Status is a POST with the parameters in the query string**; a form or JSON body is refused by the
  gateway (400). The notes' earlier "form body" line was wrong and is corrected.
- Search by CNR is `/hc-cnr-api/CNR` (`/cnr` is a gateway 404); a transient HTTP 500 "URL Open error" is retried.
  The token response carries `expires_in` 3600.
- The district master's names are eCourts spellings (`Kamrup(M)`, `Sibsagar`, `Karimganj`, `Baska` beside `Baksa`,
  and non-districts `CBI`, `NIA`, `C/O 99 APO`); the LGD-coded `districts` master keeps its own names and maps
  the eCourts code by name.
- Not sampled yet: a pending case's dossier (IAs, objections, hearings in progress). The disposed sample dossier
  already shows 70 field paths, including `lower_court_*`, `trial_lower_court_*`, `pet_legal_heir`,
  `res_legal_heir`, `fir_no`, `police_st_code`, `uniform_code`, `document_details.*`, `category_details.*`.

## NAPIX quota measured (1 Oct 2026, `aslms napix-probe-rate`)
- 36 Overview calls at 20-second intervals: `X-RateLimit-Remaining` fell by one per call and never reset in 12
  minutes; the morning live walk (about 50 calls, 12:20–12:35) was no longer counted at 13:07. The quota is
  **1,000 calls per clock hour**, reset on the hour. Settings `NAPIX_RATE_WINDOW_SECONDS=3600` and
  `NAPIX_RATE_RESERVE=150` (calls kept for the daily cycle; the load queue stops pulling below it).
- Budget: about 23,000 calls a day, so the dossier load of roughly 100,000 cases listed since January 2025 takes
  four to five days of continuous running. A higher plan from e-Committee changes only the two settings.
- Past cause-list dates are served by NAPIX (2025-01-06: 22 benches; 2025-06-02: 24 benches), one PDF per
  (bench, list) per date, so the historical load runs through NAPIX with the website PDFs on disk as fallback.

## Migration 0001 and seed (1 Oct 2026)
- `backend/migrations/versions/0001_core.py` builds the whole approved design: 73 tables (`schema.md` 67 plus the
  addendum's `napix_responses`, `high_courts`, `causelist_bench_days`, `case_transfers`, `case_writ_info`,
  `fetch_queue`), 51 native enum types, `uuid_generate_v7()`, `set_updated_at()` on the 50 mutable tables,
  `aslms_forbid_change()` on `events`, `audit_log`, `case_notes`, `custody_history`, `case_stages`,
  `COMMENT ON TABLE 'class=…'` everywhere, roles `aslms_owner` / `aslms_app` / `aslms_readonly` with the §8 grants
  (`aslms_app` cannot DELETE from `cases`, cannot UPDATE the append-only tables; DELETE only on the eleven cascade
  tables). Upgrade → downgrade → upgrade is a test; so is "no autogenerate diff between the database and the
  models".
- Autogenerated from the model modules (`backend/aslms/domain/`), then post-processed once: enum types are created
  up front (three are shared by two tables), the 33 `use_alter` foreign keys (the `users` ↔ `offices` ↔
  `designations` cycle, `causelists.document_id`, `custody` links) are added after all tables, and the standard's
  functions, triggers, roles and grants appended. The migration holds static literals only and never imports the
  models.
- Role passwords come from `.env` (`ASLMS_APP_PASSWORD`, `ASLMS_READONLY_PASSWORD`); unset leaves the role without
  a login until an administrator sets one. Never logged.
- `aslms seed` (idempotent, keyed by code): the nine `ref_*` sets from the enums (stage phases, document groups,
  default alert severities and tracking-card events are seed data, editable under Administration); 18 Secretariat
  designations (a standard set; the owner's list replaces it when provided); Assam (LGD 18) with its 35 districts
  by current name, `ecourts_name` set where the NAPIX master spells differently (`Kamrup(M)`, `Sibsagar`,
  `Karimganj` for Sribhumi), LGD district codes left empty until entered; the Gauhati High Court (NAPIX state code
  18) with `GAHC01`–`GAHC04` from the verified bench master; the root office `GOA` (Government of Assam, kind
  state), which allocates `ref_no` for cases the system creates before any department claims them. No users, no
  department offices, no counsel codes: those are Administration data.
- Compose (`compose.yml`): `postgres` (16, host port 5433), `redis`, and `init` (builds `backend/Dockerfile`,
  runs `alembic upgrade head && aslms seed`); `docker compose up -d` is the one command. PgBouncer, the API,
  workers and the frontend join as they are built. Tests needing a database use `aslms_test` on the same server
  and skip when it is down.

## Cause-list parser and load pipeline, stage 1–3 (1 Oct 2026)
- **Both PDF kinds carry the CNR.** The NAPIX Show Cause List PDF and the website lists come from the same
  generator; the case-number cell of every entry is a hyperlink `…getcasedetails.php?cino=<CNR>`. The parser
  (`backend/aslms/parsing/causelist_pdf.py`, written new) takes the CNR only from that link, never from text.
  Entries without a link (pages the court published unlinked) are provisional cases keyed by the printed number
  and resolved later through Search by Case Number.
- Layout facts the parser relies on are listed in its module docstring. Three were found only by sweeping all
  1,323 website PDFs on disk (43,094 pages, 318,572 entries, 99.9 % with a CNR): rows printed on a horizontally
  scaled grid under an unscaled header (each entry carries its own scale, read from its case number's
  x-position); a respondent named `THE GAUHATI HIGH COURT AND 9 ORS` (the masthead is recognised only with its
  sub-title on the next line); consolidated lists without a court block. Lok Adalat, production and
  consolidated lists parse as `list_type = other` with the printed type kept.
- `causelist_entries.sr_no` is the entry's position in the list (the stable key); `printed_sr_no` is the serial
  as printed, absent on connected matters listed under `WITH`.
- **Masters:** the state and bench masters wrap their rows in one named key (`state`, `benches`); the act master
  is keyed by `(national_act_code, name)` (migration 0002, see the coverage addendum §E). District rows from
  NAPIX attach to the seeded district by name or eCourts alias (`Kamrup(M)`, `Sibsagar`, `Karimganj`, `Biswanath
  Chariali`, `South Salmara`); spellings with no seeded counterpart (`Baska`, `Mongoldoi`, `N C Hills`, the
  agencies `CBI`, `NIA`, `C/O 99 APO`) become their own rows under Assam, as the court uses them.
- **Pipeline:** `fetch_queue` rows are claimed with `FOR UPDATE SKIP LOCKED`; kinds and `ref` formats are in
  `backend/aslms/services/queue.py`. The runner (`services/runner.py`) stops pulling when the gateway's
  remaining quota is below `NAPIX_RATE_RESERVE`; every attempt is logged in `napix_call_log` and every JSON
  response kept in `napix_responses`; PDFs go to `documents` through the storage service
  (`STORAGE_DIR/<sha256[:2]>/<sha256>.pdf`). A cause-list day is NAPIX first and the website PDFs on disk
  (`CAUSELIST_DIR/<dd-mm-yyyy>/`) when the gateway has no benches for the date. `apply_dossier` writes every
  §C path; child rows are keyed by their natural keys and never deleted (parties and advocates that leave the
  dossier are marked not current).
- CLI: `aslms load --from --to` (enqueue days), `queue-run`, `queue-status`, `sync-masters`, `refetch-date`,
  `refetch-case`. Current Status batches, order PDFs and the Celery schedules are the next stage.

## Pipeline stages 4–5, schedules, Compose workers; first live week (1 Oct 2026)
- **Current Status batches** (`status_batch`, ref `<date>:<n>` = the n-th block of 500 non-disposed CNRs in CNR
  order): a change in next date, last date, status, purpose, disposal date or bench updates the case, writes a
  `next_dates` row (source `current_status`) and an event (`next_date_changed`, `status_changed`,
  `case_disposed`), and queues a dossier re-fetch at the re-fetch priority.
- **Order PDFs** (`order_pdf`, ref `<CNR>|<order_no>|<date>`): queued after every dossier apply for orders without
  a document (pending cases ahead of disposed ones); Show Order → `documents` (kind order, court record,
  SourceTrace pending) → `orders.document_id`; a 628 is `not_available` and retried by the weekly sweep.
- **Schedules** (Celery beat, IST): 06:00 masters; 06:30 and 18:30 yesterday/today/tomorrow's lists; 20:00
  status batches; Sunday 02:00 the dossier sweep of every pending case and the order-PDF retry. Beat only
  enqueues; `aslms queue-worker` (the Compose `worker` service) fetches, sleeping until the next clock hour when
  the quota is below the reserve. `aslms daily-cycle` enqueues the same by hand.
- **Compose:** `worker` and `scheduler` services; `./data` is mounted at `/data` (store and the website PDFs).
  `NAPIX_ENABLED` for the worker comes from the shell that runs `docker compose up`, default off.
- **First live week (2025-01-01 … 01-07):** 4 list days (01-02, 01-03, 01-06, 01-07), 3 days without a list
  (holiday and weekend), 99 list PDFs stored, 2,078 distinct cases queued; 150 dossiers fetched in the same run
  (148 applied, 1,155 party rows, 842 order references), 174 + 152 calls. Every Show Cause List response failed
  the `response_token` check (PDFs are kept; see the notes §4). The 2025-01-01 day is `skipped`: NAPIX has no
  benches for it.
- Admin endpoints (`/admin/napix/health`, the re-fetch buttons) wait for the API; the CLI covers them meanwhile.

## User types, functions and access control (1 Oct 2026, product owner)
- **Super admin** (`super_admin`, a tenth user type): holds every function in the application and manages
  access; cannot be denied a function or disabled by anyone. The first one comes from `ASLMS_SUPERADMIN_EMAIL`
  / `ASLMS_SUPERADMIN_PASSWORD` in `.env` (created by `aslms seed`, never logged) or `aslms users
  create-super-admin`.
- **Functions** are the 42 codes of `ref_permission` (`Permission` enum; module prefix `users`, `access`,
  `admin`, `cases`, `custody`, `requests`, `stages`, `notes`, `documents`, `alerts`, `next_dates`, `reports`,
  `dashboard`, `assistant`, `audit`). The **type matrix** (`role_permissions`, one row per type × function,
  seeded from Table 1 of the plan; `access_seed.DEFAULT_MATRIX`) says what each type has; only the super admin
  switches it (`access.manage_types`). **Per-user overrides** (`user_permissions`, grant or deny, never deleted)
  sit on top. Effective functions = enabled matrix rows + grants − denies; an inactive user has none.
- **Delegation** (owner's choice): `users.create`, `users.edit`, `users.set_type`, `users.enable_disable`,
  `users.grant`, `users.reset_password` are functions like any other, so a departmental admin can hold them.
  A non-super-admin may act only on users in their own office subtree (`offices.path`), only of the types
  `dept_officer`, `directorate_user`, `standing_counsel`, `referral_reviewer`, and may grant only functions
  they hold themselves. Every change is audited (`audit_log`) and raises `user_created` / `user_updated` /
  `access_changed`.
- The `referral_reviewer` type (in the approved list, absent from Table 1) is seeded with the reviewing
  functions of an officer without ownership or custody; the owner can adjust the matrix.
- Migration 0003; schema.md groups 0 and 1 extended first. Passwords are argon2id; the CLI (`aslms users …`,
  `aslms access …`) acts as the super admin named in `.env`. The API slice (login, me, user and access
  endpoints) follows in the same step.

## API slice: sign-in, users and access (3 Oct 2026)
- FastAPI application (`backend/aslms/api/`): `POST /auth/login` (argon2 check, audited), `POST /auth/refresh`
  (rotating refresh tokens stored hashed in `refresh_tokens`), `POST /auth/logout`, `GET /me` (the user and the
  effective functions), `GET/POST /admin/users`, `GET/PATCH /admin/users/{id}`, `…/enable`, `…/disable`,
  `PUT …/type`, `POST …/password`, `GET/PUT …/permissions/{function}`, `GET /admin/permissions`,
  `GET/PUT /admin/access/types/{type}/{function}`, `GET /admin/offices`. Access tokens are 30-minute HS256 JWTs
  signed with `ASLMS_JWT_SECRET` (32+ characters; the API refuses to start without it).
- Every endpoint resolves the caller's functions on the server (`require(Permission)`), lists are filtered to
  the caller's office subtree unless they hold `cases.view_all`, and every write goes through
  `services/access.py`, so the API cannot bypass the delegation rule. Compose gains the `api` service on port
  `API_HOST_PORT` (8000). OTP sign-in and notification preferences remain for a later step.

## The agent team (4 Oct 2026, product owner)
- Development becomes a team process run by specialised agents inside Claude Code, defined and versioned in
  the repository: `architect`, `developer`, `tester`, `reviewer`, `scribe`, `integrator`
  (`.claude/agents/*.md`), the slash commands `/team-cycle`, `/team-design`, `/team-approve`, `/team-status`,
  `/team-review` (`.claude/skills/`), and one orchestrating workflow (`.claude/workflows/team-cycle.js`).
- Owner's choices: one human gate (the design note of each backlog item is approved with `/team-approve`;
  build, test, review, docs and merge then run unattended, pausing only when a rule or an API field is
  missing); the backlog lives in `docs/backlog.md`; each feature is built on `feature/<slug>` and
  squash-merged locally after tests and review (no git remote yet; `github-and-ci` is a backlog item).
- Guardrails enforced by hooks rather than prompts (`.claude/settings.json`, `.claude/hooks/guard.py`): no
  access to `.env` files other than `.env.example`; applied migrations cannot be edited; the NAPIX master
  switch cannot be turned on in a configuration or code file; nothing is written to, copied or imported from
  `ASLMS-legacy`; every edited Python file is linted and formatted. `.claude/` is now versioned (only
  `settings.local.json` and `worktrees/` stay ignored).
- Artefacts: `docs/team/README.md` (how it works), `docs/team/definition-of-done.md`,
  `docs/team/design-template.md`, `docs/design/<slug>.md` per feature, `docs/reports/<date>-<slug>.md` per
  cycle, `backend/tools/docx_text.py` to read the plan. Continuous operation is `/loop 45m /team-cycle` while
  a session is open; a server-side scheduler needs the remote and CI.

## Cases API: visibility, search, case detail, search the court (2026-10-04)

**What was built** (design: docs/design/cases-api.md, approved 2026-10-04)
- Migration 0005 (by hand, `compare_metadata` diff empty): SQL function `aslms_case_search_vector(case_id)`, GIN
  index `ix_cases_search_vector_gin` and expression index `ix_cases_case_no_compact`. No new table, column or
  permission function.
- Services: `services/visibility.py` (one rule as named SQL bases: `state`, `owner`, `recommended`, `pool`,
  `allotted`, `custody`, `request`, `counsel`; used for lists in SQL and for one case in `can_view_case`);
  `services/case_search.py` (`parse_query` auto-detection of CNR, case number, ref number, party, advocate;
  word search through `search_vector`; the visible list); `services/case_detail.py` (overview, parties,
  hearings, orders, listings, links and two-level graph, timeline); `services/court_search.py` (shared dossier
  fetch, searches by CNR, case number and party name, `fetch-court`, quota guard, audit);
  `services/cases.py::refresh_search_vector`, called after every dossier, cause-list and court-search store.
- API (`api/routers/cases.py`): `GET /cases`, `/cases/search`, `/cases/{ref}`, `/{ref}/parties | hearings |
  orders | listings | links | links/graph | timeline`; `POST /cases/search-court` and `POST
  /cases/{ref}/fetch-court` (function `cases.search_court`). Reading needs `cases.view_scope` or
  `cases.view_all` (new dependency `require_any`).
- CLI: `aslms cases reindex-search`, `aslms cases show`.
- Settings (`.env`): `NAPIX_SEARCH_FLOOR=50`, `NAPIX_SEARCH_PER_USER_HOUR=30`,
  `NAPIX_SEARCH_TIMEOUT_SECONDS=60`.
- Tests: `tests/unit/test_case_search_parse.py`, `test_napix_crypto.py` (extended); `tests/db/test_case_visibility.py`,
  `test_case_search.py`, `test_case_detail.py`, `test_court_search.py`.

**Decisions** (reasons in the design note)
- Visibility is one rule written once; a department that transferred a case away stops seeing it unless it
  stayed as a watcher (decision 3). Department-wide holders of `cases.claim` read the full detail of pool
  cases; officers and directorate users do not. The standing-counsel rule from the 26 Sep log is kept.
- Search shows a summary of any non-merged case, marked `visible` or not, with owner office, pool status and
  `claimable`, so a department can find and claim a case; opening a case it cannot see answers 404 (decision 4).
- Court search is synchronous through the NAPIX layer. CNR and case-number searches return the local case or
  fetch its dossier at once; a party-name search stores and scores every hit without fetching dossiers (a
  button, `fetch-court`, fetches one on demand). Every attempt that reached the gateway is audited
  (`case.search_court`); reading cases is not audited.
- Quota guard: refused when the remaining hourly quota is below 50 calls; 30 court searches per user per hour;
  both are `.env` settings (the numbers are the architect's proposals, accepted at approval).
- A CNR search creates the case row only after the court answers with that CNR; `not_found`, failure or
  time-out leave no case, event or queue item (review fix). Party names are limited to letters, digits, spaces
  and `. , ' & ( ) / -`, enforced in the schema, the service and `build_plain` (which refuses `|` and `=`).

**Deviations**
- NAPIX Search by Advocate Name and by Filing Number are deferred (decision 12, scope): no live sample of
  their fields. Both are searched locally meanwhile. Backlog row 21.
- The developer's smaller deviations (hand-written migration 0005, `access_basis` listing every applicable
  basis, `match` naming the field, `dossier_status` on every search item, `fetch-court` 409 `already_fetched`
  on a CNR held by another case, `q` under 3 characters 422 or 400, the runner raising `NapixNotFound` for an
  empty dossier) are items 1-16 of the design note's Deviations section.

**Left for later**
- NAPIX search by advocate and filing number (row 21); merging a provisional case with the case holding its
  resolved CNR; order PDF download and per-document visibility (`documents-uploads`); alerts on new cases found
  by search (`alerts-notifications`); the portal screens (`portal-cases`).
- Verification against the loaded January 2025 days and a live CNR search (design "Verification") is run by the
  integrator with Compose up, the switch set for that run only.

## Design approvals
- 2026-10-04 — offices-admin: approved by the owner as written (docs/design/offices-admin.md)

## Offices administration (2026-10-04)
Built on `feature/offices-admin` from `docs/design/offices-admin.md` (approved 2026-10-04). Tests and review passed.

**What was built**
- No table or column added; no migration. The new function `admin.designations` (43rd in `ref_permission`)
  is seeded by `aslms seed`; the default matrix enables it for no type (the super admin holds it by definition).
- `backend/aslms/services/offices.py`: create, update, deactivate and reactivate offices; placement rules
  (state root only seeded; department, central and advocate_general under state; directorate under department;
  unit under department, directorate, central or advocate_general); immutable upper-case codes; path as the
  chain of codes from the root; deactivation refused (409 with counts) while active children, users,
  ownership or custody depend on the office; the office tree with active-user counts; first department admins;
  designation create, update, deactivate and reactivate.
- API router `backend/aslms/api/routers/offices.py` (prefix `/admin`): `GET /offices`, `/offices/tree`,
  `/offices/{code}`; `POST /offices`; `PATCH /offices/{code}`; `POST /offices/{code}/deactivate` and
  `/reactivate`; `GET` and `POST /offices/{code}/admins`; `GET`, `POST` `/designations`;
  `PATCH /designations/{code}`; `POST /designations/{code}/deactivate` and `/reactivate`. `GET /admin/offices`
  moved from `routers/access.py` unchanged in path.
- CLI `aslms offices create | list | deactivate`, acting as the `.env` super admin.
- Tests: `tests/unit/test_offices_rules.py`, `tests/db/test_offices.py`, `tests/db/test_api_offices.py`
  (including 401, officer 403, admin scope and no audit row on failures).

**Decisions (reasons in the design note)**
- Codes and kinds are immutable because codes are embedded in `ref_no`, `ref_sequences` and audit snapshots, and
  kind fixes the visibility tier. No re-parenting (it would rewrite the paths of a subtree and silently change
  who sees which case); a reorganisation is deactivate-and-create plus ownership transfers.
- Office writes need `offices.manage`; the super admin acts anywhere, a delegated holder only inside their own
  subtree and only on `directorate` and `unit`. Departments, central offices and the Advocate General's office
  are created by the super admin only.
- Designations have their own function so a department cannot edit the State-wide list.
- The first department admin is the same user row `POST /admin/users` would create (no second mechanism); only
  the super admin can create it because `dept_admin` is not delegable.
- Every write writes an audit row (`office.*`, `designation.*`, `office.admin_added`); office writes also emit
  one `config_changed` event.

**Deviations from the design note** (recorded in the note's Deviations section)
- `DuplicateCode(OfficeError)` subclass makes the 409 explicit.
- Designation codes allow underscores (`CS_SEC`, `LEGAL_OFFICER` are seeded); office codes do not.
- "Not the actor's own office" applies to the office being changed, not to the parent of a create, so a
  department admin can create `EDU-DSE` under `EDU` but cannot edit or deactivate `EDU`.
- Inactive offices on `GET /admin/offices/{code}` give 404 unless the caller holds `offices.manage`.
- `*.update` audit rows carry only the fields set; an empty update writes no row and no event.
- Deactivating an inactive office or reactivating an active one is a 400, not a silent no-op; deactivating the
  root is 400, the caller's own office 403.
- The CLI has no tests of its own (wraps the tested service); `aslms offices list` has `--root` and
  `--all/--active-only`; `create` has no `--valid-from`.
- `offices.manage` is in no type's default matrix; tests grant it with a per-user override.

**Left for later**
- Counsel codes, keywords, name patterns, watchlist (`recommend-and-claim`); OTP and self-set passwords
  (`otp-and-profile`); the portal screens (`portal-shell`); true office moves (an audited two-step feature, only
  if the Secretariat needs it); `short_name` / `sort_order` on offices if a screen needs them.
- 2026-10-04 — recommend-and-claim: approved by the owner after review (editable scoring settings, claimed cases never return to the pool, take over within the department; docs/design/recommend-and-claim.md)

## Recommend and claim (2026-10-04)
Built on `feature/recommend-and-claim` from `docs/design/recommend-and-claim.md` (approved by the owner on
2026-10-04 after review). Backlog row 2.

**What was built**
- Migration **0004_ownership_rules**: `scoring_settings` (versioned master: the five kind weights and the two
  band thresholds, one `is_current` row, never updated in place or deleted); rule `weight` columns nullable
  (NULL = the kind's setting); `case_ownership.allotted_at`, `allotted_by_user_id`, `release_reason`;
  `ownership_transfers.decision_note`, `stay_as_watcher`; the partial unique indexes (one active primary per
  case, one active row per (case, office), one active recommendation per (case, office), one open transfer per
  case, one current settings row) and the CHECKs (`weights`, `thresholds`, `current`, `release_watcher`,
  `score_range`, the rule weights). `schema.md` Group 5 rewritten as built.
- `services/scoring_settings.py` (defaults, `current`, `update` with `expected_version`, `history`,
  `seed_default` — version 1 "Plan §4.2 defaults" by `aslms seed`); `services/matching.py` (the engine: noisy-OR
  over the strongest hit per signal kind, `counsel_code` / `keyword` / `name_pattern` / `linked_case` /
  `watchlist`, department roll-up with `suggested_unit`, inline scoring from `apply_entries` and `apply_dossier`
  in a savepoint with failures to `source_failures`, `rescore_all` in batches with a `job_runs` row,
  `rescore_if_dirty`, `unmapped_codes`); `services/matching_rules.py` (counsel codes, keywords, name patterns,
  watchlist: create / update / deactivate / reactivate in the caller's subtree, weights only with
  `admin.scoring`, audit + `config_changed`); `services/ownership.py` (claim, dismiss, suggest, allot, take
  over, stop watching, transfer request / accept / decline / withdraw, each under the case row lock with audit,
  event and custody); `services/custody.py::move_custody` (minimal: `claimed`, `allotted`, `taken_over`,
  `transferred`); `services/visibility.py` (`department_of`, `claimed_conditions`, `owned_case_filter`);
  `services/inbox.py` (Recommended, Claimed Active / Disposed, the pool, Transfers, counts);
  `services/cases.py::resolve_case_ref` (id, `ref_no` in slash or dash form, CNR).
- API: `api/routers/matching.py` (`/admin/scoring-settings` GET / PUT / history, `/admin/counsel-codes` with
  `/unmapped`, `/admin/keywords`, `/admin/name-patterns`, `/admin/watchlist`, `/admin/matching/cases/{ref}/scores`);
  `api/routers/inbox.py` (`/inbox/recommended`, `/claimed`, `/pool`, `/transfers`, `/counts`);
  `api/routers/ownership.py` (`GET /cases/{ref}/ownership`, `POST /cases/{ref}/claim | dismiss | suggest | allot
  | take-over | stop-watching | transfers`, `POST /transfers/{trf}/accept | decline | withdraw`). No release
  endpoint for a primary owner.
- Functions `admin.scoring` (no type by default) and `cases.take_over` (dept head, dept admin, dept officer,
  directorate user); `cases.release` relabelled "Stop watching"; event type `case_taken_over` (tracking card);
  `seed_ref_tables` now refreshes permission labels and descriptions.
- Jobs: Celery task `aslms.rescore_if_dirty`, beat `rescore-dirty` every 15 minutes (the `scheduler` service);
  a settings save dispatches it at once. CLI `aslms rescore [--all | --case REF]`, `aslms codes unmapped`.
- Tests: `tests/unit/test_matching_rules.py`; `tests/db/test_scoring_settings.py`, `test_matching.py`,
  `test_matching_rules_admin.py`, `test_ownership.py`, `test_api_inbox.py` (`tests/db/world.py` holds the shared
  office and user world). `pytest -q`: 215 passed.

**Decisions (reasons in the design note)**
- Scores and recommendations are per Department-tier office; a rule on a directorate or unit counts for its
  department and the most specific office is kept as `suggested_unit`. Generic State codes score nothing.
- Score = 1 − Π(1 − w_kind) over the strongest hit per kind, rounded to 3 decimals; bands `high` ≥
  `threshold_strong`, `medium` ≥ `threshold_possible`. Defaults 0.950 / 0.800 / 0.750 / 0.700 / 0.400 and 0.850 /
  0.500 — **defaults the super admin edits** (`scoring_settings`, function `admin.scoring`); every score row names
  the settings version in `engine_version` (`1.<version>`).
- The engine never re-opens a department's dismissal or claim; a human suggestion may. Engine rows carry the
  `matching` system actor and write no audit rows (events and scores are their record).
- **No return to the pool** (owner review 2026-10-04): once a department has claimed a case it stays with the
  last primary owner — also after disposal — and leaves only by an accepted transfer. The pool is "cases that
  have never had a primary owner". A watcher may stop watching (`cases.release`, relabelled). This
  **supersedes** the 26 Sep sentence "release → the next primary owner" in "Custody is derived"; the custody
  reasons `released` and `returned_to_pool` do not exist.
- **Take over within the same department** (`cases.take_over`): a colleague takes a case allotted to an
  officer, no approval; the unit follows the taker; custody moves with the taker's user when the row is primary;
  event `case_taken_over` names both users for `alerts-notifications`.
- Claimed cases split Active (`pending` / `unknown`) and Disposed by the NAPIX-maintained `cases.status`; no
  second flag.
- Custody follows primary ownership only (minimal, so alerts can find a holder; `custody-workflow` adds
  requests and hand-overs on the same function).
- Rule edits take effect at the next rescore (within 15 minutes); the API says so (`applies_within_minutes`).

**Deviations from the plan, flagged for the owner**
- Plan §4.2 / CLAUDE.md state the thresholds as fixed numbers; they are now defaults the super admin can change
  (the owner edited CLAUDE.md on 2026-10-04 to say so).
- Department discovery through NAPIX Search by Party Name stays deferred (backlog row 19); it never creates a
  department.
- The developer's smaller deviations (default `?office=` for State-wide readers, the `state_party` filter in
  SQL, response fields beyond the design's table, the dispatch reported honestly) are in the design note's
  Deviations section.

**Left for later**
- The case detail and full visibility rule (`cases-api`), alerts on `recommendation_made` / `case_taken_over`
  and the other ownership events (`alerts-notifications`), requests and hand-overs (`custody-workflow`), the
  portal screens including the scoring-settings screen (`portal-cases`), department discovery (row 19).
- Verification against the loaded January 2025 days (design "Verification" steps 4–13) is run by the
  integrator with Compose up; the unmapped-codes top five goes into the cycle report.
- 2026-10-04 — cases-api: approved by the owner as written (docs/design/cases-api.md)
- 2026-10-06 — documents-uploads: approved by the owner as written (docs/design/documents-uploads.md)

## Documents and uploads (2026-10-06)

Design: `docs/design/documents-uploads.md` (approved by the owner 2026-10-06). Branch `feature/documents-uploads`.

**What was built**
- Migration 0006 on `documents` (no new table): `archive_reason`, `page_count`, index on `sha256` (the old unique
  constraint on `sha256` is dropped; one stored file may back several rows), partial unique indexes
  `ix_documents_system_sha` and `ix_documents_upload_dedupe`, and four CHECKs (`ck_documents_internal_not_sent`,
  `ck_documents_user_file`, `ck_documents_upload_case`, `ck_documents_archive_reason`). Seed: doc-group codes and the
  `counter_affidavit` label. No new function.
- Services: `filetypes` (type by content), `scanner` (clamd), `storage` (content-addressed), `documents` (upload,
  listing, detail, file, search, visibility change, archive), `text_extract`, and the document visibility rule in
  `visibility.py`. The case detail Documents tab and `counts.documents` use it.
- Endpoints: `GET /cases/{ref}/documents`, `POST /cases/{ref}/documents`, `GET /cases/{ref}/orders/{order_id}/file`,
  `GET /documents/types`, `GET /documents/search`, `GET /documents/{doc}`, `GET /documents/{doc}/file`,
  `PATCH /documents/{doc}`, `POST /documents/{doc}/archive`.
- Jobs: `aslms.extract_pending_text` (beat every 5 minutes, writes a `job_runs` row) and
  `aslms.extract_document_text` (dispatched after an upload). CLI: `aslms documents extract`, `aslms documents scan-check`.
- Compose: `clamav` service (`clamav/clamav:stable`, signatures in volume `clamdb_v3`); `api` and `worker` get the
  clamd host and the store volume. Settings in `.env.example`: `UPLOAD_MAX_BYTES`, `CLAMAV_HOST`, `CLAMAV_PORT`,
  `CLAMAV_TIMEOUT_SECONDS`, `TEXT_EXTRACT_BATCH`.

**Decisions (reasons in the design note)**
- Allowed types are decided by the file's bytes: PDF, DOCX, DOC (no macro-enabled), JPEG, PNG. Limit 20 MB
  (`UPLOAD_MAX_BYTES`), the architect's number; the plan gives none.
- Every upload is scanned by clamd before it is stored; there is no off switch. With the scanner unreachable the
  upload answers 503. Infected and disallowed files write a `document.upload_rejected` audit row.
- Uploading needs the upload function and a working relation to the case, not merely sight of it. Type, date,
  description and visibility are required (no default visibility). The same file twice to one case by one office
  is refused (409).
- Visibility: court records and `counsel_shared` to everyone on the case; `case_scope` to everyone but standing
  counsel; `private_to_office` to the office, its department head and admin, and the uploader; State-wide readers
  see all.
- SourceTrace: internal documents are never sent (CHECK in the database); a court filing kept `private_to_office`
  is not queued until widened.
- Text is extracted in the background from PDF and Word only; no OCR, so scanned PDFs, images and `.doc` files get
  `text_status = none`. The content search respects visibility.
- No delete. After upload only visibility (audited) and archiving with a reason change; no unarchive. Downloads of
  uploaded documents are audited.

**Deviations (the developer's ten are numbered in the design note's Deviations section)**
- The 413 check is an HTTP middleware (`upload_size_guard`) because FastAPI parses the multipart form before any
  endpoint code runs.
- `{doc}` and `{ref}` in a path use the dash form of a `ref_no`, as in the cases API.
- The content search skips archived documents; the Documents tab lists uploads and order PDFs, not note
  attachments (`custody-workflow` owns those).
- The seed sets the `counter_affidavit` label on insert only.
- Migration 0006 was written as a new file after the autogenerated scaffold was removed (the repository guard
  treats every file in the versions directory as applied).

**Points the owner was asked to check at approval**: the 20 MB limit; standing counsel not seeing `case_scope`
documents; no OCR; ClamAV required to test uploads locally.

**Left for later**
- OCR (backlog row 23); reverse-proxy body limit and an EICAR test through Compose (row 24).
- Note attachments and their per-note visibility (`custody-workflow`); the SourceTrace ingestion of court records
  and filings (`sourcetrace-connector`); alerts on a new document (`alerts-notifications`); the upload screens
  (`portal-workflow`).
- 2026-10-06 — alerts-notifications: approved by the owner as written (docs/design/alerts-notifications.md)

## Alerts and notifications (2026-10-06)
Branch `feature/alerts-notifications`; design `docs/design/alerts-notifications.md` (approved 2026-10-06); migration 0007.

**Built**
- Tables (migration 0007): `alerts` gains `office_id`, `data` jsonb, `closed_at`, `closed_by_user_id`, two CHECKs and indexes; `notifications` gains `severity`, `attempts`, `next_attempt_at` and the outbox index; `digests` gains its sending state. `ref_alert_kind` gains `ownership` and `new_document` (seed only). Details in `docs/schema/schema.md` group 7.
- Services: `alert_rules` (severities, keys, preference rules, rendering), `alerts` (raise with dedupe and ALR allocation, event scan, date sweep, acknowledge / done, readers filtered by visibility in SQL), `recipients`, `notifications` (in-app and e-mail rows, sender with retries, daily digest, preferences), `mailer` (Mailtrap API, SMTP, console, recording; chosen by `MAIL_BACKEND`), `calendar`.
- API: `/alerts` (list, counts, by reference, acknowledge, done, read), `/cases/{ref}/alerts`, `/calendar`, `/me/notification-preferences`. `alert_raised` joins the case timeline.
- Jobs: `aslms.alerts_scan_events` (5 min), `aslms.alerts_sweep_dates` (hourly at :10), `aslms.notifications_send` (2 min), `aslms.digests_build` (08:00 IST). CLI `aslms alerts run / send / digest / status / test-mail`. Settings in `.env.example` (mail, `ALERT_*`, `NOTIFY_*`, `REQUEST_DUE_SOON_DAYS`, `PORTAL_BASE_URL`).

**Decisions (reasons in the design note)**
- Two generators (event scan over a time window, date sweep), idempotent through `dedupe_key`; history is never back-filled (first scan starts at now minus the overlap; only recent orders and dispositions alert).
- Case alerts only for cases with an active owner or watcher; recipients are custody holder, owner and watchers, always filtered by visibility. Recommendation alerts only for strong matches of pending cases.
- Default delivery: in-app always; critical alerts e-mailed at once, the rest in the 08:00 IST digest; SMS refused until a gateway exists.
- Mail content carries title, case number, CNR, court, date and a link; never note text or internal document names.
- `/calendar` added here as plan section 5.5 requires.

**Deviations (thirteen, numbered in the design note's Deviations section)**
- Ownership notices (`case_taken_over`, `transfer_requested`, `transfer_decided`) skip the case-visibility filter, since their recipients cannot see the case (1).
- The in-app list shows one row per alert (2); compliance severity window 7 days, critical band 2 days (4); `get_mailer` requires `SMTP_FROM` (8).
- Migration 0007 written as a new file after the scaffold was removed (9); the 0006 cycle test now compares with the script head (10).
- Review fixes: a `new_document` alert is read only with its document (12); an alert is read and acted on only by the office addressed (13).

**Scope notes for the owner**: next dates read from order text are the separate row 26 (`next-date-extraction`), so the plan's Phase 1 "alerts for orders with specific dates" completes there; compliance alerts come only from scrutiny `compliance_by_date`.

**Left for later**
- Row 26 (next dates from orders); row 27 (SMS, order-text compliance directions, live Mailtrap check); the alert screens and calendar in the portal (`portal-workflow`).
- 2026-10-07 — custody-workflow: approved by the owner as written (docs/design/custody-workflow.md)

## Custody and file movement — owner's rules (7 Oct 2026, product owner)
The custody-workflow cycle stopped on a blocking review finding (custody stranded with a receiving department
after nested requests). Reviewing it, the owner set these rules, which replace the request-based design:
- **Custody is accountability.** When something is pending with an officer, the case shows as held by that
  officer and their office, so pending work is measured against the right person.
- **Sending the file replaces requests.** The holder sends the case (its control) to any registered user in
  any department: pick the department, then the officer. The send carries a remark, a pending action and an
  optional due date. No separate request object.
- **Chain, as in eOffice.** Whoever holds the case can send it on to anyone; every movement is recorded in the
  custody history.
- **Recall.** The owning department can call the case back at any time, with a remark, from wherever it is.
  Ownership never moves with custody; only claim and transfer change ownership.
- **No deletion once claimed.** Nothing in a claimed case is deleted. The only exception is draft notes: a
  note the current holder writes stays a draft, editable and deletable, while that holder still has the case;
  when the case is sent on (or recalled), the drafts become permanent, append-only notes of the case.
- **One person, several departments.** A user can hold designations in more than one department: one login
  with several memberships (department, designation and user type each). They see and act on the cases of all
  their departments with the rights of their type in each. When sending a file, the sender picks the person
  and the membership.
- **Recall is a grantable function** (owner, 7 Oct 2026): `custody.recall`, on for department admins by default;
  a department admin grants it to the officers of their department they choose, and the super admin can grant
  it to anybody. It recalls only cases owned by the department of the membership that holds it.
- **Tracking pending and overdue files is a grantable function** (owner, 7 Oct 2026): `custody.track`, on for the
  department head (seniormost officer) and the department admin by default; the department admin grants it to
  any officer of the department, the super admin to anybody. Holders receive the department's due-soon and
  overdue alerts and see the department's pending and overdue files and counts, wherever the files are held.
- 2026-10-07 — user-memberships: approved by the owner after review (single super admin and department admin, one head with super-admin approval of changes, admin tickets, government order, per-item exit; docs/design/user-memberships.md)
- 2026-10-07 — custody-workflow (revised): approved by the owner after review (send the file to any officer, chain, recall and tracking as granted functions, draft notes; docs/design/custody-workflow.md)

## User memberships: one login, several offices (2026-10-07)
Design: `docs/design/user-memberships.md` (approved by the owner on 2026-10-07; backlog row 28). Migration 0008.

**Built**
- Tables: `user_memberships` (office, derived `department_id`, designation, user type, `is_primary`, validity),
  `admin_tickets` (`TKT` numbers), `admin_ticket_documents` and `membership_documents` (append-only), `ref_ticket_kind`;
  `user_permissions` gains `membership_id` (overrides are per membership); `documents.kind` gains `admin`.
  Partial unique indexes: one active membership per person per department, one super admin, one department admin and
  one head per department. Details are in `docs/schema/schema.md`.
- Services: `services/memberships.py` (add, update, end with the per-item exit, reactivate, primary, department admin
  swap, super admin replacement), `services/tickets.py` (generic admin ticket queue, `head_change` the first kind,
  government-order documents), and authority, scope, visibility, recipients, alerts, ownership, inbox, documents and
  offices reworked to take the acting membership (`access.Member`).
- API: membership endpoints under `/admin/users/{id}/memberships`, `/admin/tickets` (head change, list, counts, detail,
  approve, reject, withdraw, documents), `PUT /admin/offices/{code}/admin`, `/me` with memberships, `/inbox/counts` per
  department. CLI: `aslms users replace-super-admin`, `aslms users memberships list|add|end`.

**Decisions**
- A membership is the unit of authority; functions, scope, visibility bases and the actor snapshot come from it. Visibility
  is the union of the memberships' bases; documents are evaluated per whole membership (review fix, so a counsel
  rule is not lifted by another membership).
- At most one active membership per person per department, so "the membership in department D" is unambiguous.
- `users.office_id`, `role`, `designation`, `designation_id` stay as a mirror of the primary membership, written only by
  the membership service and never read for authorisation (guarded by a test).
- Exactly one super admin, replaced only from the CLI; exactly one department admin per department, changed only by
  the super admin as a swap; the super admin is never subject to approval or delegation limits.
- Head changes: a department admin requests, the super admin approves through a ticket; the super admin changes it
  directly; a department admin can never leave a department headless; a department is created or reactivated with a head.
- Exit step: ending a membership reassigns each allotment and held file to an officer of the department, after a preview.
- Disabled logins are the super admin's: adding or reactivating a membership on one gives 409 `login_inactive` otherwise.

**Deviations** (the design note's Deviations section lists all 13): admin paths sit under the existing `/admin/users`
prefix with one added read endpoint; the exit leg's remark is kept in the `custody_moved` event and audit row because
`custody_history` has no remark column before migration 0009; migration 0008 gives disabled logins an ended membership;
a department admin may preview the head's exit; `/inbox/counts` changes shape (no portal consumes it yet).

**Left for later**
- The dev database is still at 0007 (the historical load runs against it); the integrator upgrades it.
- Portal screens for memberships, the ticket panel and the exit dialog (`portal-shell`).
- Custody-workflow builds on this item (sending a file to a membership). Follow-up rows 29 (drop the mirror columns)
  and 30 (further ticket kinds) added to the backlog.

## Custody workflow: sending the file, recall, stages, notes trail (2026-10-07)
Design `docs/design/custody-workflow.md` (revised and approved 7 Oct 2026 under the owner's rules above); branch
`feature/custody-workflow`; tests and review passed.

**Built**
- Migration 0009 (`0009_workflow.py`): `custody` and `custody_history` gain `holder_membership_id` (and
  `holder_designation` on the history); history reasons `sent`, `recalled` (and `reassigned_on_exit`) with
  `ck_custody_history_reason`; `case_notes` gains `drafted_at`; new `case_note_drafts` and
  `case_note_draft_documents` (the only deletable tables); `case_note_attachments` made append-only; `case_stages`
  index. Dropped after an emptiness check: `requests`, `request_messages`, `ref_request_kind`, the `request_status`
  enum and the `request_id` columns. Seed: note kinds `opinion` and `hand_over`, alert kind `workflow`; `request_due`,
  `request_sent`, `request_answered`, `correction` and record type `REQ` retired (rows kept, inactive).
- Services: `custody.py` (`move_custody`, send, recall, held / sent / summary), `notes.py` (permanent notes, drafts,
  finalisation on send or recall, corrections), `stages.py`, `attachments.py`, `workflow_common.py`,
  `workflow_codes.py`; changes to `visibility.py` (custody basis follows the holder membership, `request` basis
  removed), `recipients.py`, `alerts.py`, `case_detail.py`, `documents.py`, `memberships.py` (exit leg remark,
  drafts count), `ownership.py`.
- API (`api/routers/workflow.py`): `GET /workflow/codes`; `GET /cases/{ref}/custody`; `GET /custody/recipients`,
  `/summary`, `/held`, `/sent`; `POST /cases/{ref}/custody/send` and `/recall`; `GET|POST /cases/{ref}/stages`;
  `GET|POST /cases/{ref}/notes`; `GET /cases/{ref}/notes/drafts`; `PATCH|DELETE /notes/drafts/{draft}`;
  `GET /notes/{note}`. Settings `ATTACHMENTS_MAX_FILES` (5), `NOTE_MAX_CHARS` (20000), `NOTE_DRAFTS_MAX` (20) in
  `.env.example`. No new job; the alert scan and date sweep handle workflow events and due dates.

**Decisions** (the owner's rules of 7 Oct 2026, implemented as written)
- Custody is accountability: the holder is a membership (officer and office); sending replaces requests; the chain
  is open to any holder; `custody.recall` and `custody.track` are grantable functions; ownership never moves with
  custody.
- Draft notes are the one exception to no-deletion; they become permanent, append-only notes (new `ref_no`,
  `drafted_at` kept) when the case is sent on or recalled. DB_STANDARD section 6 / 9 is deviated from for the two
  draft tables only, recorded in `schema.md`.
- Notes and their attachments are internal documents and are never sent to SourceTrace.
- Request tables are dropped, not left unused.

**Deviations** (design note, Deviations section, 9 items)
- 0009 is not applied to the dev database: the Compose worker and scheduler still run `main`'s code (the request
  sweep) during the historical load. It runs on the test database every run, including a down-and-up test.
- 0009 back-fills holder membership and designation on earlier legs; the downgrade stops on drafts, draft-born
  notes and `sent` / `recalled` legs.
- Tracking holders receive both due-soon (`high`) and overdue (`critical`) alerts (decision 24a over 23c).
- Visibility is checked before function checks, so an unseen case gives 404, not 403.
- A correction keeps the original note's office for visibility; `GET /custody/sent` shows the caller's own remark;
  the held list aliases `custody` in its visibility `EXISTS`.

**Left for later**
- Upgrade the dev database to 0009 when the merged images are rebuilt (integrator).
- Portal screens (row 13); request-related reports are replaced by custody and tracking counts.
- No follow-up rows added; the review left none recorded.

## Current Status batch size fixed (7 Oct 2026)
- The daily status refresh failed on 7 Oct: all four batches of 500 CNRs were refused by the gateway with
  HTTP 405 "page not found". Current Status carries the CNRs encrypted in the query string, and a live probe
  (a handful of calls, switch set for that run) showed the limit: 300 CNRs accepted, 350 refused with HTTP 414
  "URI too long", 400–500 refused with 405. The spec's "max 500" does not hold through the gateway.
- `NAPIX_STATUS_BATCH` (default 250, at most 300) now sets the batch size in `services/tracking.py`;
  `NapixHighCourt.current_status` refuses more than 300. Notes §7 updated. Tests: `tests/unit/test_status_batch_size.py`.
- Made directly as a small fix (one setting, one service constant, one guard) rather than a team cycle, because
  the daily refresh was not running.
- 2026-10-07 — otp-and-profile: approved by the owner (code at every sign-in, mobile mandatory; docs/design/otp-and-profile.md)

## OTP sign-in, devices, password reset and first-sign-in confirmation (2026-10-07)
Design `docs/design/otp-and-profile.md` (approved 7 Oct 2026 with the owner's two answers); branch
`feature/otp-and-profile`; tests and review passed (review of 8 Oct 2026 produced deviations 17 and 18).

**Built**
- Migration 0010 (`0010_otp_profile.py`): `users` gains `password_changed_at`, `must_change_password` (back-filled
  from `must_confirm_profile`) and `profile_confirmed_at`; new table `user_devices` (never deleted); `refresh_tokens`
  gains `device_id`; index `ix_otp_codes_user_purpose_created`. No `ref_*` code, enum value or `Permission` added.
  The downgrade refuses while a `user_devices` row exists. `schema.md` updated before the migration.
- Services: `otp.py` (issue, verify, resend wait, `mask_email`, `lock_user`), `auth.py` (start and complete login,
  resend, password reset request and confirm, own password change, refresh with reuse detection, devices, lock check,
  `sign_out_everywhere`), `passwords.py` (policy, hash and verify moved here), `profile.py` (get, confirm, update);
  changes to `users.py` (e-mail change, `set_password` with `by_self`, `end_sessions`, `end_codes`), `notifications.py`
  (`set_preferences` checks before it writes), `mailer.py`, `api/deps.py` (token-age check, first-sign-in gate,
  `current_user_pending`, `get_mailer`), `api/security.py`.
- API: `POST /auth/login` (now step one, answers `step: "otp"`), `/auth/otp/verify`, `/auth/otp/resend`,
  `/auth/password-reset/request` and `/confirm`, `/auth/refresh`, `/auth/logout`; `POST /me/password`, `GET`, `PATCH`
  `/me/profile`, `POST /me/profile/confirm`, `GET /me/devices`, `POST /me/devices/{id}/revoke`; `PATCH
  /admin/users/{id}` accepts `email`; `POST /admin/users/{id}/password` now forces a change.
- CLI: `aslms users set-password` forces a change and applies the password policy; new `aslms users sign-out --email`.
- Settings in `.env.example`: `OTP_TTL_MINUTES` (10), `OTP_MAX_ATTEMPTS` (5), `OTP_RESEND_SECONDS` (120),
  `OTP_MAX_PER_HOUR` (10), `LOGIN_MAX_FAILURES` (10), `LOGIN_LOCK_MINUTES` (15).
- Tests: `tests/unit/test_auth_rules.py`; `tests/db/` `test_auth_otp.py`, `test_auth_resend_and_races.py`,
  `test_profile.py`, `test_api_auth.py`, `test_api_auth_gaps.py`, `test_api_auth_negative.py`,
  `test_migration_0010.py`; the helper `tests/db/auth_support.py::sign_in` replaces the direct logins of every
  existing API test.

**Decisions**
- Sign-in is password, then a 6-digit code e-mailed to the login, at every sign-in. Owner's answer: a known device
  never skips the code, so no device-trust setting or mechanism exists. Devices are still recorded: the first
  verified sign-in from a client issues a device token, a new device triggers a notice e-mail, and the user lists
  and signs out their devices.
- Codes are HMAC-SHA256 keyed with `ASLMS_JWT_SECRET`, valid 10 minutes, 5 tries, one live code per login and
  purpose; a new code at most every 120 seconds and 10 an hour; never logged, audited or returned.
- Lock: 10 failed passwords or codes in 15 minutes refuse sign-in and reset for that login (429 `locked`), counted
  from audit rows, no counter column, and not a permanent lock.
- Failures are returned, not raised, so the attempt count, spent code, audit row and revocations commit with the 401.
- Password reset answers 202 alike for any e-mail and sends mail only for a live account outside the wait; it ends
  every session and does not sign in.
- Password policy for every path: 10+ characters, a letter and a digit, not the current password.
- Credential changes (reset, own change, administrator reset, e-mail change) set `password_changed_at`, revoke
  refresh tokens and spend live codes; an older access token is refused at once. A rotated refresh token presented
  again ends every session of the login.
- First sign-in is enforced on the server: while `must_change_password` or `must_confirm_profile` is set only the
  first-sign-in endpoints answer (403 `password_change_required` / `profile_confirmation_required`); password first.
- Profile confirmation shows memberships read only and saves name, mobile and notification preferences. The mobile
  number is mandatory, Indian 10-digit (`^[6-9][0-9]{9}$`), stored without the country code and not verified.
- Administrators can correct a login's e-mail (a wrong address would lock the person out for good), under the
  existing `users.edit` scope; the old address gets a notice. Administrator and CLI password sets force a change; the
  seeded super admin's `.env` password is a bootstrap secret and also forces one.
- Mail is required to sign in: failure answers 502 `mail_failed`; the console backend with `APP_ENV=prod` answers 503
  `mail_not_configured`; there is no bypass. Development uses the Mailtrap sandbox URL in `.env`.

**Deviations** (design note, Deviations section, 18 items; none changes a business rule)
- No device trust (owner's review): `new_device` stays in the enum but nothing issues it; `/me/devices` has no
  `trusted_until`; `current` follows an optional `X-Device-Token` header.
- Reset confirm answers every failed code alike (401 `otp_invalid`, no `attempts_left`), and a reset request stays a
  neutral 202 when the login is locked or the mail fails, so an account is never disclosed.
- A failed send leaves no `otp_codes` row, so an outage costs no wait and no hourly cap.
- Sign-in resend is narrower (deviation 17): only the newest, unexpired challenge, live or spent by wrong codes, and
  created after the login's `password_changed_at`. Sign-in steps of one login are serialised by `SELECT ... FOR
  UPDATE` on the `users` row, then the `otp_codes` row (deviation 18).
- A logged-out refresh token is not reuse (logout sets `expires_at` to the revocation instant, no schema change); a
  reset revokes tokens but not devices; an out-of-scope e-mail change answers 404 like the rest of `PATCH
  /admin/users/{id}`; `UserError` moved to `passwords.py`; the seeded super admin's `.env` password must pass the policy.
- A refused profile confirmation or update never half-applies; logout revokes only the caller's own token.

**Left for later**
- Portal sign-in screens and httpOnly cookie handling (row 11); SMS channel (row 27); per-IP throttling at the reverse
  proxy (row 16).
- New rows: 33 `auth-retention` (pruning of old `otp_codes` and `refresh_tokens`), 34 `mobile-verification` (SMS
  verification of the mobile number).
- Design Verification steps 2 to 7 (Compose with the Mailtrap sandbox in `.env`) are the live check; upgrade the dev
  database to 0010 when the merged images are rebuilt (integrator).

- 2026-10-08 — sourcetrace-connector: approved by the owner (court orders and court filings only, court-public metadata, filings on provisional cases wait for the CNR, append-only ingestion records, admin.sourcetrace; docs/design/sourcetrace-connector.md)

## SourceTrace connector: interface, fake, ingestion of court records and filings (2026-10-08)
Design `docs/design/sourcetrace-connector.md` (approved by the owner on 8 Oct 2026); branch
`feature/sourcetrace-connector`; tests and review passed. Backlog row 8, status `review`.

**Built**
- Migration 0011 (`0011_sourcetrace.py`): `documents` gains `sourcetrace_attempts`, `sourcetrace_next_at`,
  `sourcetrace_ingested_at`, the CHECKs `ck_documents_sourcetrace_kind`, `ck_documents_private_not_sent` and
  `ck_documents_sourcetrace_ingested`, and the partial index `ix_documents_sourcetrace_due`;
  `sourcetrace_ingestions` gains `connector`, `error_family`, `duration_ms`, `response`, `metadata_sent` NOT NULL,
  the CHECK `ck_sourcetrace_ingestions_outcome`, the index `ix_sourcetrace_ingestions_document_created` and the
  append-only trigger (`aslms_app` loses UPDATE and DELETE). It back-fills archived `pending` / `failed`
  documents to `not_applicable` and stops if any ingestion row exists; its downgrade stops if any ingestion row
  exists or a document has attempts or an ingested time. `schema.md` updated.
- Connector package `backend/aslms/integration/sourcetrace/`: the `SourceTraceConnector` protocol (`name` and one
  async method, `ingest(item) -> IngestResult`), `IngestItem`, `IngestResult`, the errors
  `SourceTraceUnavailable` and `SourceTraceRejected`, `connector_state(settings)` and `get_connector(settings)`,
  and `FakeSourceTrace` for tests.
- Service `services/sourcetrace_ingest.py`: `build_metadata`, `assert_sendable`, `backoff`, `claim_due`,
  `ingest_one`, `ingest_pending`, `run`, `status`, `failed`, `retry`, `retry_all_failed`. Changes to
  `services/documents.py` (`lock_document`, `change_visibility`, `archive`, `document_out`).
- API: `GET /admin/sourcetrace/status`, `GET /admin/sourcetrace/failed`, `POST
  /admin/sourcetrace/documents/{doc}/retry` (all behind the new function `admin.sourcetrace`); `PATCH
  /documents/{doc}` and `POST /documents/{doc}/archive` may answer 409 `document_busy`; `GET /documents/{doc}` adds
  `sourcetrace_ingested_at`.
- CLI `aslms sourcetrace`: `status`, `run [--batch N] [--document ID]`, `retry --document ID | --all-failed`,
  `check`.
- Job: Celery task `aslms.sourcetrace_ingest`, beat entry `sourcetrace-ingest` every 5 minutes in the `scheduler`
  service.
- Permission `admin.sourcetrace` (seed only; 50 rows, 48 active), enabled by default for `central_operator`.
- Settings in `.env.example`: `SOURCETRACE_BATCH` (20), `SOURCETRACE_RUN_SECONDS` (240),
  `SOURCETRACE_TIMEOUT_SECONDS` (60), `SOURCETRACE_MAX_ATTEMPTS` (5), next to the existing `SOURCETRACE_ENABLED`,
  `SOURCETRACE_BASE_URL` and `SOURCETRACE_API_KEY`.
- Tests: `tests/unit/test_sourcetrace.py` (7); `tests/db/test_sourcetrace.py` (23), `test_sourcetrace_gaps.py`
  (8: guard under the lock, idempotence, retry paths, CLI, 401 paths, no uploader text in ingestion rows) and
  `test_api_sourcetrace.py` (5); the helper `tests/db/st_support.py`; existing tests adjusted for 50 functions.

**Decisions**
- There is no real connector. `get_connector` returns `None` and `connector_state` answers `disabled`, or
  `not_implemented` when `SOURCETRACE_ENABLED` is true; it never returns the fake, because a fake reference in the
  real database would be a fabricated identifier. With either state the job sends nothing and writes no `job_runs`
  row; documents keep accumulating as `pending`, to be sent in batches once the connector exists.
- The protocol is ingestion only. The query side (`ask`, next-date reading) is added by the items that use it,
  when their shapes are known.
- Only court orders and court filings are sent, decided by the document's own nature and checked three times: the
  claim query, `assert_sendable` again under the row lock just before the bytes leave (a refusal sends nothing and
  writes a `source_failures` row of kind `sourcetrace_guard`), and the database CHECKs. A court filing that a
  note links to is still sent; the note, its text and its attachments never are.
- The metadata is fixed and court-public (document identity and type, date, CNR, case number, court, and for
  orders the order number, kind and judge, plus synthetic filename, mime, size and hash). The uploader's
  description and original filename, office, visibility and anything from notes, custody or ownership are never
  sent. It is built by one pure function and stored verbatim in `sourcetrace_ingestions.metadata_sent`.
- The `pending` status is the queue: one document per transaction, claimed with `FOR UPDATE ... SKIP LOCKED`,
  uploads before orders and then newest first. No `fetch_queue` kind, so SourceTrace work does not compete with the
  NAPIX quota.
- Retries back off 10, 20, 40 and 80 minutes and the fifth failure marks the document `failed`; a refusal or a
  malformed reference fails at once; a missing file fails at once (family `store`). The run stops after the first
  unavailable or timeout. Every `failed` writes a `source_failures` row and a later success resolves it.
- A visibility change or an archive on a document being sent answers 409 `document_busy` (the row is locked
  `NOWAIT`), so a change cannot overwrite `ingested`. Archiving stops sending of `pending` and `failed` documents;
  an `ingested` one keeps its reference (no known removal endpoint). Widening a private filing re-queues it with no
  attempts.
- Batches: every 5 minutes, at most 20 documents, no new claim after 240 seconds (ceiling 5,760 a day, adjustable).
  The 5-minute beat is the "job placed in the background queue".
- System sends write no `audit_log` row; the append-only ingestion record is the trail. Human actions are audited:
  `sourcetrace.retry_requested` and `sourcetrace.retry_all_failed`.
- A new function `admin.sourcetrace` rather than reusing `admin.napix_refetch`; the failure list applies the document
  visibility rule.

**Deviations from the plan and the design** (the first three were flagged and approved with the design)
- Plan §3.2 names four case details; the metadata adds document identity, type, order number and kind so citations
  can open the document and the assistant can keep related-case retrieval to orders and judgments.
- A court filing on a provisional case waits for the CNR, where the plan sends it "when uploaded" (SourceTrace keys
  material by CNR and a provisional case may be merged).
- Archiving stops sending; this takes over "archive stops SourceTrace queueing" from row 25.
- Built differently from the letter of the design (design note, Deviations section, 10 items): migration 0011 was
  written as a new file because the repository guard treats every file in the versions directory as applied;
  `build_metadata` takes the type label as an argument; `FakeSourceTrace` has an `error` outcome, an `on_ingest`
  hook and `timeout_sleep`; `claim_due` takes `exclude` and an explicit document id skips its back-off; a guard
  refusal counts as `guarded` and makes the run `partial`; `retry` of a `pending` document is accepted only while it
  waits on back-off; widening an archived private filing does not queue it; `aslms sourcetrace check` does not
  count filings waiting for a CNR or archived ingested documents; `connector` is `null` in the status until a real
  connector is ready; the settings have bounds.

**Left for later**
- New rows 36 `sourcetrace-http-connector` (blocked on the SourceTrace API documentation) and 37
  `sourcetrace-next-dates`. Removal of archived ingested documents from SourceTrace, if an endpoint exists.
- Row 14 (`assistant`) must pass only references of documents the asking user may see, never archived ones, and
  keep related-case retrieval to court orders; row 25 loses the archive item.
- Verification step 7 cannot be done until the real connector exists; the fake-backed tests are the proof. Before
  deployment: `alembic upgrade head` on the dev database (0011), `aslms seed`, then `aslms sourcetrace status` and
  `check` (the integrator).

- 2026-10-08 — reports-dashboards: approved by the owner (dashboards by function and membership, live counts, four reports with Excel and PDF export, NJDG age bands, exports audited; docs/design/reports-dashboards.md)


## Dashboards and reports (2026-10-08)

Design: `docs/design/reports-dashboards.md` (approved by the owner on 2026-10-08). Backlog row 9, status `review`.

**What was built**
- `services/reporting_common.py` (today in IST, `ReportConfig`, `SET LOCAL statement_timeout`, Department-tier
  rows, current primary owner, NJDG age bands), `services/dashboard.py`, `services/reports.py`,
  `services/report_export.py` (XlsxWriter workbook, PyMuPDF A4 landscape PDF with repeated headers, page numbers
  and row caps), and `custody.summary_for` factored out of `custody.summary`.
- Endpoints: `GET /dashboard` (which blocks the caller has), `/dashboard/me`, `/dashboard/department`,
  `/dashboard/state`; `GET /reports` and the four reports `pending-cases`, `hearings-disposals`,
  `pending-actions`, `data-health` with `format=json|xlsx|pdf` (files streamed no-store, never stored in
  `documents`, each export audited as `report.exported`).
- CLI `aslms reports run` and `aslms reports dashboard`, acting as the super admin (exports audited).
- Settings `REPORT_MAX_RANGE_DAYS` (366), `REPORT_HEALTH_MAX_DAYS` (92), `REPORT_XLSX_MAX_ROWS` (5000),
  `REPORT_PDF_MAX_ROWS` (1000), `REPORT_STATEMENT_TIMEOUT_SECONDS` (30), `DASHBOARD_LIST_SIZE` (10), in
  `.env.example`; dependency `xlsxwriter`.
- Migration 0012: indexes `ix_cases_disposal_date` (partial) and `ix_case_hearings_business_date`; no table or
  column. The 0011 migration test now reads the head instead of a fixed revision.

**Decisions** (numbers follow the design note)
- 1, 3, 9, 10, 11: dashboards are composed by function and membership, not user type: personal block always,
  a department block per department where a membership holds `cases.claim`, `cases.allot`, `custody.track` or
  `reports.department`, the State block with `dashboard.state`. Blocks load through separate endpoints so one
  slow section does not delay the first screen; department sections are gated (recommendations by
  `cases.claim`, pending actions and custody by `custody.track` or `reports.department`).
- 2, 4: every figure is computed live in SQL from existing tables; no snapshot tables. Stock measures are "as of
  now", period measures come from dated rows; a case counts for its current primary owner.
- 5, 6: four reports cover the plan's §5.10 bullets; NJDG age bands (up to 1, 1-3, 3-5, 5-10, 10-20, 20-30, over
  30 years, plus age not known), a constant the owner may change.
- 7, 8: department scope needs `reports.department` in that department or `reports.state`; `data-health` is
  State only. Aggregates follow the function; every row that names a case is also filtered by the caller's case
  visibility, and the custody remark, notes and documents never appear.

**Deviations from the design** (design note, Deviations section, 16 items; the main ones)
- Claimed counts are primary ownership only, so they differ from `/inbox/counts` by watcher rows (item 1).
- The Excel file is built in memory, because `constant_memory` writes temporary files holding case data; the
  row cap bounds its size (item 5). The PDF exporter paginates tables itself, as PyMuPDF `Story` does not repeat
  headers (item 6).
- `custody.summary_for` is one query and `/custody/summary` gains `with_pending_action`, `pending_no_due_date`
  and `by_holder_office` (additive, item 12). `data-health` takes `from` and `to` together or not at all
  (item 11). `hearings-disposals` leaves merged duplicates out (item 8).

**Left for later**
- New row 39 `portal-reports` (reports screen, Excel and PDF buttons); the dashboard goes into row 11.
- If the owner asks: snapshot tables for past-date figures and trends, scheduled e-mailed reports,
  a `napix_call_log` retention job (bounds the data-health history). Row 10 reads the same tables for the live
  data-health screen; row 26 fills the dashboard's next dates from orders.
- Before deployment (integrator): `alembic upgrade head` on the dev database (0012).

- 2026-10-08 — audit-screens: approved by the owner (audit log read by the super admin and the Auditor type; reading not audited; health screen and re-fetch buttons that only enqueue; docs/design/audit-screens.md)

## Audit screens: audit search, data-health screen, NAPIX buttons (2026-10-08)

**Built** (design `docs/design/audit-screens.md`, approved by the owner on 2026-10-08)
- Migration 0013 `audit_indexes`: `ix_audit_log_created_at` and `ix_audit_log_actor_created`; no table or column.
- `services/audit_search.py` and `api/routers/audit.py`: `GET /audit` (filters by actor, subject login, case with
  merged duplicates, office subtree, action exact or prefix, entity, IST date range; newest first, keyset paging
  with `next_cursor`, `limit` 1-200), `GET /audit/{id}`, `GET /audit/actions`.
- `services/data_health.py` and `services/napix_admin.py`, router `api/routers/napix_admin.py`:
  `GET /admin/data-health` (live snapshot), `GET /admin/napix/health`, `/admin/napix/queue`, `/admin/napix/calls`,
  `GET /admin/failures`; buttons `POST /admin/napix/sync-masters`, `refetch/day`, `refetch/case`, `refetch/order`,
  `queue/{id}/retry`, `queue/retry-failed`; `POST /admin/napix/health/check` (one Overview call).
- `api/deps.napix_client` replaces the cases router's private factory; shared daily-cycle helpers in
  `reporting_common` (the period report is unchanged); `queue.get_state`; function labels refreshed by seed.
- CLI: `aslms audit search`, `aslms data-health`; `refetch-date` and `refetch-case` now go through the service and
  are audited. Setting `NAPIX_HEALTH_CHECK_MIN_SECONDS` (60) in `.env.example`.

**Decisions** (numbers follow the design note)
- 1, 4: one audit search with keyset paging (no total, no offsets); indexes serve the actor, time and case searches;
  searches run under the report statement timeout (503 `search_timeout`).
- 2: the log is read only by `audit.view` in a State-wide membership (super admin, or `cases.view_all`; the default
  Auditor has both), else 403 `audit_scope`. Owner's answer: the super admin and the Auditor type read the log; the
  super admin can switch access off for the type or a single user.
- 3: reading the log and the health screens writes nothing.
- 5, 6: the data-health snapshot is counts and operational references only; visible to `reports.state`,
  `admin.napix_refetch` or `admin.masters_sync`. Failure rows tied to documents follow the document rule (7).
- 8, 9: buttons only enqueue `fetch_queue` rows through `queue.enqueue` (priority 10 masters, 20 day, 30 case, order
  and retry); the API never fetches. Enqueuing is allowed while the switch is off.
- 10: the connectivity check is the only call, guarded (`napix_off` 409, `check_too_soon` and `napix_budget` 429),
  logged like every call; GET endpoints never call NAPIX.
- 11: every button writes an audit row (`napix.*`). 12: re-running Current Status batches early is not a button.

**Deviations** (design note, Deviations section, 9 items; the main ones)
- The check's call-log key is the API path `overview/overview`, not `overview` (item 1).
- Services take the caller and pick the acting membership holding the function; the CLI passes the super admin's
  membership (item 2). `aslms refetch-case` takes a case reference and refuses a case not in the database (item 3).
- Extra 400 codes `bad_actor`, `bad_period`, `bad_cursor`; stale document-kind failure refs are shown to the super
  admin only (items 4, 6). Migration 0013 keeps Alembic's generated docstring (item 7).
- `aslms data-health` needs no super admin; checked on the dev database (item 9).

**Left for later**
- Department-scoped audit view (a vigilance officer reading only the department's offices), and `audit.searched`
  rows recording who searched the log, if the owner or vigilance asks.
- Export of an audit search; a button re-running today's Current Status batches.
- Portal screens for audit and data health (rows 11 and 39); the `napix_call_log` retention job (row 39).
- Before deployment (integrator): `alembic upgrade head` on the dev database (0013); the live Overview check is run
  by the owner with `NAPIX_ENABLED` set for that run.


- 2026-10-10 — portal-shell: approved by the owner (Next.js portal with a backend-for-frontend, tokens in httpOnly cookies, sign-in screens, shell, dashboard and administration screens; npm commands added to the team allowlist; docs/design/portal-shell.md)

## Portal shell: sign-in, shell, dashboard and administration screens (2026-10-10)

Design note: `docs/design/portal-shell.md` (approved by the owner on 2026-10-10; backlog row 11, status `review`).
Branch `feature/portal-shell`. No table, column or migration; `docs/schema/schema.md` unchanged.

**What was built**
- `frontend/`: the Next.js 16 portal (App Router, TypeScript strict, React 19, TanStack Query, CSS Modules, fonts
  self-hosted from npm). A backend-for-frontend: session route handlers under `/api/session/*` (`login`, `verify`,
  `resend`, `reset/request`, `reset/confirm`, `password`, `logout`), a relay `/api/backend/[...path]`, and
  `/api/health`. `src/proxy.ts` gates pages and sets the security headers.
- Screens: sign-in, code, forgot-password and reset; the forced password change and profile confirmation; the
  shell (sidebar, header with the alert count, user menu); the dashboard (personal, department and State blocks, each
  loading and failing alone); administration (users, user detail with the exit dialog, access matrix, offices,
  designations, tickets) and My profile.
- Backend: `GET /reference/labels` (`services/reference.py`, `routers/reference.py`); `GET /admin/users` gains `q`,
  `role`, `include_ended`, `limit`, `offset` and `X-Total-Count`, answering as before without `limit`;
  `backend/tools/export_openapi.py` writes `frontend/openapi.json`, from which `npm run gen:api` generates
  `schema.d.ts` (both committed).
- Compose: `web` service (no `env_file`, so no secret enters it), a health check on `api`, a `portal` network with a
  fixed subnet. `.env.example` adds `WEB_HOST_PORT`, `COOKIE_SECURE`, `RELAY_TIMEOUT_SECONDS`, `ASLMS_SUBNET`, `WEB_IP`.
- Tests: Vitest suites for the client, relay, refresh, session, CSRF, proxy gate, UI kit, auth, shell, dashboard
  and admin screens; backend tests `test_api_reference`, `test_api_users_list`, `test_compose_web`,
  `test_openapi_snapshot`, `test_token_routes`.

**Decisions** (numbers are the design note's)
- 2, 3: tokens live in httpOnly cookies (`aslms_at`, `aslms_rt`, `aslms_device`, `aslms_challenge`); the browser never
  holds a token and the API is unchanged. 4: refresh is single-flight in the web server with a 30-second remembered
  result, so parallel dashboard calls never present a rotated refresh token twice (correct for one `web` process).
- 5, 6: writes need `X-ASLMS-Request: 1` and the `PORTAL_BASE_URL` origin; the relay forwards only allowlisted
  headers, refuses `/auth/*`, `/me/password` and the docs paths, and a backend test checks the token-returning routes
  against the OpenAPI. 7: `X-Forwarded-For` is trusted by the API only from `WEB_IP`, so audit rows carry the
  browser's address.
- 8, 9, 10: the sign-in screens follow the API's steps exactly and the first-sign-in gate stays the server's; page
  gating is convenience, the API enforces functions, scope and visibility.
- 11-15: data loads in the browser through the relay; no acting-membership switch; navigation declared once with
  a `built` flag; the dashboard and administration screens show an action only with its function.
- 16, 19: the two small API additions and OpenAPI-generated types, with a test failing on a stale `openapi.json`.
- 17, 18: plain CSS, WCAG 2.1 AA target, English only with all strings in `messages.ts`; CSP with nonce and the
  other headers. 20, 21: the `web` service as above; frontend checks join the definition of done.

**Deviations** (design note, Deviations section, 13 items; the main ones)
- A dedicated `portal` network carries the trusted address, so the project's default network and its running
  containers (the historical load) are not recreated (item 1).
- Dev tools are the newest releases that run on the local Node 20.18 (ESLint 9, Vitest 4 with Vite 6, jsdom 26,
  TypeScript 5.9); `npm audit` is clean for runtime dependencies, one advisory remains in the dev-only lint chain
  (item 2).
- The relay answers 401 without calling the API when there is no session cookie; stricter CSP and headers than
  listed; one UI-kit module; tabs and bell shown by function (items 3, 5, 7, 8).
- Head-change proposals retype the outgoing head; the `exit` variant and a per-item dialog for the admin swap are not
  offered in the ticket form (items 9, 10).
- Verification steps 3 and 5-8 (the running Compose stack) were not run: starting `api` would apply migrations 0009
  and 0013 to the dev database. `docker compose build web` and a local run of the built server were checked (item 13).

**Left for later**
- Other screens: case inbox, search and case detail (row 12), custody, notes, uploads, alerts and calendar (row 13),
  reports (row 39), audit and data health (row 41), Case Assistant (row 14).
- The Compose verification run once the dev database is migrated; the `exit` variant on the ticket form; one `web`
  process and the `X-Forwarded-For` limit for row 16 (reverse proxy, TLS).


## Dashboard ticket panel (2026-10-11)
- Gap found by the owner on first use: the user-memberships design gave `GET /admin/tickets/counts` "for the
  dashboard panel" and the owner asked for tickets on the super admin's dashboard, but neither reports-dashboards nor
  portal-shell built the panel. Added in the portal only (no API change): a "Tickets awaiting action" block first on
  the dashboard for holders of `admin.tickets` or `users.propose_head` (the API scopes the counts), with open
  tickets, the oldest open date, departments without a head (super admin), counts by kind and by department, and a
  link to `/admin/tickets`. Also shown on the short page of a login without case functions.
- Same day: `/admin/tickets` crashed in the running portal (a server page imported a plain value from a client
  module); fixed in 5aab8c5. Portal pages must be checked in the Compose `web` service, not only by unit tests
  (backlog row 43).

- 2026-10-11 — data-load-console: approved by the owner (progress and estimate, start a backdated load, pause/resume and order, single-case fetch, already-held warnings before any NAPIX call, one row per case with provisional adoption and court-duplicate links, admin.data_load; defaults kept: cases_first, NAPIX_LIVE_RESERVE 100, stored order PDFs not re-fetched; docs/design/data-load-console.md)


## Data-load console (2026-10-11)
Backlog row 45, branch `feature/data-load-console`, design `docs/design/data-load-console.md` (approved by the owner
on 2026-10-11). Built before row 12 at the owner's request.

**What was built**
- Migration 0014: `data_load_settings` (versioned master: paused, `load_order` enum `cases_first` / `lists_first` /
  `cases_with_orders`, optional period to go first), `fetch_queue.lane` (`fetch_lane` enum `request` / `daily` /
  `load`) and `fetch_queue.list_date`, `napix_call_log.lane`, a `court_duplicate` link kind and `dedupe` link source
  on `case_links`, the `case_merged` event type; two queue indexes.
- Services: `services/load_policy.py` (settings, lane and priority policy), `services/data_load.py` (progress,
  estimate, coverage by month, preview, start, pause, resume, order, single-case fetch, fetch details),
  `services/case_dedupe.py` (case-number key, serialised lookup, adoption, `merge_provisional`, court-duplicate
  links, sweep); changes to `queue`, `runner`, `court_search`, `orders`, `causelists`, `napix_admin`, `data_health`.
- API: `/admin/data-load` (progress), `/coverage`, `/preview`, `/start`, `/fetch`, `/fetch-details`, pause, resume,
  order, duplicates scan; the re-fetch buttons and `retry-failed` (lane filter) in `/admin/napix/*` carry the
  already-held warning. CLI: `aslms data-load status | coverage | start | pause | resume | order | dedupe`; `aslms
  load` goes through the same start service. A 03:00 dedupe sweep job.
- New grantable function `admin.data_load` ("Manage the data load"; super admin by default; seed only, 51 rows, 49
  active). Portal: one "Data collection" entry with four tabs (`/data/load`, `/data/health`, `/data/queue`,
  `/data/duplicates`), taking the data-health screen and NAPIX buttons over from row 41.

**Decisions** (numbers are those of the design note)
- Lanes `request` > `daily` > `load` on every queue row, inherited by spawned work; the lane is stored, not
  inferred from a priority number (1). Pause stops only the `load` lane, read by the claim query itself, so it needs
  no cache or restart (2).
- "What goes first" is a preset order plus an optional period brought forward; load priorities 41-48 sit behind the
  daily cycle and requests and ahead of the weekly sweep; default `cases_first` (3). Live-case order PDFs move from
  75 to 40 (5).
- Allowance protection: load runs at 150 or more calls left (`NAPIX_RATE_RESERVE`), daily and request work down to
  100 (`NAPIX_LIVE_RESERVE`, new, default 100), live searches down to 50 (`NAPIX_SEARCH_FLOOR`); the runner seeds
  its count from the call log at the start of each pass (4).
- Progress and period are derived, not stored; the estimate uses only rates measured over the last 7 days and says
  why it gives none (paused, under 24 h of history, no recent calls) (6-8).
- Start is preview then explicit choice about held days; the API answers 409 `already_held` before any NAPIX call
  and `force` / `held=refetch` is the choice to fetch anyway; the same for single-case fetch and the re-fetch
  buttons. Stored order PDFs cannot be re-fetched (409 `already_stored`) (9-12).
- One row per case: every creation goes through one serialised lookup; a provisional row is adopted or merged into
  the row holding its CNR only when it has no portal records, otherwise the pair is listed for review; court-side
  duplicates (same case or filing number, different CNRs) are linked, never merged, and the link counts toward
  department recommendations, never an assignment (13-15). Checks run inline, in the nightly sweep and on demand (16).
- Review findings fixed: a zero or negative case or filing number makes the key unusable (17); the merge locks the
  provisional row before it checks for portal records (18).

**Deviations from the design note** (full list in the note's "Deviations", 18 items)
- Policy code lives in `load_policy.py` to avoid an import cycle; skipped days count as held; the merge check also
  covers `custody_history` and `case_stages`; a provisional row matching several CNR rows merges into the oldest;
  person-asked court searches queue order PDFs in the `request` lane; the advisory lock is taken only on the
  creation path; the `already_held` 409 body is not in the OpenAPI document, so the portal types it by hand.

**Left for later**: see backlog row 46 (reviewed merge of provisional cases with portal records, discovery lane,
early Current Status re-run, coverage summary table, Compose verification). Migration 0014 is not yet applied to the
dev database: the worker is stopped briefly, the migration applied, and the worker restarted; the running backdated
load moves to the `load` lane and continues. NAPIX search by advocate and filing number remains row 21.


- 2026-10-12 — napix-window: approved by the owner (resets detected from the remaining count, worker waits for the expected reset plus 60 s with at most one probe per pass every 180 s, every budget band and figure on the detected window, the user who caused each call in napix_call_log visible to NAPIX operators only; daily and load calls carry no user; docs/design/napix-window.md)


## NAPIX quota window detected, and the user behind each call (2026-10-12)
Design `docs/design/napix-window.md` (backlog row 47), branch `feature/napix-window`, migration 0015.

**What was built**
- `services/napix_window.py`: the quota window is derived from the call log, nothing new is stored. A reset is a rise
  of at least `NAPIX_WINDOW_RESET_JUMP` (default 50) between two readings of `rate_limit_remaining`; it is precise
  when the previous reading is at most 300 s older. The expected next reset E comes from the latest precise reset in
  the last 6 hours plus whole windows. One pure function, `assess`, gives the state: `current`, `reset_due`,
  `overdue` or `unknown`.
- The runner (`services/runner.py`, `cli/pipeline.py`) no longer waits for the clock hour. The worker sleeps until E
  plus `NAPIX_WINDOW_MARGIN_SECONDS` (60); when the remaining count is unknown and work is waiting, it makes at most
  one probe (a single Overview call) per pass and at most one every `NAPIX_WINDOW_PROBE_SECONDS` (180).
- Every guard and figure uses the detected window: the court-search guard, the connectivity-check guard, the runner's
  seed, the health NAPIX block, the console's allowance card.
- Migration 0015: `napix_call_log.user_id` and `fetch_queue.requested_by` (both nullable, to users RESTRICT), partial
  index `ix_napix_call_log_user_called`, CHECK `ck_fetch_queue_requested_by`. `called_at` is now the attempt's own time.
  Court searches, case fetches, re-fetch buttons, the connectivity check and `request`-lane queue rows carry the person.
- New settings: `NAPIX_WINDOW_MARGIN_SECONDS`, `NAPIX_WINDOW_PROBE_SECONDS`, `NAPIX_WINDOW_RESET_JUMP` (in
  `.env.example`).
- Portal: the console shows the current window start and the next expected reset with recent resets; the health tab
  has a calls-by-user table; the call log has lane and user columns. `aslms data-health` prints the window line first.
- `docs/napix_integration_notes.md` section 6 and `docs/napix_integration_design.md` corrected: the reset falls about
  HH:33-HH:35 IST each hour (call log 1-11 Oct, 48,830 rows), not on the hour; the 1 Oct probe ended before it.

**Decisions and reasons**
- Resets are read from the remaining count, not kept in memory or Redis: each runner pass opens a new client, the API
  and worker are separate processes, and Redis holds only the token (row 16).
- The phase comes only from precise resets, so that imprecise sightings (the worker waking late) do not drift the
  expected time by the margin each window.
- At most one probe per pass, and the probe interval is capped at 300 s so consecutive probes always time a reset
  precisely. Margin and probe values hardly matter: the load spends its share in about 15 minutes.
- Daily-cycle and load calls record no user; only calls a person caused do. Names are shown only to holders of the
  NAPIX re-fetch or master-sync permissions; State-reports holders see totals.
- The measured cost being fixed: about 548 calls an hour over the last 24 h against about 850 possible.

**Deviations from the design note** (full list of 9 in the note's "Deviations")
- Decision 1's clustering rule, taken literally, merged two real resets in the 11 Oct log; built instead: a jump
  within a quarter window of the previous reset is the same reset only if a reading fell back by at least the jump in
  between.
- With no observed reset, "calls since the window start" is 0 and `by_user.window` is empty.
- A reading older than one window is never used; the runner re-reads the window when bands block after items ran;
  `last_check` and `check_guard` ignore probes; `retry_item` leaves `requested_by` NULL; the CHECK constraint was
  added by hand to the migration; the console's overdue line uses the default 3-minute figure.

**Left for later**: backlog row 48 (`napix-window-tail`), spending the reserve in the last minutes before the expected
reset, which needs the owner's decision. Migration 0015 is not yet applied to the dev database.

- 2026-10-12 — portal-cases: approved by the owner with the department mapping screens split out into row 50 portal-mapping (inbox, search, case page, ownership actions, CaseLink, five read-only API additions, the relay header fix of row 44 item 1; docs/design/portal-cases.md)


## Portal case screens: inbox, search, case page (2026-10-12)
Design `docs/design/portal-cases.md` (backlog row 12), branch `feature/portal-cases`. No migration; `schema.md` unchanged.

**What was built**
- Portal (`frontend/`): the case inbox at `/inbox/{recommended|claimed|pool|transfers}` with a department selector, tabs
  shown by the API's counts, the score badge and signal chips from the API's `band` and signals, and the claim, dismiss,
  suggest, allot, transfer request / decide / withdraw dialogs; `/search` (local list and search, NAPIX court search by
  CNR, case number or party with each error in words, order and document text); `/cases/[ref]` with eight tabs
  (Overview, Hearings, Orders with inline View and Download, Parties, Documents, Linked cases with an SVG graph, Notes
  read-only, Timeline, Details), banners for provisional, merged and not-fetched cases, and the Ownership card driven by
  the API's `actions`. Every case reference is a link through one `CaseLink`; hidden cases render as text. The header
  search box opens `/search?q=`.
- API (read-only additions): `last_listing` on `CaseSummaryOut`, `listed_from` / `listed_to` on `GET /inbox/recommended`,
  `actions` and `claim_departments` on `GET /cases/{ref}/ownership`, `user_id` and `units` on `GET /custody/recipients`,
  `GET /reference/case-types`. The relay now passes the API's `x-content-type-options` and `content-security-policy`
  headers on files viewed inline (item 1 of row 44).

**Decisions and reasons**
- The score colour and label come from the API's `band`, never from the portal comparing numbers: the bands are the
  super admin's settings.
- Server decides every permission; the portal shows buttons from `actions` and answers a hidden case with one neutral 404.
- Ownership checks were factored into `_check_*` functions so `available_actions` and the actions share one rule.
- Department mapping screens were split out at approval (owner, 12 Oct 2026) into row 50 `portal-mapping`.

**Deviations from the design note** (ten are listed in the note's "Deviations")
- Case API paths use the dash form of `ref_no` because the relay refuses an encoded `/`.
- Each ownership action now checks under the case row lock; outcomes and audit rows unchanged.
- Review fix: `POST /cases/{ref}/dismiss` and `/allot` took no department, so a login in two departments could act on
  the primary membership's recommendation. Both gain an optional `office_code` that must name one of the caller's own
  departments (400 otherwise, 403 without the function, 404 without the row); the inbox sends the selected department.
  The case page's Dismiss still sends none.
- The web smoke run used the branch's standalone server, not the Compose image (no registry access): all 41 pages
  answered 200.

**Left for later**: backlog row 51 (Compose `web` rebuild and smoke run, verification steps 3-9, whether the sandboxed
inline PDF renders, a department choice for the case page's Dismiss, Documents tab paging); row 50 mapping screens;
row 13 custody screens.

- 2026-10-12 — portal-mapping: approved by the owner (Department mapping tab: counsel codes with the unmapped-codes panel, keywords and name patterns, watchlist, scoring settings with history; weights editable only with admin.scoring; frontend only; docs/design/portal-mapping.md)

## Portal mapping screens (2026-10-12)

**Built** (frontend only; no migration, no table, no endpoint, no function; `docs/design/portal-mapping.md`, row 50)
- Routes `/admin/mapping` (opens the first tab the login may read), `/admin/mapping/codes`, `/keywords`, `/watchlist`,
  `/scoring`, under a new "Department mapping" Administration tab. `MAPPING_FUNCTIONS`, `MAPPING_TABS`,
  `mappingTabsFor(me)` and `PEOPLE_ADMIN_FUNCTIONS` in `src/lib/routes.ts`; `ADMIN_FUNCTIONS` now includes the mapping
  functions while Designations keeps its six.
- Counsel codes with the unmapped-codes panel (read only when first opened; "Map" fills the form and sends nothing),
  keywords and name patterns on one page, the watchlist, and the scoring settings with version history.
- Components in `src/components/admin/mapping/`; helpers in `src/lib/mapping.ts` (`isCnr`, `weightBody`,
  `isRootOffice`, `scoringErrors`, `changedFields`, `given`); strings in `T.mapping`; hooks `useScopedOffices`,
  `useScoringSettings`.

**Decisions and reasons**
- Weight inputs and Clear override exist only with `admin.scoring`; `weight` is sent only when changed (a number, or
  `null` to clear), never without the function, because the API refuses any `weight` key without it.
- A code mapped to the root office is sent with `is_generic_state: true`, so the form has one input, not two that must
  agree.
- Case references in the watchlist and the unmapped panel link to `/search?q=<ref>`, not the case page, so a link never
  leads to a 404 for a case the department cannot open yet.
- The scoring tab shows settings only; the portal never computes a band of a stored score.
- The mock-up's "code shared by more than one department" box is not built (a code maps to one office).

**Deviations from the design note** (eight in the note's "Deviations")
- "Reactivated" is said only when the answer's `id` was already in the list the screen held.
- A typed office code (login without `users.view`) never makes a code generic; the API refuses the root office itself.
- The mapping screens show the server's own message for 400, 403, 404, 409, 500, 503 and 504 through `given()`.
- After a watchlist edit or status change the line is "scored again now" or "Saved." (the answers carry no
  `dossier_queued`); an edit dialog with nothing changed closes without a call.
- Verification: `docker compose build web` and smoke run done (46 pages 200, no error line); backend `pytest -q`
  888 passed; frontend `npm test` 282 passed (25 files); lint, typecheck, build clean. The unmapped query measured
  0.11 s and 0.06 s cold on the dev database (49,128 cause-list entries), so nothing recorded for row 20.

**Left for later**: browser verification steps 4, 5 and 7 (they need the e-mailed sign-in code) are for the owner or
the integrator; the shared-codes box and paging of the rule lists (row 20); row 51 follow-ups; row 13 custody screens.


- 2026-10-12 — portal-cases-followups: approved by the owner (server-computed department lists per ownership action, a department choice in every dialog, sensible target lists, documents paged per group, inline view for PDFs and images only); merge not held for the owner's browser checklist, which follows as a post-merge task (INLINE_PDF true by default); docs/design/portal-cases-followups.md


## Portal case screens: department on every action, document paging, inline viewing (2026-10-12)

Backlog row 51, design `docs/design/portal-cases-followups.md` (approved by the owner 12 Oct 2026). No table,
column, code or migration; `docs/schema/schema.md` is unchanged.

**What was built**
- Backend, `services/ownership.py` and `api/routers/ownership.py`: `GET /cases/{ref}/ownership` `actions` now carries
  `dismiss_departments`, `suggest_departments`, `allot_departments`, `take_over_departments`,
  `stop_watching_departments` and `transfer_from`, computed by running each action's own check per department of the
  caller (read only, no lock, no audit). Optional `from_office_code` on `POST /cases/{ref}/suggest` and `office_code`
  on `/take-over` and `/stop-watching` (400 not the caller's department, 403 function not held there, 404 no row or
  recommendation there). Request transfer acts for the primary owner's department when the caller has a membership
  there. The super admin's `claim_departments` is `null` only for a pool case; otherwise the recommended, active
  departments that do not hold the case. `frontend/openapi.json` and `schema.d.ts` regenerated.
- Portal: a shared department choice in every case-page dialog (one department shown as text and sent; several a
  required select with no pre-selection; an `office_required` answer opens the same select); Allot and Take over show
  the chosen department's own unit and officer; Suggest and Request transfer exclude the own department and the
  departments already holding the case; the inbox's Recommended tab sends `from_office_code`, the Pool tab none;
  search-result Claim reads `claim_departments` from the server; the Documents tab pages each group (orders, filings,
  internal) by 50 with its own total and hides empty groups; `src/lib/documents.ts` (`canViewInline`, `INLINE_PDF`):
  View only for PDFs and images, Word downloads (Orders, Documents, Notes attachments).
- Tests: backend `test_ownership_actions.py` and `test_ownership_office_code.py` (flags and lists match outcomes,
  named-department suggest, take over and stop watching, transfer from primary); frontend `case.test.tsx`,
  `inlinePdf.test.tsx`, `documents.test.ts`, `inbox.test.tsx`, `search.test.tsx`.

**Decisions and reasons**
- The server names the departments per action, so the rule is written once; a flag is true exactly when the list is
  not empty, never only because `office_required` had no answer.
- Every action that resolves a department accepts it, so the screen and the API cannot act for different departments.
- The merge does not wait for the owner's browser checklist (owner's decision at approval, replacing design decisions
  10 and 11): the integrator merges after the automated gates. `INLINE_PDF` defaults to `true`. The API's
  `Content-Security-Policy: sandbox` is never relaxed. The checklist is row 53.

**Deviations from the design note** (six in the note's "Deviations")
- `request_transfer` is true exactly when `transfer_from` is set.
- The super admin's claim list holds active departments only.
- `useOfficeRequired`, `officeRequiredCandidates`, `DepartmentChoice` and `pdfDownloadOnly` as helpers;
  `canViewInline` takes an optional `inlinePdf` argument for tests.
- Suggest with one "from" department shows it as text; the inbox leaves the current owner out of the targets.
- Claim from search is disabled while the ownership read loads or fails; an empty list shows a message.
- Each document group shows its total and keeps its page while the next loads.

**Left for later**: the owner's signed-in browser checklist and the Chrome / Firefox PDF result (row 53; if either
fails, `INLINE_PDF` becomes `false`); the live court search only with `NAPIX_ENABLED` set by the owner for that run.


- 2026-10-13 — portal-workflow: approved by the owner with the Files and Alerts & calendar screens split out into row 55 portal-files-alerts (send file, recall, custody and stage tab, notes with drafts and corrections and visibility always chosen, uploads and document management, case alerts tab; seven read-only API additions and the relay content-length header; docs/design/portal-workflow.md)

## Portal case-page workflow: custody, stages, notes, uploads, case alerts (2026-10-13)

Backlog row 13, design `docs/design/portal-workflow.md` (approved by the owner 13 Oct 2026, "approve, split"). No
table, column, code or migration; `docs/schema/schema.md` is unchanged.

**What was built**
- Backend (read-only additions, decision 20): `GET /cases/{ref}` carries `workflow` (`note_mode` draft / permanent /
  null, `upload`, `set_stage`), computed by the same checks the writes run, without locking or writing; `NoteOut.can_correct`;
  `DraftDocumentOut` gains `id`, `doc_type`, `mime`; `AlertItemOut.can_act`; `GET /workflow/codes` carries `limits`
  and `GET /documents/types` carries `upload` (`max_bytes`, extensions) so the portal's pre-checks follow the server's
  settings; `GET /reference/labels` carries `alert_kinds`; `SentItemOut.visible`. `frontend/openapi.json` and
  `schema.d.ts` regenerated.
- Relay: forwards `content-length` (and the multipart content type) so the API's 413 guard refuses an oversized
  upload early.
- Portal, case page: Send file and Recall on the custody card; the Custody and stage tab
  (`/cases/[ref]/custody`: holder, movement history with remarks only where visible, stage history); Set stage; the
  note composer (says draft or permanent before writing, visibility chosen every time with nothing pre-selected),
  corrections as linked new notes, the drafts panel; the upload panel (type and size checked before sending, says
  which uploads reach the Case Assistant, every refusal explained) and document actions (change visibility, archive
  with a reason; no delete, no unarchive); the case Alerts tab (`/cases/[ref]/alerts`) with Acknowledge and Done;
  timeline lines for the new events; messages for each API error code.
- Tests: backend `test_workflow_actions.py` (new), additions to `test_notes.py`, `test_api_alerts.py`,
  `test_api_workflow.py`, `test_api_reference.py`, `test_custody_send.py`, new `test_api_documents.py`; frontend
  `workflow.test.tsx`, `workflow.test.ts`, `timeline.test.ts`, `routes.test.ts`, `relay.test.ts`, `case.test.tsx`.

**Decisions and reasons**
- Owner's split at approval: the Files screens, the Alerts & calendar screens (alerts list and hearing calendar), their
  navigation entries, the bell link and the dashboard links are row 55. This keeps the review on the case page, where
  notes, custody and visibility rules matter most.
- What a page offers comes from the server (flags, `can_correct`, `can_act`, `workflow`), so each rule is written
  once and the screen cannot offer what the API refuses.
- Nothing is sent to SourceTrace from these screens: notes, drafts and attachments are labelled internal.

**Deviations from the design note** (six in the note's "Deviations")
- Split as above; `useAlertCounts()` and `monthGrid()` are left for row 55. When a move hides the case from the
  sender, the portal stores a one-time notice (`src/lib/flash.ts`), goes to the dashboard and shows it once, instead
  of `/files/sent`.
- UI kit additions (`RadioGroup`, grouped `SelectField`, message contexts `CUSTODY_ERRORS`, `UPLOAD_ERRORS`,
  `ALERT_ERRORS`); the shared `Dialog` traps Tab and keeps the latest `onClose` in a ref (it stole focus on each
  keystroke); required fields use `aria-required` and the portal's own messages.
- A first stage pre-fills response mode `department`; the draft composer has no file field; the relay check was also
  run against a real Node 20 server, so no fallback for `content-length` was needed.

**Left for later**: row 55 (Files and Alerts & calendar screens); row 56 (Compose and browser verification of the
design's steps).

- 2026-10-13 — portal-files-alerts: approved by the owner (Files tabs With me, My offices, Department files with the tracking summary, Sent; Alerts list with explicit read marks; hearing calendar with 7-day agenda and month grid; case_visible on alerts so no link leads to a 404; a move that hides the case goes to /files/sent; docs/design/portal-files-alerts.md)

## Portal Files and Alerts & calendar screens (2026-10-13)

**Built** (row 55, design `docs/design/portal-files-alerts.md`, approved 13 Oct 2026; no migration, no table or column)
- Files frame `/files` with tabs `/files/mine` (With me), `/files/offices` (My offices), `/files/department`
  (Department files, with the tracking summary per tracked department) and `/files/sent`; filters and paging in the
  query string; no action buttons on the lists (sending and recalling stay on the case page).
- Alerts frame: `/alerts` (counts, filters by status, kind, severity and unread, Mark read, Mark all read,
  Acknowledge / Done) and `/alerts/calendar` (next 7 days agenda, month grid with the agenda below, department choice
  for State-wide readers).
- Navigation: "Alerts & calendar" built, new "Files" entry after Search, full-path breadcrumbs (`CRUMB_PATHS`), the
  header bell links to `/alerts` through a shared `useAlertCounts()`, the dashboard "My alerts" heading and "Files I
  hold" tile are links (`Tile` gains an optional `href`). A send or recall that hides the case now goes to
  `/files/sent` with the one-time notice (portal-workflow decision 6, as the approval said).
- One read-only API addition: `case_visible` on alert items and on the dashboard's alert list, computed by one
  `visible_case_condition` query per page (`services/alerts.py`, `services/dashboard.py`, `api/schemas.py`).
- Tests: backend `test_api_alerts.py` and `test_api_dashboard.py` additions; frontend `files.test.tsx`,
  `alerts.test.tsx`, `calendar.test.tsx`, additions to `shell.test.tsx`, `dashboard.test.tsx`, `routes.test.ts`,
  `workflow.test.ts`, `workflow.test.tsx`.

**Decisions and reasons**
- `case_visible` comes from the server so no alert row links to a 404 and the visibility rule is written once;
  the browser never guesses from kind and event.
- Opening `/alerts` marks nothing read; reading is by Mark read, Mark all read (no confirmation) or following the
  row's link (a failed mark never blocks navigation), so the bell count never drops unseen.
- The calendar is a plain table (Monday to Sunday, no calendar library); badges "Within 48 h" and "This week" are the
  API's flags, never computed in the browser; a month request never exceeds the API's 62-day range.
- The Department files tab shows only for a membership with a department and `custody.track`, the API's own rule.

**Deviations from the design note**: none recorded in the design; the note itself closes the split left by
portal-workflow (`useAlertCounts()`, `monthGrid()` and the `/files/sent` destination were deferred there).

**Left for later**: row 56 (Compose verification of the workflow and these screens in a browser); the reports screen
(row 39); row 53 browser checklist still with the owner.

## Owner decisions of 13 Oct 2026: filters, cause list screen, counsel code variants
- Filters on every list (portal-filters) and a Cause list screen for a chosen date and bench with Claim (portal-causelist) are added to the backlog right after portal-files-alerts, before the reports and audit screens and the Case Assistant.
- Counsel codes stay exact: normalisation remains upper case, collapsed whitespace and comma spacing only; a dot makes a different code, so variants such as `SC, ELEM. EDU` and `SC, ELEM. EDU.` are each mapped on the mapping screen (several codes may map to one department).

## Department input: Case_Handling.docx (13 Oct 2026)
- A department's description of how a case moves through its office (writ petition, action after the final order, contempt), with the counsel codes and officer names it searches on, kept as `docs/Case_Handling.docx`. Reviewed against the build: stages, sending the file (Option A to directorates and districts, referral departments), allotment and tracking (Option B), compliance alerts, appeals and contempt are covered.
- Owner decisions: add the missing stages (review petition filed, appeal dismissed/allowed, further appeal, complied after dismissal, Vakalatnama submitted, contempt disposed) as a reference-data migration (case-stages-extension); move department discovery (row 19) up after the Cause list screen, since departments find contempt cases by their officers' names; alerts to the officer named in a contempt case are parked until the owner gives the rule (named-officer-alerts).
- Note for setup: map counsel codes in the form the cause list prints them (`SC, SEC. EDU.`, `SC, ELEM. EDU`), not as the department wrote them (`SC, SEC. EDU`, `SC, ELEM, EDU`), since codes are matched exactly. The officer names can be entered as name patterns (both spellings for Pritam / Preetom Saikia); a name pattern alone scores 0.80, a possible match.

- 2026-10-13 — portal-filters: approved by the owner (one shared set of case filters in every list API and portal URL: words, cause-list date presets or any range, court and bench, next hearing date, case type, year, status, department where relevant; server-side; one FilterBar; GET /reference/benches; word search as the Search box everywhere; docs/design/portal-filters.md)

## Portal: one filter bar on every list (portal-filters) (2026-10-13)

Backlog row 59, design `docs/design/portal-filters.md` (approved by the owner 13 Oct 2026). No migration; no table, column, index or setting added, so `docs/schema/schema.md` is unchanged (every filter reads existing columns).

**What was built**
- Backend: `services/case_filters.py` (`CaseFilters`, `parse`, `conditions`, and the SQL pieces moved out of `case_search.py`), `api/filters.py` (shared query-parameter dependency); every list API now takes the same filters: `q`, `listed_from`/`listed_to`, `court_no`, `bench`, `next_from`/`next_to`, `case_type`, `year`, `case_status`, `owner`. This covers `/inbox/recommended|claimed|pool|transfers`, `/custody/held|sent`, `/alerts`, `/cases` and `/cases/search`.
- Own filters: `scored_for` on the pool ("Matched to department"), `other_office` on Transfers. Old names (`status`, `office`) stay accepted where they meant the same thing.
- `GET /reference/benches?days=` (court numbers and bench texts from recent cause lists).
- Portal: `FilterBar`, `DateRangeField`, `FilterChips`, `lib/filters.ts` (`LIST_FILTERS`), `useBenches()`; used on Recommended, Claimed, Pool, Transfers, Files (all tabs), Alerts and Search.
- Tests: backend `test_case_filters.py` (db and unit), `test_filters_write_nothing.py`, `test_custody_held.py`, additions to `test_api_inbox.py`, `test_api_cases.py`, `test_api_alerts.py`, `test_api_reference.py`; frontend `filterbar.test.tsx`, `filters.test.ts`, and updated inbox, files, alerts and search tests.

**Decisions and reasons**
- One set of filter names and one behaviour everywhere, because the owner asked for "a filter everywhere" and each tab behaved differently.
- Words are parsed as the Search box does (CNR, case number, `ref_no`, word prefixes over `search_vector`), replacing the inbox substring match. Advocates and counsel codes become searchable and the GIN index is used; a fragment in the middle of a word no longer matches.
- Cause-list date, court and bench are matched on the same cause-list entry; bench is "contains" on normalised text, since NAPIX has no judge master.
- Every filter only narrows what the list already returns; filtering is never audited and writes nothing (tested).
- Department filter per list: `owner` where cases are owned, `scored_for` on the pool, `other_office` on Transfers.

**Deviations from the design note** (recorded in the note's Deviations section): the department-code check runs where the session is, not in `parse`; length errors answer 400, not 422; the inbox refuses `owner`; next-hearing presets are today to today+6 and today+29; Search's total stays in its heading; `case_state=` in an old Search URL no longer filters; `/reference/benches` normalises spacing. Timings on the dev database were all under 0.6 s, so no index was proposed.

**Left for later**: a court-establishment filter once outlying benches' cases arrive; Compose browser check of the bars (with row 56). The Cause list screen (row 60) follows and may reuse `/reference/benches`.


- 2026-10-13 — portal-causelist: approved by the owner (Cause list screen for any date and bench in court order; published rows to every case reader with portal facts scoped on the server; other departments' recommendations only for State-wide readers; claimable includes the watcher claim; words on the printed row; the day fetch only for admin.napix_refetch; original PDF; docs/design/portal-causelist.md)

## Portal: the Cause list screen (portal-causelist) (2026-10-13)

Backlog row 60, design `docs/design/portal-causelist.md` (approved by the owner 13 Oct 2026). No migration; no table, column, index, reference code, function or setting added, so `docs/schema/schema.md` is unchanged (every read uses existing columns of `causelists`, `causelist_entries`, `causelist_bench_days`, `documents`, `fetch_queue`, `recommendations`, `case_ownership`, `cases`).

**What was built**
- Backend: `services/causelist_view.py` (dates, a day with its benches and lists, entries in court order with recommendation, owner and `claimable`, the list PDF), `api/routers/causelists.py`, schemas in `api/schemas.py`. Endpoints: `GET /causelists/dates`, `GET /causelists/{list_date}`, `GET /causelists/{list_date}/entries` (filters `bench_id` or `list_id`, `list_type`, `court_no`, `q`, `only`), `GET /causelists/lists/{id}/file` (inline needs `documents.view`, attachment needs `documents.download`). All need `cases.view_scope` or `cases.view_all`. Small changes in `services/documents.py` (`serve_stored`) and `services/ownership.py`.
- Portal: `/causelist` (day bar, bench select, list strip, entry table, ownership cell, Claim with the usual department choice), toggles with counts, the Hearings tab link from each listing to that day's list for its bench, the "Cause list" menu item after Search, `lib/causelist.ts`, messages and hooks; `frontend/openapi.json` and `schema.d.ts` regenerated.
- Tests: backend `test_api_causelists.py`, `test_causelist_view.py`, `causelist_support.py`, unit `test_causelist_view.py`; frontend `causelist.test.tsx`, `causelist.test.ts`, additions to `case.test.tsx`, `shell.test.tsx`, `routes.test.ts`.

**Decisions and reasons** (the five points the owner confirmed)
- Every case reader sees every stored entry, since the published cause list is court-public; recommendations, owner and claim are scoped per person on the server.
- Other departments' recommendations only to State-wide readers; department users see their own departments' recommendations.
- Claimable includes the watcher claim (recommended to my department but owned by another).
- Words match the printed entry text (parties, advocates, codes), not the case record.
- The missing-day fetch reuses the existing re-fetch button and its "already held" step, only for `admin.napix_refetch`.
- The list PDF is a court record and is not audited; Claim is audited as usual.

**Deviations from the design note** (full list in the note's Deviations section): `serve_stored` takes the store and a served name; a `causelist_day` row `done` with no list counts as `no_list`; a lone `from` or `to` takes the default span from the other end; court numbers sort via `numeric`; a case number in words also matches the printed case number of a row without a case; a merged case's row points to the survivor; the world's second department stands for FIN in tests; the state label shows for a held day only, the list type and court selects appear only with more than one value, and "Visible to me" carries no count.

**Left for later**: Compose browser check of the screen (with row 56); an index only if day-entries timing on the full load exceeds one second (row 64).

- 2026-10-13 — case-stages-extension: approved by the owner (seven stages: review petition filed, appeal or review dismissed, appeal or review allowed, further appeal filed (higher court), complied after dismissal of appeal or review; Vakalatnama submitted, contempt disposed; migration 0016 inserts the reference rows; docs/design/case-stages-extension.md)

## Case stages: appeal, review and contempt outcomes (case-stages-extension) (2026-10-13)

Backlog row 61, design `docs/design/case-stages-extension.md` (approved by the owner 13 Oct 2026). Source: the department's `Case_Handling.docx`.

**What was built**
- Migration 0016 (`0016_case_stages.py`, reference data only, no table or column change) inserts seven rows into `ref_case_stage` with `ON CONFLICT (code) DO NOTHING`: `review_petition_filed`, `appeal_dismissed`, `appeal_allowed`, `further_appeal_filed`, `complied_after_dismissal` (phase `appeal`, sort 180-220) and `vakalatnama_submitted`, `contempt_disposed` (phase `contempt`, sort 230-240). The catalogue is now 24 stages.
- The `Stage` enum gains the seven members after `CLOSED`; `aslms seed` carries the same phases and labels (`STAGE_PHASE`, `STAGE_LABELS`), so a migrated or a freshly seeded database gives identical rows.
- No API, permission, screen or frontend change: `GET /workflow/codes`, `POST /cases/{ref}/stages` and the Send file stage choice read the catalogue. The `stages.py` docstring was updated; no logic change.
- Tests: unit `test_case_stages_extension.py`; database `test_migration_0016.py`; additions to `test_api_workflow.py` (24 codes, a contempt stage set, an appeal stage set through custody send).

**Decisions and reasons**
- Labels "Appeal or review dismissed" and "Appeal or review allowed" (codes stay `appeal_dismissed` / `appeal_allowed`): one outcome stage covers both kinds of challenge, following Option C of the department's document. Labels are data and can change without a release.
- Ordered after the existing codes (no renumbering); each appears at the end of its phase group in the dialogs. No new phase. Gaps still count only `main` stages, so the new stages never create gaps.
- A reference-data migration, at the owner's request, is a change of convention (earlier `ref_*` additions were seed only), not a deviation from the plan. The migration hard-codes its rows and imports no application code.
- No audit row for the migration; recording a stage on a case is audited as before (`stage.set`).
- The downgrade refuses while any `case_stages` row uses a new code, otherwise deletes the seven rows (so a re-upgrade restores them active).

**Deviations from the design note** (in the note's Deviations section): migration written by hand with one insert per row; the no-op test also checks that a seeded label edit survives; a unit test compares the migration rows with the seed.

**Left for later**: alerts to a named officer in a contempt case (row 62, parked); any behaviour tied to a stage (for example stopping compliance alerts after "Contempt disposed") needs an owner rule.

- 2026-10-14 — Cause list screen, owner's decision on the review finding: recommendation labels stay as built. While a recommendation is open (status recommended), every member of the department sees its band and score on the Cause list entry, including directorate users on cases outside their directorate; once the department claims, dismisses or suggests the case elsewhere the label is gone. The published entries themselves are shown to every case reader.

- 2026-10-14 — department-discovery: approved by the owner with changes: automatic party-name discovery covers registration years 2025 onwards only (older cases arrive through case links); older years searched only when a user enters them on the Court search tab, with no call counts shown to users and a plain-words warning when the same search was made recently; live verification limited to 10 NAPIX calls, testing a blank reg_year first; docs/design/department-discovery.md

## Department discovery (department-discovery) (2026-10-14)

Backlog row 19, design `docs/design/department-discovery.md` (approved by the owner 14 Oct 2026 with changes). Plan §3.1 Table 4 and §5.4.

**What was built**
- Migration 0017 (`0017_department_discovery.py`): `discover` boolean on `office_keywords` and `office_name_patterns` (CHECK `ck_office_name_patterns_discover`: never on a regex); new tables `discovery_terms` and `discovery_hits`; enum values `fetch_kind.party_search`, `fetch_lane.discovery` (between `daily` and `load`) and recommendation origin `discovery`; the data step ticks existing discoverable rules.
- `services/discovery.py`: terms derived live from ticked active rules; a new term's first sweep (priority 43); a weekly sweep (priority 42, Saturday 02:00 IST); a manual sweep (`admin.data_load`); a user's request for older years. The `party_search` handler stores rows through `store_search_rows`, records hits, queues dossiers of found cases (41) and their order PDFs (49). Found cases are scored by the unchanged engine; nothing is assigned automatically.
- Runner: discovery rows are claimed only at or above `NAPIX_RATE_RESERVE` and while the window's discovery calls are below `NAPIX_DISCOVERY_SHARE` (default 100); when only discovery work waits and the share is spent the pass ends as a load-only block.
- API: `/admin/discovery` (summary, terms, term cases, search, sweep), `discover` on keyword and name-pattern endpoints, `GET /inbox/pool?found_for=`. CLI `aslms discovery status|terms|sweep`. Settings `NAPIX_DISCOVERY_SHARE`, `DISCOVERY_FROM_YEAR` in `.env.example`.
- Portal: "Search the court" tick and per-row toggle on the Keywords and name patterns forms; the Department mapping "Court search" tab; the Data collection "Discovery" tab; the discovery lane on the Load, Health and Queue screens; the pool filter "Found by our court search".
- Tests: unit `test_discovery_terms.py`; database `test_discovery_rules.py`, `test_discovery_run.py`, `test_discovery_weekly.py`, `test_migration_0017.py`, `test_api_discovery.py`, `test_api_discovery_negative.py`, `test_cli_discovery.py`; portal `discovery.test.tsx`, `discovery.test.ts`, additions to `mapping.test.tsx` and `inbox.test.tsx`.

**Decisions and reasons (owner's, 14 Oct 2026)**
- Automatic discovery covers registration years 2025 onwards only (`DISCOVERY_FROM_YEAR`); older cases come in through case links. The design's 90-day full sweep back to 2000 and the two-recent-years split were dropped; the first and weekly sweeps cover the same range.
- Older years only when a user enters a name and years on the Court search tab (`POST /admin/discovery/search`, audited `discovery.sweep`). Users see no call counts or allowance; the screen says the court is being searched and results appear as found. A repeat of a name and year already searched is answered with "already searched on <date>; search again?" (409 `searched_before`, `force` to repeat), following the already-held rule of the data-load console. Counts and the allowance appear only on the Data collection screens.
- The name must be one of the caller's terms (400 `not_a_term`), so each found case has a department that sees it and a rule that scores it.
- Discovery has its own lane and share, so it cannot starve the daily cycle and the historical load is not paused by it.

**Deviations from the design note** (full list in its Deviations section): single year range for every automatic sweep (no `scope` or `--full`); the search endpoint and its 409 rule; re-adding a deactivated rule keeps its `discover` value; the weekly job creates missing term rows; tests grouped differently from the plan.

**Left for later**
- Live verification (owner's go-ahead, limited to 10 NAPIX calls with `NAPIX_DISCOVERY_SHARE=10` for that run): try the party-name search with a blank year first and record in `napix_integration_notes.md` §7 whether the gateway accepts it; then one name for 2025 and 2026. Not run in this cycle; the share returns to 100 afterwards.
- Compose verification of migration 0017 and the portal tabs (design Verification steps 2-9).

- 2026-10-14 — department-discovery live check (owner-approved, at most 10 NAPIX calls; 4 used): Search by Party Name refuses a blank `reg_year` (606 INVALID_REG_YEAR), so discovery stays one call per registration year; the court matches `litigant_name` as the whole phrase. "NARAYAN KONWAR" (pending): 52 cases registered in 2025 and 103 in 2026, all contempt cases or applications in them; 16 of the 2025 cases were already held, 36 were new. Recorded in napix_integration_notes.md §7.

## Owner decision of 14 Oct 2026: no re-fetch questions
The user experience stays friendly: no "already held / already searched — fetch again?" question anywhere. A court search for a case already held opens the case and updates its details from the court; the Court search tab searches every time; data-collection re-fetches and loads over held days simply update. Limits (per-user hourly limit, budget bands, stored order PDFs not downloaded again) stay silent and automatic, with one plain line when reached. This replaces the owner's rule of 11 Oct 2026 (data-load-console: "it should alert me") and department-discovery decision 2's warning. Backlog row no-refetch-prompts, before the reports screen.

- 2026-10-14 — Correction to the owner decision "no re-fetch questions" above, on reflection the same day: everything stays as built except the Court search tab, where a name and year may be searched as often as the user likes with no "searched before" warning (department-discovery decision 2's warning removed). The Search page's court search and the Data collection screens keep their "already held, fetch anyway?" questions; the owner's rule of 11 Oct 2026 stands for them. Row 69 done.

- 2026-10-14 — portal-reports: approved by the owner (Reports tabs per report the caller may run; scope Whole State or a department; periods with presets; parameters in the URL; Excel and PDF downloads after the on-screen report, audited by the server; two read-only API additions: department names in GET /reports and 503 report_timeout; snapshots, scheduled e-mail reports and call-log retention parked as reports-followups; docs/design/portal-reports.md)

## Portal: the Reports screen (portal-reports) (2026-10-14)

Backlog row 39, design `docs/design/portal-reports.md` (approved by the owner 14 Oct 2026). Plan §5.10. No migration, no new table or column.

**What was built**
- Portal: `/reports` with one tab per report the caller may run (`/reports/pending-cases`, `/hearings-disposals`, `/pending-actions`, `/data-health`), taken from `GET /reports`; the form (scope, period presets and own dates, holding department, "List the files"), the on-screen report, the Excel and PDF buttons shown once the report has loaded, and a note that downloads are audited. Parameters live in the page address so a report can be bookmarked and Back restores the choices. A report runs when its tab opens with defaults. Components in `frontend/src/components/reports/`, helpers in `src/lib/reports.ts`; the Reports navigation entry is now built.
- Links: dashboard State section to Reports and each department section to that department's reports; data-health report and Data collection Health link to each other; pending actions links to Files and each file to its case page.
- Two read-only API additions: `GET /reports` now also returns `departments` (code, name, `is_active`) for every code its items list, so an inactive department that still owns cases is named; a report past the statement timeout answers 503 `report_timeout`, which the screen explains ("took too long, try a shorter period"). Other operational errors are not mapped.
- Tests: `backend/tests/db/test_api_reports.py` (`test_catalogue_names_its_departments`, `test_report_timeout_is_503`, `test_other_operational_errors_are_not_mapped`), `test_reports.py` adjusted; portal `reports.test.tsx`, `lib/reports.test.ts`, additions to `dashboard.test.tsx`, `data.test.tsx`, `shell.test.tsx`, `routes.test.ts`.

**Decisions and reasons**
- The API stays the authority on which reports, scopes and departments a caller may use; the screen builds tabs and choices from the catalogue and renders nothing private (no remarks, notes, documents or party names). Viewing writes nothing; only downloads are audited, by the server.
- State users default to Whole State; department users have their department filled in. Hearings and disposals opens on this month, data-health on the last 7 days.
- A timeout is a 503 the user can act on, not an error page.

**Deviations from the design note** (its Deviations section): page files pass the URL parameters from the server; only sections whose rows carry `ref_no` are paged (50); the truncated line is shown beside the API note; totals row drawn with `td` in `tfoot`; `QUERY_CANCELED` imported from `services/audit_search.py`; the catalogue is not retried on 403; the Health "Period report" link sits above the snapshot.

**Left for later**: month-end snapshots and trends, scheduled e-mailed reports and a retention job for `napix_call_log` (row 70, each needing an owner rule); drill-down from an aggregate row to a case or file list. The owner's browser check follows the design's Verification section.

- 2026-10-14 — portal-audit-health: approved by the owner (Audit log screen for the super admin and Auditor type: newest entries first, filters in the URL, actions grouped by plain names, entry page with before/after, audit-trail links from case, user and office pages for audit readers only; frontend only; department-scoped view, audit.searched rows and export parked as audit-followups; docs/design/portal-audit-health.md)

## Portal: the Audit log screen (portal-audit-health) (2026-10-14)

Backlog row 41, design `docs/design/portal-audit-health.md` (approved by the owner 14 Oct 2026). Plan §5.13. Frontend only: no migration, no table or column, no new function or setting, no backend change; `docs/schema/schema.md` is unchanged.

**What was built**
- Portal: `/audit` (search) and `/audit/[id]` (one entry) over the existing `GET /audit`, `GET /audit/actions` and `GET /audit/{id}`. The "Audit log" menu entry shows only when `readsAudit(me)` holds (super admin, or a membership with `audit.view` and `cases.view_all`).
- The search opens on the newest 50 entries and loads older ones with More (keyset cursor). Filters use the API's own parameter names and live in the page address: person (e-mail or login id, name contains), case (`ref_no` or CNR, merged cases included), office (department then unit), action (grouped under plain headings with "All ... actions" per group, codes as stored), period (any time, today, last 7 days, last 30 days, own dates), and a "More filters" section (about the user, record type, record id). Refusals show under the field concerned.
- The list shows time to the second in IST, action, who (name, designation, office or "System"), the case link and the record; name, office and action narrow the search. The entry page shows every detail including IP address and browser, a before/after table with changed marks, and `{length, sha256}` values as "Text not kept in the log" (note text and custody remarks are never in the log). Links: all entries for this case, by this person, for this record.
- "Audit trail" links for audit readers only: case page header, user admin page (entries by and about the user), office page (entries by the office).
- New code: `lib/audit.ts`, `readsAudit` in `lib/can.ts`, `formatDateTimeSeconds` in `lib/format.ts`, `components/audit/*`, `useAuditActions()`, route and crumb rules, an `audit` group in `lib/messages.ts`.
- Tests: `lib/audit.test.ts`, `components/audit/audit.test.tsx`, additions to `case.test.tsx`, `admin.test.tsx`, `routes.test.ts`, `format.test.ts`.

**Decisions and reasons**
- The API stays the authority on who may read; the menu and links are display only. Viewing and searching write nothing (audit-screens decision 3 stands).
- Actions are shown as stored codes grouped under plain names, not a label per code: the code is what an auditor quotes, and the list grows with every item.
- Filters in the URL so a search can be bookmarked or sent to another permitted reader.

**Deviations from the design note** (its Deviations section, nine items): a super admin without `audit.view` sees no entry or links; a URL whose filters fail the browser checks is not sent; the action list is requested after the search answers; the 503 text is the screen's own; with "Choose dates" the period refusal shows under "To"; the entry's Back link uses `sessionStorage`, not the referrer; a 422 on the entry id reads as 404; an `office` code that is not an active department is kept and shown as its code; "More filters" is a native `<details>`.

**Left for later**: row 71 `audit-followups` (parked, each needs an owner rule): a department-scoped audit view, `audit.searched` rows, export of an audit search. A person picker for the Person field; row 42 API hardening. The owner's browser check follows the design's Verification section.

- 2026-10-17 — next-date-extraction: approved by the owner (next dates read from stored order text by versioned rules: a written listing date used at once, a returnable date or a period always confirmed, unclear and no-text orders to an enter queue for claimed cases; pending rows never drive alerts; manual next dates; review alert; migration 0018; portal screens split into portal-next-dates; periods by rule until SourceTrace (row 37), calendar months, no weekend or holiday adjustment; docs/design/next-date-extraction.md)

- 2026-10-17 — next-date-extraction: owner's decision after the review stopped the cycle: periods counted from the order date and always confirmed by a user (as designed); dates after after / on or after / from / onwards / not before / commencing need confirmation; another matter's date or two dates in a direction read unclear; only plain directions are firm; written into the design note.

- 2026-10-17 — next-date-extraction, owner's second decision (option B) after the review stopped the cycle again: an order's date is firm only when it equals the court's own date for the case (NAPIX next hearing date or a cause-list listing); everything else is a suggestion confirmed by a person, and a suggestion becomes firm automatically when a matching court date arrives later; more period wordings counted from the order date.

## Next dates from orders (2026-10-17)
Backlog row 26, design `docs/design/next-date-extraction.md` (approved by the owner 17 Oct 2026; deviations 1-16), branch `feature/next-date-extraction`, migration 0018, in review. The portal screens are split into row 73 `portal-next-dates`.

**Built**
- Migration 0018: `orders` gains `next_date_status` (`pending` / `specific` / `period` / `unclear` / `none` / `no_text`), `next_date_found`, `next_date_rule`, `next_date_phrase`, `next_date_rules_version`, `next_date_read_at`, with two CHECKs and a partial index on pending orders; `next_dates` gains its CHECKs, a unique key and a partial index on pending rows; reference rows `next_date_review` (alert kind), `next_date_reviewed` and `next_date_entered` (events); `next_dates.review` described in the seed.
- `services/next_date_rules.py` (pure, `RULES_VERSION = 1`): reads the court's text of an order and gives a status, a date, a rule name and the court's sentence. `services/next_dates.py`: the reader, the review queue (confirm items and enter items), confirm / reject (with an optional replacement date) / enter, supersede and expire, the effective next date, and the match against the court's own date. `services/visibility.py` gains `working_condition_for`.
- API: `GET /next-dates/review`, `POST /next-dates/{id}/confirm`, `POST /next-dates/{id}/reject`, `POST /cases/{ref}/next-dates`, `GET /cases/{ref}/next-dates`; the case overview, Orders tab and dashboard gain next-date fields. `aslms next-dates read | status | sample`. Celery beat `next-dates-read` every 5 minutes (`job_runs` row `next_dates_read`; no NAPIX or SourceTrace call). Settings `NEXT_DATE_BATCH`, `NEXT_DATE_UNCLEAR_DAYS`, `NEXT_DATE_MAX_AHEAD_DAYS` in `.env.example`.

**Decisions and reasons**
- Option B (owner, 17 Oct 2026): an order's date is firm only when it equals the court's own date for the case (`cases.next_hearing_date` or a cause-list listing); every other reading is a suggestion that a person confirms. Reason: fixed rules over free court English always leave edge cases (the review found "the connected appeal is slated to be listed on ..." read as this case's date), so a wrong reading must never raise an alert unchecked. Option A (confirm everything) was rejected as too many clicks; option C (more tuning) as endless.
- A pending suggestion becomes firm by itself when the court's date later matches (system closure to `not_needed`, `needs_review` left true, no reviewer); the match runs at reading time, at the start of each reader run and after the dossier, status and cause-list updates.
- Periods are counted from the order date by rule (calendar months, no weekend or holiday adjustment) and always go to a person unless the court's date agrees; SourceTrace reading stays row 37.
- Pending rows never drive alerts or the calendar; a newer order without a usable date closes the dates of older orders; unclear and no-text orders of claimed cases go to an enter queue; manual dates get an `NXT` ref and are never deleted.
- Rules version stays 1 because no order has been read yet in the dev database.

**Deviations from the design note**: sixteen are recorded in its Deviations section (the text cap keeps the end of the order; listing verbs, nouns and deadlines are not listing dates; reported dates of other matters are no candidate; the words between verb and date must be a closed list to be plain; the `qualified_date` rule; a confirm for a passed date answers 409 `date_passed`; the option B match and its extra period wordings). Review stopped the cycle three times; each round's blocking findings are built and tested.

**Measured** (read-only dry run on the dev database, 17 Oct 2026, 32,091 pending order rows with text): 58.5% `list_on_date`, 19.7% `period`, 3,260 `unclear`, 2,091 `none`. Of the 2,778 rows a first run would write, 2,089 (75%) equal the court's date and are firm at once, 689 go to a person to confirm, and 504 orders would ask for a date. The hand check of the sample of 20 is not yet done (row 74).

**Left for later**: row 73 portal screens (queue page, case next-date block, Orders reading column); row 74 follow-ups and the first live read; row 37 SourceTrace reading of directions; row 27 compliance directions as alert sources.

- 2026-10-17 — portal-next-dates: approved by the owner (review list as a tab of Alerts & calendar, confirm asks once, separate Next date from orders card, department count vs own items explained, plain-words labels, workflow.next_dates flag; designed ahead in a separate worktree; docs/design/portal-next-dates.md)
- 2026-10-17 — search-court-advocate-filing: approved by the owner with the go-ahead for a live probe of at most 10 NAPIX calls before the build; outcome rules (a key with no column pauses for a migration amendment, an unsubscribed API is dropped); advocate hits stored without details; names up to 99 characters; court-call counts removed from the Search page; Data collection fetch stays at three kinds (docs/design/search-court-advocate-filing.md)

## Portal next dates (2026-10-17)
Backlog row 73, design `docs/design/portal-next-dates.md` (approved by the owner 17 Oct 2026; deviations 1-6), branch `feature/portal-next-dates`, no migration, in review. No schema change, so `docs/schema/schema.md` is unchanged.

**Built**
- Backend (one small addition): `workflow.next_dates` on the case workflow block (`CaseWorkflowActionsOut`, `services/workflow_actions.available`): true when the case is owned and an acting membership holds `next_dates.review`, the same rule `next_dates._check_write` runs. Tests in `tests/db/test_workflow_actions.py`; `frontend/openapi.json` and `schema.d.ts` regenerated.
- Portal: the review list at `/alerts/next-dates` (a tab of Alerts & calendar; confirm, reject with an optional replacement date, enter a date), the case page's next-date block with Enter next date and a "Next date from orders" section on Hearings, the reading column on the Orders tab, the dashboard "Recent next dates from orders" table and link to the queue; `AlertLink` for alerts of kind `next_date_review`. Code in `components/nextdates/`, `lib/nextDates.ts`; tests `nextdates.test.tsx`, `nextDates.test.ts` and additions to the case, alerts, dashboard, timeline and routes tests.

**Decisions and reasons**
- Who may act comes from the server flag, not the menu, so the screen never offers a button the API would refuse (decision 3). The dashboard has no such flag, so it shows a pending date as "Waiting for confirmation" (deviation 4).
- Confirm asks once; plain-words labels for rules and statuses (`T.nd.rules`).

**Deviations from the design note**: six, in its Deviations section: branch cut from `main` after row 26 was squash-merged; the `qualified_date` rule name; `date_passed` (409) given its own text; dashboard status words; `AlertLink` moved to its own file and the dialogs kept in one file; "n items match" wording.

**Left for later**: row 74 `next-dates-followups` (first live read, hand check of the sample, backend follow-ups). The owner's browser check follows the design's Verification section.

## Court search by advocate name and filing number (2026-10-18)
Backlog row 21, design `docs/design/search-court-advocate-filing.md` (approved by the owner 17 Oct 2026), branch `feature/search-court-advocate-filing`, no migration, in review. No new table or column, so `docs/schema/schema.md` is unchanged; the new NAPIX paths are in `docs/schema/napix_coverage.md` section D and `docs/specs/napix_field_inventory.md`.

**Built**
- Live probe (owner's go-ahead, 5 of the 10 allowed NAPIX calls, switch set for that run only, every attempt in `napix_call_log`); samples `docs/specs/samples/advocate_name_2026-10-18-p1/p3/p4.json` and `filing_2026-10-18-p5.json`; `docs/napix_integration_notes.md` section 7 updated.
- `aslms napix-check` gains the `advocate_name` and `filing` steps and `--max-calls`; every attempt is now recorded through a recorder and flushed in a `finally`, and the command refuses to start if the database cannot be reached.
- `POST /cases/search-court` gains the kinds `advocate` and `filing` (`services/court_search.py`, `api/schemas.py`); `NapixHighCourt.search_advocate` accepts `reg_year=None` for the probe only; `case_search.items_for` builds court-search results in one query.
- Portal: "Advocate name" and "Filing number" on the Search page's court search, with `field=advocate` read from the URL; the Search page no longer shows court-call counts.

**Decisions and reasons**
- A probe gated the build because the spec PDF had been wrong before for the party search. Results: advocate name works (rows carry `cino, pet_name, reg_no, reg_year, res_name, type_name`); `reg_year` is required (blank gives 606 `INVALID_REG_YEAR`); the honorific does not matter; the court matches part of a name (surname alone returned 325 rows including the 36 of the full name), so the hint asks for the full name. Filing number works (rows carry `cino, type_name, fil_no, fil_year, pet_name, res_name`; the held case was returned). Every key already had a home, so no migration.
- Advocate hits are stored without dossier details and `case_advocates` is not written from them; filing works like case number (local first, then one call).
- Users see no call counts (owner, 14 Oct 2026); the Data collection fetch keeps its three kinds.
- napix-check logs every call it makes, applying the "every call is logged" rule to the one command that broke it.

**Deviations from the design note**: listed in its Deviations section. In short: the build was split at the probe gate; filing rows carry no registration number, so a new case from one has no case number until its dossier arrives; `type_name` of a filing row fills only `case_type_text`; gateway error names 606, 607, 608 and 614 added (609 left unnamed); the napix-check options are validated before any call.

**Left for later**: P6 (an unregistered held case) was not run because the dev database holds none; search by Act, Bar registration number, neutral citation and caveat are not covered; advocate search in department discovery is not planned. The owner's browser check follows the design's Verification section.

- 2026-10-18 — safety-fixes: approved by the owner (api, worker and scheduler as aslms_app with the password from .env set by aslms db-roles; empty NAPIX 200 answers retried on a 10 min / 1 h / 6 h / 24 h / 72 h ladder with a fault pause; the weekly sweep covers every case never fully fetched; permanent failures in source_failures; failed rows revived; advocate searches store 25 at once, up to 300 in the background, more asks for a longer name; migration 0019; docs/design/safety-fixes.md)
- 2026-10-18 — deployment-checklist (rows 16, 77, 78): approved by the owner with the recommended defaults: pilot on the owner's machine on the office LAN (an SDC VM uses the same files), the machine's LAN name with an internal CA, the State government mail relay (Mailtrap sending until then, never the sandbox), backups every 6 hours with up to 6 hours of acceptable loss and the stated retention, a weekly copy to an encrypted external drive, monitoring alerts to the super admin, PgBouncer now, APP_ENV=prod on the pilot, upgrades as an explicit migrate step. Deviations accepted: monitoring and PgBouncer as rows 77 and 78 after row 16 (both before the pilot); aslms_readonly gains pg_monitor; monitoring screens on loopback only; docker compose up no longer migrates an existing database; the sample-of-20 definition and pass rule of decision 19 (docs/design/deployment-checklist.md)

## Safety fixes: application role, NAPIX recovery, capped advocate searches (2026-10-18)
Backlog row 76 (audit items Top 1 and Top 4 of `docs/audits/2026-10-18-independent-audit.md`, and item 1 of row 75), design `docs/design/safety-fixes.md` (approved by the owner 18 Oct 2026), branch `feature/safety-fixes`, migration 0019, in review. No new table or column.

**Built**
- Database role: Compose `api`, `worker` and `scheduler` connect as `aslms_app` (password `ASLMS_APP_PASSWORD`, required by Compose `:?`); `init` alone keeps `POSTGRES_USER` and now runs `alembic upgrade head && aslms seed && aslms db-roles`. `aslms db-roles` (in `cli/db.py`) sets the `aslms_app` password (and `aslms_readonly` when set) on every run with a quoted literal, never printed; it exits 1 on an empty, short (< 16), badly-charactered or default password, so `init` fails and the services do not start. `.env.example` corrected.
- NAPIX recovery: an empty or non-JSON HTTP 200 is `NapixEmptyResponse` (a `NapixUnavailable`), not retried inside the call; the queue retries on the ladder 10 min / 1 h / 6 h / 24 h / 72 h and marks `failed` after the sixth attempt (`MAX_ATTEMPTS = 6`); a request-lane enqueue brings a pending row's `not_before` forward; the runner pauses after `NAPIX_FAULT_STREAK` consecutive gateway failures for `NAPIX_FAULT_PAUSE_SECONDS`; the weekly sweep adds every non-merged case never fully fetched (by CNR, else `<est>|<number>`); rows that fail for good are mirrored into `source_failures` as `fetch_<kind>` (`services/source_failures.py`) and resolved when the row later ends done or skipped; `aslms queue-retry-failed --kind --lane` (audited `napix.queue_retry_failed`).
- Advocate searches: the first `NAPIX_ADVOCATE_STORE_NOW` new cases are stored in the request; up to `NAPIX_ADVOCATE_STORE_MAX` distinct CNRs the rest are queued as `search_rows` rows (one `napix_responses.id` each, no NAPIX call) and stored by the Celery task `aslms.store_search_rows` (kicked after commit, beat every 2 minutes); beyond the maximum nothing more is stored and the answer asks for more of the name. `CourtSearchOut` and the `case.search_court` audit row carry `court_cases`, `queued`, `not_stored`; the portal shows both notices.
- Tests: grants test for every table, an API flow under `aslms_app`, ladder, mirror, sweep, fault pause, advocate cap and background storing, `aslms db-roles` refusals and success and failure paths.

**Decisions and reasons**
- Evidence from the call log drove the fix: 9,668 empty 200 answers from `hc-cnr-api/CNR` in 30 days, the next call failing 89 % of the time, so waiting at the queue works and in-call retries only spend the allowance; 733 of the 736 failed dossier rows were this fault.
- `queue.LOCAL_KINDS` keeps `search_rows` out of the NAPIX runner so quota bands and window waits never hold it up.
- A password change is applied on every `init` run, which a one-time migration could not do.
- The empty-body fault is recorded in `docs/napix_integration_notes.md`.

**Deviations from the design note**: eight, in its Deviations section: audit numbers only on an `ok` advocate search; the API-flow test sets the role per connection (session level) because the app commits per request; `queue.claim` re-reads the claimed row; `search_rows` enqueued with `requeue=True` and skipped when the response is gone; `db-roles` also refuses a bad readonly password; `hc.advocate_rows` is the existing extractor; the grants test excludes DELETE on append-only `sourcetrace_ingestions`; the queue kind label in the portal.

**Left for later**: migrations still run as the cluster superuser, not `aslms_owner` (rows 16 and 80); the token endpoint's intermittent 401s (row 79); `job_runs` stuck in `running` (row 80); row 75 items 2 and 3 remain. Integrator, after merge and with `ASLMS_APP_PASSWORD` set in `.env`: `aslms queue-retry-failed --kind dossier` and `--kind status_batch` once.

## Deployment checklist, Part A: a closed-network pilot that is safe to run and recover (2026-10-19)
Backlog row 16 (rows 77 and 78 are Parts B and C, built later), design `docs/design/deployment-checklist.md` (approved by the owner 18 Oct 2026), branch `feature/deployment-checklist`, in review. No table, column or migration. Runbook: `docs/operations.md`.

**Built**
- Compose: only `proxy` publishes ports (443, and 80 redirecting); `postgres`, `redis`, `api`, `web` and `clamav` publish none. `compose.dev.yml` publishes loopback ports for development and puts `proxy` in profile `proxy`; `compose.clamav-mirror.yml` and `compose.clamav-offline.yml` cover ClamAV without internet. nginx proxy config under `infra/proxy/` (limits, health check), pinned images, hardened services, a Redis password and health check, a `backup` service, an explicit `migrate` service.
- `aslms ops` commands (`cli/ops.py`): `preflight` (names failing settings, never prints values; refuses weak or default secrets, and in `APP_ENV=prod` the unsafe settings), `db-guard`, `role-passwords`, `migrate`, `backup`, `backup-scheduler`, `backup-status`, `restore-check`, `restore`, `repair-jobs`, `load-report`, `sample-cnrs`, `make-cert` (internal CA, EC P-256). Services: `preflight`, `db_guard`, `backups`, `job_repair`, `load_report`, `certs`.
- Backups every `BACKUP_INTERVAL_HOURS` (default 6) at minute 30 IST, with retention settings `BACKUP_KEEP_*` (pruning dump sets only, never the store mirror); a weekly restore check Sunday 04:30 IST into a scratch database.
- Portal: client address taken from the trusted proxy hop only, a throttled-sign-in message, pinned base image (rows 43 and 44 items). Tests: `test_deployment_ops`, `test_backups_unit`, `test_ops_unit`, `test_preflight`, `test_deployment_compose`, `test_proxy_config`, and frontend `api.test.ts`.

**Decisions and reasons**
- One Compose stack on one host serves the owner's machine and a State Data Centre VM unchanged.
- `docker compose up` no longer applies migrations to an existing database; upgrades are an explicit, backed-up `migrate` step. This changes the old note in `compose.yml` and the 1 Oct Compose decision.
- `init` runs `aslms ops preflight && aslms ops db-guard && aslms db-roles && aslms seed`, so a bad secret stops every service. A live check found the dev `.env` still carrying the default `ASLMS_READONLY_PASSWORD`; preflight refused it as designed and the owner was asked to replace it.
- The owner's credentials never reach `api`, `worker` and `scheduler` (row 82): Compose blanks `POSTGRES_PASSWORD` and `ASLMS_MIGRATE_URL` for them.

**Deviations from the design note**: listed in its "Deviations made while building Part A". In short: `db-roles` extended rather than a second step; preflight reads four more settings and also checks `ASLMS_READONLY_PASSWORD` and URL-safe passwords; image tags pinned (nginx at the minor version); `COMPOSE_PATH_SEPARATOR=:` in `.env.example`; ClamAV mirror set in `freshclam.conf`; beat's schedule file in `/tmp` because the image runs as an unprivileged user (review fix).

**Left for later**: monitoring (row 77) and PgBouncer (row 78); migrations still run as the cluster superuser (row 80); the owner-run checks, the load counts and the sample-of-20 result are row 85; EICAR live test is row 24.

- 2026-10-19 — deployment-checklist dev cut-over on the owner's machine: new .env values (COMPOSE_PATH_SEPARATOR, COMPOSE_FILE with the dev override, REDIS_PASSWORD, PORTAL_BASE_URL); stack up with only 127.0.0.1 ports for postgres, api and web, Redis internal with a password; init found the database at head (0019) and set both role passwords; services connect as aslms_app; portal smoke passed; first backup 18:48 (352 MB dump and manifest; store copy running). Found: the root-owned document store refused writes from uid 10001 (fixed with chmod; runbook and row 86 item 9).

## Deployment monitoring, Part B (2026-10-19)
Backlog row 77 (split from row 16), design `docs/design/deployment-checklist.md` Part B, decisions 22-28 (approved by the owner 18 Oct 2026; `docs/design/deployment-monitoring.md` is a pointer to it), branch `feature/deployment-monitoring`, in review. One migration: 0020. Runbook: `docs/operations.md`.

**Built**
- Compose profile `monitoring`: Prometheus, Alertmanager, Grafana, Flower, the postgres and redis exporters and the ASLMS operations exporter; interfaces on 127.0.0.1 only. Profile `monitoring-host` adds node-exporter and cadvisor for a Linux VM.
- `aslms ops metrics` (`services/ops_metrics.py`, read-only, as `aslms_readonly`, each reading in a READ ONLY transaction): queue, jobs, worker liveness, NAPIX window, mail, backups, disk, ClamAV signatures, portal probe and certificate expiry. `--once` prints one reading.
- API request metrics (`api/metrics.py`) on internal port 9100: `aslms_api_requests_total{method,route,status}` and `aslms_api_request_duration_seconds`, by route template.
- Alert rules (17, `infra/prometheus/rules.yml`) tested with `promtool test rules infra/prometheus/rules.test.yml`; Alertmanager mails them through the SMTP settings; three provisioned dashboards (overview, PostgreSQL, Redis and Celery).
- Migration 0020: `GRANT pg_monitor TO aslms_readonly` (downgrade `REVOKE`). Preflight now requires `ASLMS_READONLY_PASSWORD`, `GRAFANA_ADMIN_PASSWORD` and `FLOWER_BASIC_AUTH`. Tests: `test_ops_metrics_unit`, `test_ops_metrics`, `test_api_metrics`, `test_compose_monitoring`, `test_migration_0020`, `test_preflight`.

**Decisions and reasons**
- Grafana has no SQL data source; only the exporters read the database, and as the read-only role.
- Database URL defaults use `127.0.0.1`, not `localhost`: on Windows `localhost` tried `::1` first and each connection waited 5 to 20 seconds, which made the tester's database tests crawl.
- Alertmanager renders its configuration in an entrypoint script, with the SMTP password in a mode-600 file, because no image renders environment variables.
- Flower is not scraped (its metrics sit behind basic auth); the Celery queue length comes from the redis exporter.

**Deviations from the design note**: listed in its "Deviations made while building Part B". In short: two more gauges (disk total, oldest queued mail); an unmatched route is counted as `unmatched`; JobLate is three rules with a `late_after` label; ServiceDown also fires on `pg_up == 0`; the ops exporter sits on `default` and `edge`, not `portal`; the three new secrets are required even without the profile.

**Verified**: full suite `1471 passed` in 27 minutes on a quiet Postgres; `promtool check` and `promtool test rules` pass; in a scratch Compose project all seven Prometheus targets were up, Grafana and Flower refused anonymous access.

**Left for later**: migration 0020 is not applied to the dev database and the dev `.env` lacks the three new values (row 87, with the test-alert e-mail check); PgBouncer (row 78); the owner-run deployment checks (row 85); row 86 items.

## Deployment PgBouncer, Part C (2026-10-20)
Backlog row 78 (split from row 16), design `docs/design/deployment-checklist.md` Part C, decision 29 (approved by the owner 18 Oct 2026; `docs/design/deployment-pgbouncer.md` is a pointer to it), branch `feature/deployment-pgbouncer`, in review. No migration. Runbook: `docs/operations.md` section 18.

**Built**
- `infra/pgbouncer` (Dockerfile and entrypoint): Alpine with PgBouncer 1.25.1 (`>= 1.21`), uid 10001. The entrypoint writes `pgbouncer.ini`, an HBA file and a mode-600 `userlist.txt` into a tmpfs. `pool_mode = transaction`, `max_client_conn 200`, `default_pool_size 20`, `max_prepared_statements 200`, empty `server_reset_query`. The three values are `PGBOUNCER_MAX_CLIENT_CONN`, `PGBOUNCER_DEFAULT_POOL_SIZE` and `PGBOUNCER_MAX_PREPARED_STATEMENTS` in `.env.example`.
- Compose: service `pgbouncer` on 6432, internal only, started after `init`. `DATABASE_URL_SYNC` of `api`, `worker` and `scheduler` points at `pgbouncer:6432`; `init`, `migrate`, `backup` and the exporters stay direct to Postgres. `aslms ops migrate` and `restore` stop `pgbouncer`, and their refusal hints name it.
- Monitoring: `pgbouncer-exporter` (v0.12.1) with its Prometheus scrape job, alert `PgBouncerClientsWaiting`, and `pgbouncer_up == 0` added to `ServiceDown`, with promtool tests.
- Tests: `test_pgbouncer` (including the source scan `test_no_session_level_postgres_features` refusing session-level Postgres features in `backend/aslms`, and `test_compose_pgbouncer_urls`), plus changes to `test_compose_monitoring` and `test_deployment_compose`.

**Decisions and reasons**
- Transaction mode with prepared statements tracked, so the pool stays small; session-level features (advisory session locks, `LISTEN`, `SET` outside a transaction and the like) are therefore refused by a source test rather than found in production.
- Migrations, backups and restores bypass the pool because they need session state and the owner's role.

**Deviations from the design note**: listed in its "Deviations made while building Part C". In short: the build task named a note that did not exist, so the pointer file was created; `auth_type = hba` with SCRAM on every line, so `aslms_app` reaches only the application database and `aslms_readonly` only the console; the exporter signs in as `aslms_readonly` (a `stats_users` entry, no new secret, `admin_users` empty); the "clients wait 5 minutes" alert is queued clients for `for: 5m` because `query_wait_timeout` would refuse a client first; `ignore_startup_parameters = extra_float_digits` and no Unix socket.

**Left for later**: the owner-run checks on the real stack (row 89); migration 0020 and the dev `.env` additions of row 87 still apply; the owner-run deployment checks (row 85); row 86 and 88 items before the pilot.


- 2026-10-20 — pre-pilot-hardening: approved by the owner (backup dump exempt from the idle timeout, APP_ENV limited to dev/test/prod, store-check in init, worker liveness from the latest claimed row, role passwords as SCRAM verifiers, libpq 17+ floor, PgBouncer pinned with a login healthcheck, statement-based session-feature scan; docs/design/pre-pilot-hardening.md)

## Pre-pilot hardening (2026-10-20)
Backlog row 94 (rows 81, 90, 91, 92 and 93 in full; row 86 items 1, 5 and 9; row 88 item 1), design `docs/design/pre-pilot-hardening.md` (approved by the owner 20 Oct 2026), branch `feature/pre-pilot-hardening`, in review. No migration, table, endpoint, permission or audit action. Runbook: `docs/operations.md` sections 3, 4, 6, 17 and 18.

**Built**
- Backups: `backups.dump()` runs `SET LOCAL idle_in_transaction_session_timeout = 0` first in its REPEATABLE READ transaction, so a `pg_dump` longer than the server's 15-minute idle limit no longer has its snapshot session killed; every other session keeps the limit.
- `APP_ENV` is `Literal["dev", "test", "prod"]`: `production`, `Prod` or empty stop every process when the settings load. `aslms ops preflight` prints `preflight fatal: APP_ENV: must be dev, test or prod` and exits 1. Preflight has a third level, `fatal`, that stops the start at every `APP_ENV`.
- `aslms ops store-check` (`services/store_check.py`), run by `init` right after preflight with `./data:/data` mounted: creates a missing `/data/store`, makes a real write probe in the store and each first-level folder, and on failure exits 1 with the Linux `chown` and the Docker Desktop `chmod` remedies and a pointer to `docs/operations.md` section 6.
- Worker liveness: gauge `aslms_worker_alive_timestamp` = the later of the latest `queue-run` pass start and the latest `fetch_queue` claim (not `search_rows`, which the scheduler claims). `WorkerStalled` and the two dashboard panels ("worker last activity") use it; `aslms_worker_last_pass_timestamp` stays.
- `aslms db-roles` sends a client-side SCRAM-SHA-256 verifier (`pgconn.encrypt_password(..., b"scram-sha-256")`, built by `role_password_statement`), still under `SET LOCAL log_statement = 'none'`; the plain text never leaves the process.
- Preflight finding `libpq_floor()`: libpq older than 17 is fatal (PgBouncer transaction pooling with protocol-level prepared statements); a unit test asserts the floor in the test environment.
- PgBouncer pinned to `pgbouncer=1.25.1-r0` with `postgresql16-client=16.15-r0`; the healthcheck `infra/pgbouncer/healthcheck.sh` logs in through the pool as `aslms_app` and runs `SELECT 1` (password only as `PGPASSWORD` from the container's environment), with `start_period: 10s`.
- The session-feature scan in `test_pgbouncer.py` reads SQL statements: every string constant except docstrings (f-strings joined with `{}`), split on `;`, comments and `(` stripped, flagged on a session `SET` (including `SET TIME ZONE` and indented `SET` in triple-quoted SQL), `RESET`, `DISCARD`, SQL `PREPARE` / `DEALLOCATE`, `LISTEN` / `UNLISTEN`; any case in a direct `text()` / `.execute()` / `.exec_driver_sql()` / `sql.SQL()` argument, upper case elsewhere. Advisory session locks, temporary tables, `set_config(..., false)` and `WITH HOLD` stay line-based. The package passes.

**Decisions and reasons**
- Refusing an unknown `APP_ENV` at load, not only in preflight: a process started by hand would otherwise read `production` as "not prod" and skip `refuse_superuser`.
- The idle timeout is lifted for the exporting transaction only (`SET LOCAL`), not by role or server setting, so the guard stays for the application, `init` and `migrate`.
- Liveness from the claim time that `queue.claim` already writes: no heartbeat column, no migration, no change to the worker.
- SCRAM computed by libpq (the reference implementation) with the algorithm named, so a server `password_encryption = md5` cannot weaken it.

**Deviations from the design note**: listed in its "Deviations". In short: `init` also gets `STORAGE_DIR: /data/store`; the unknown-`APP_ENV` line says `preflight fatal:` as in the Services section; store-check re-raises an `OSError` that is not a permission error; a comment in the generated `pgbouncer.ini` says 1.22+.

**Verified**: full suite `1509 passed, 2 skipped` (20 minutes); `promtool check rules` and `promtool test rules` pass; the dump test fails without the `SET LOCAL` (the server ends the idle session) and passes with it; `apk policy` on `alpine:3.23.3` lists `pgbouncer 1.25.1-r0` and `postgresql16-client 16.15-r0`.

**Left for later**: the integrator's Compose verification (image build with the pins, the healthy login healthcheck, store-check on the dev store, the SCRAM verifiers in `pg_authid`, the alive gauge during the load); the other items of rows 86 and 88; row 80 (migrations as `aslms_owner`); the owner-run checks (rows 85, 87, 89).

- 2026-10-20 — github-and-ci: approved by the owner with the defaults, and the repository always stays on the owner's personal account nayanlhuzuri (no transfer); private; GitHub Free to start; the integrator pushes main and the feature/*-done tags after each local merge (fast-forward only, never forced), replacing the 4 Oct "never push" rule; the owner signs in gh and makes the first push after two full-history scans (docs/design/github-and-ci.md).
- 2026-10-20 — document-ocr: owner chose option C, no OCR in Phase 1; build Part 0 only (plain-words text labels such as "Scanned, not read", the content-search note, the documents_text block on data-health) and pin PyMuPDF below 2 so that no onnxruntime models are loaded under the "no local model" rule. Option B (SourceTrace returns the text it holds) parked as a follow-up row until row 36 (docs/design/document-ocr.md).

## Document OCR, Part 0 only (2026-10-20)
Backlog row 23, design `docs/design/document-ocr.md` (approved by the owner 20 Oct 2026, option C: no OCR in Phase 1), branch `feature/document-ocr`. No migration, no schema change.

**Built**
- Plain-words text labels on the Documents tab (`textLabel` in `frontend/src/lib/documents.ts`, words in `T.case.textLabels`): `pending` "Being read", `extracted` "Searchable", `none` on a PDF or image "Scanned, not read", on an old Word file "Old Word format, not read", on anything else "No text in the file", `failed` "Text could not be read". The raw `text_status` is no longer shown; a value added later shows as sent until it has words.
- The content-search note under the box on the Search text tab: scanned documents, images and old Word files are not searched by their content.
- `documents_text` block on `GET /admin/data-health` (`data_health.documents_text`, schemas `DocumentsTextOut`, `DocumentsTextKindOut`, `DocumentsTextNoneOut`): one grouped count over kinds `order`, `upload`, `attachment` (never `causelist` or `admin`) by status, with `none` split into `scanned_pdf`, `image`, `doc`, `other`. Totals only. Shown as a "Document text" block on the data-health screen. `frontend/openapi.json` and `schema.d.ts` regenerated.
- PyMuPDF pinned `pymupdf>=1.24,<2` in `backend/pyproject.toml`, with `test_pymupdf_loads_no_neural_runtime` (importing it loads no onnxruntime) and `test_pyproject_pins_pymupdf_below_2`.

**Decisions and reasons**
- Option C, no OCR in Phase 1: the dev database holds only born-digital court orders (0 `none` among 60,612 order PDFs at design time), uploads are still unmeasured, and a local OCR engine would sit against "no local model". The pilot gives the real count of scanned filings, which the data-health block now shows.
- PyMuPDF below 2: version 2 pulls onnxruntime layout models, which the "all AI through SourceTrace, no local model" rule forbids. Measured on 200 stored order PDFs (803 pages): text from 1.28.2 and 2.0 identical in 200 of 200 files and 803 of 803 pages. Image 596 MB against 914 MB with 2.0.
- Say "scanned, not read" plainly rather than leave the reading column empty.

**Deviations from the design note**: a fourth `none` bucket `other`, because `text_extract` also gives `none` to an empty DOCX, which "Scanned, not read" would misdescribe (labelled "No text in the file"); the second dependency test; `textLabel` in `lib/documents.ts`; the image check on a separately tagged image so the shared images are left for the integrator. Listed in the note's "Deviations".

**Verified**: `import pymupdf` on the built image gives 1.28.2 with no onnxruntime loaded; `documents_text` on the dev database equals the SQL group count (order 59,542 extracted, 4,189 pending, 0 failed, 0 none; upload and attachment 0). Backend and frontend tests for the counts, labels, note and block were added.

**Left for later**: Part A (local OCR engine, migration 0021) and the OCR interface are not built; Part B (SourceTrace returns the text of court orders and filings it holds, never internal documents) is parked as row 96, waiting for row 36 and decided again after the pilot. The tester's step 3 (uploads through the portal) needs the rebuilt `api` and `web` images; the integrator rebuilds them.

## GitHub remote and CI (2026-10-20)
Backlog row 15, design `docs/design/github-and-ci.md` (approved by the owner 20 Oct 2026), branch `feature/github-and-ci`. No migration, no schema change; `docs/schema/schema.md` is unchanged.

**Built**
- `.github/workflows/ci.yml`: jobs `changes` (docs-only detection), `policy`, `backend` (Postgres 16.15 service, `ASLMS_TEST_REQUIRE_DB=1`, installs with `backend/constraints-ci.txt`), `frontend`, `compose` (bake with per-target tags, `web` smoke through `portal_smoke.py`, `promtool test rules`) and `ci-ok`. Read-only token, no secrets, `NAPIX_ENABLED=false` with empty credentials, actions pinned by commit SHA. `.github/workflows/secret-scan.yml` (weekly, whole history) and `.github/dependabot.yml` (github-actions, monthly).
- A test database per run (`backend/tests/db/conftest.py`, helpers in `backend/tests/db/rundb.py`): name `<base>_<UTC stamp>_<6 hex>`, stale run databases swept after 24 hours (never `FORCE`, exact-pattern names only), dropped at session end; test-only variables `ASLMS_TEST_DB_PER_RUN`, `ASLMS_TEST_KEEP_DB`, `ASLMS_TEST_REQUIRE_DB`. A cluster advisory lock on the `postgres` database serialises role creation, the `migrated` upgrade and every test marked `migration_cycle` (new marker; all `test_migration_*.py` modules and the cycling tests elsewhere are marked).
- `backend/tools/repo_policy.py` (`tree`, `range`, `history`; prints path, line and rule, never the value), `.gitleaks.toml` (default rules plus NAPIX credential, Mailtrap token and private-key rules, commented allowlist), `.gitignore` additions, an optional `.githooks/pre-push` (owner enables with `git config core.hooksPath .githooks`).
- `.claude/hooks/guard.py`: refuses forced, mirrored, all-branch, pruning and deleting pushes, a push with no remote or a remote other than `origin`, `git remote` changes, and `gh secret` / `gh repo` / `gh api` forms; it reads every line of a multi-line command.
- Team definitions: the integrator checks CI on `main` before merging and pushes `main` and the `feature/<slug>-done` tag (fast-forward only) when a remote exists; `team-cycle` returns `pushed` and `ciRun`; `team-status` shows `origin/main` and the last CI runs; definition of done, team README, `README.md` and `docs/operations.md` (sections 16 and 19) follow.
- Tests: `test_ci_workflow`, `test_db_test_isolation`, `test_run_database`, `test_repo_policy`, `test_guard_push`.

**Decisions and reasons**
- Private repository on the owner's personal account `nayanlhuzuri`, always (no transfer): the repo holds court-record personal data (samples, fixtures) and specification PDFs of unknown redistribution licence.
- This replaces the 4 Oct "never push" rule: the integrator pushes `main` and the tag after each local merge, fast-forward only, never forced; a refused push is `merged: yes, pushed: no`. A red CI run on `main` stops the next merge; without `gh` the report says "CI status unknown".
- CI holds no secrets and starts only `web` in the `compose` job, so nothing can reach NAPIX.
- A per-run database fixes the audit finding that two runs wiped each other's data; the cluster lock covers roles, which are shared by every database (0020 grants and revokes `pg_monitor`).
- gitleaks CLI by image digest, not `gitleaks-action` (licence key). A true finding is never fixed by an agent; history rewriting and key rotation are the owner's.

**Deviations from the design note** (listed in its "Deviations", 1 to 14): `.claude/settings.json` left unchanged for the owner to apply; images built with `docker/bake-action` and tagged per target (unproven until the first GitHub run; fallback is a plain `docker compose build`); the history holds three old development defaults, not one (`POSTGRES_PASSWORD=aslms`, `ASLMS_APP_PASSWORD=aslms_app`, `ASLMS_READONLY_PASSWORD=aslms_readonly`), kept in a commented `HISTORY_ALLOWLIST` used only by `range` and `history`; extra guard and policy rules; `backend/constraints-ci.txt` added because an unconstrained install resolved newer FastAPI, Starlette and ruff and would have made CI red; two tests made independent of the CI environment; the OpenAPI export keeps RFC 9110 phrases on Python 3.12 and 3.13; the guard multi-line fix from review.

**Verified**: full-history gitleaks 8.30.1 scan clean (275 commits, per the design note); the backend job reproduced in Linux containers; the guard, policy, workflow and isolation tests added. Two discovery-runner tests failed once in the first Linux run and passed on rerun (row 100).

**Left for later**: nothing is pushed yet. Row 97 (owner: first push, first green run, repository settings, `settings.json` entries), row 98 (dependency locks), row 99 (optional test Postgres service), row 100 (possible flaky tests).

- 2026-10-20 — portal-ui-redesign: approved by the owner after four interactive mockups (v4 kept as docs/design/ui/aslms-ui-direction-v4.html): modern clean theme with smooth animations, one design system and the alignment rule, Government of Assam branding with the official emblem to be supplied, responsive on every device, English with seams for later translation (Bhashini/Sarvam would need an owner exception to the SourceTrace-only AI rule), Case inbox (own work, with Department cases and full filters for admins) and Case claim (suggestions with a full-details modal and inline orders with print and download), My calendar, simpler dashboard and case page; five build rounds; open questions as recommended, including the sight-only transfer_in basis for the receiving department while a transfer is requested (docs/design/portal-ui-redesign.md).
- 2026-10-20 — api-health-checker: approved by the owner with the defaults (System health at /system, function admin.service_health granted by the super admin, 17 NAPIX API cards with a live Test now from held data only, ten ASLMS service checks, one test per API per 60 s and 30 per person per hour, no typed input, no migration). Owner also chose sign-in template A (split panel) for round 5 (docs/design/api-health-checker.md).
- 2026-10-21 — api-health-checker-followups: approved by the owner with the recommendations: decision 7 kept (the connectivity check shares the Connection test's lock); decision 11 added, so `POST /cases/search-court`, `/cases/{ref}/fetch-court`, `/admin/data-load/fetch` and `/fetch-details` also commit their call rows apart (the "every call is logged, never lost" rule everywhere); the team-approve step reworded to replace the `approved_by:` line (docs/design/api-health-checker-followups.md).
- 2026-10-21 — portal-ui-polish: approved by the owner with the defaults (uicheck run whenever frontend/src changes; not in CI yet) (docs/design/portal-ui-polish.md).
- 2026-10-21 — ownership-refinements: approved by the owner with the architect's recommended answers (a)-(h); migration number by build order (0021) (docs/design/ownership-refinements.md).
- 2026-10-21 — alerts-visibility-roles: approved by the owner with the recommended answers: private documents follow the notes rule; listed-for-tomorrow critical with an immediate e-mail; the listing pass in the hourly sweep from 19:10; migration number by build order (0022) (docs/design/alerts-visibility-roles.md).
- 2026-10-21 — court-data-freshness: approved by the owner with the recommended answers: (a) the morning recheck of today's lists is ON (CAUSELIST_RECHECK_MORNING defaults to true); (b) no orphaned responses purged; (c) a file-only change is not a new version; (d) 1,000 disposed refreshes a night; migration number by build order (0023) (docs/design/court-data-freshness.md).
- 2026-10-23 — assistant: approved by the owner with the recommended defaults and the owner's rules on court-public and internal material (docs/design/assistant.md).
- 2026-10-23 — case-workspace-admin: approved by the owner with the final template (case page template A with the remarks history, the Cases list, Administration template A, the Assistant screens) and the recommended answers to its five open questions; building held until the owner resumes (docs/design/case-workspace-admin.md).
- 2026-10-24 — followups-oct: approved by the owner with the six recommended answers (NAPIX call slots with a 20 s wait then napix_busy, not counted; NAPIX copy kept for a double listing; refuse to start if an AI runtime appears; migrate refuses on any code difference; renewals counted as calls, never as failures; one sentence added to DB_STANDARD.md on reference-data migrations) (docs/design/followups-oct.md).
- 2026-10-25 — case-inbox-merge: approved by the owner (one Case inbox with Working on, Sent by me, Claimed by me, Disposed, Department cases and Pending action; the Cases menu removed with redirects; decisions 3, 4, 8 and 14 as written) (docs/design/case-inbox-merge.md).
- 2026-10-25 — portal-ui-polish-2: approved by the owner on 2026-10-25, with the recommended answers to open questions 1-7 (View Cause List modal as designed; Department Mapping a page under Administration; reference values not Title Cased here; overrides shown on Scoring; no Sign Out Everywhere; plan wording for descriptions; three rounds) (docs/design/portal-ui-polish-2.md).
- 2026-10-25 — partial-code-match: approved by the owner on 2026-10-25, with the recommended answers a-e (respondent markers removed for partial matching; exact wins; other-form matches possible only; weight inside the possible band; the stop-list as listed including AG) (docs/design/partial-code-match.md).
- 2026-10-25 — case-ref-court-prefix: approved by the owner (case numbers carry the court code, GHC for the Gauhati High Court and SCI for the Supreme Court later; the 54,667 existing cases renumbered once, keeping year and number, as a recorded exception to DB_STANDARD §3; old GOA numbers keep resolving) (docs/design/case-ref-court-prefix.md).
- 2026-10-25 — storage-tidy-up: approved by the owner with the recommended answers, except no compression change at all (napix_responses the single verbatim home with the coverage addendum amended; verified copies emptied, columns kept; order events by order date; causelist_entries.raw slimmed for new rows; no fetch_queue purge now; one VACUUM FULL window after --apply) (docs/design/storage-tidy-up.md).
- 2026-10-26 — session-timeout: approved by the owner as designed (sign-out after 30 minutes without user activity with a 2-minute "Are You Still There?" warning, a 12-hour limit from the code sign-in, both enforced on the server through `user_sessions`; the 14-day sliding refresh retired; reading inside the PDF viewer does not count as activity and unsaved text is not kept, both accepted) (docs/design/session-timeout.md).
- 2026-10-26 — data-collection-redesign: approved by the owner as designed, in three rounds (rows 172, 173, 174), built right after row 157 and ahead of rows 156 and 169: every Data Collection tab rebuilt with an Overview first, honest per-column counts across every lane, live figures by visible-tab polling, progress bars and motion; upper case removed portal-wide and DataTable captions hidden by default; bulk fetches under `admin.data_load`, the day fetch skipping cases refreshed in the last 6 hours and capped at 2,000 (docs/design/data-collection-redesign.md).
- 2026-10-26 — data-collection-redesign: reopened by the owner the same day after a discussion of options, for a four-tab structure (Overview, Collect Now, Automatic Collection, Problems and Fixes; Health and Queue and Calls removed, their pieces placed in Overview, Problems and Fixes and a new System Health Court Calls section); manual requests carried out at once by the worker at two new "now" priorities outside the reserve bands, a single case collected with every order PDF before showing, bulk requests that may use the whole hourly allowance with Stop; and a fourth round: Update From the Court and Fetch Order on the case page and claim screens behind a new function `cases.update_from_court`, held by default only by the Super Administrator. Rows 172-174 back to awaiting-approval; the revised note awaits re-approval (docs/design/data-collection-redesign.md).
- 2026-10-26 — data-collection-redesign (four-tab revision): approved by the owner as designed, in four rounds (rows 172, 173, 174 and 177): Overview, Collect Now, Automatic Collection, Problems and Fixes; Health and Queue and Calls retired (raw call log and mail outbox to System Health); manual requests on the worker at priorities 3 and 5 outside the reserve bands, one bulk at a time, Stop returns the rest to the normal turn; Update From the Court behind `cases.update_from_court`, Super Administrator only by default, stored PDFs never fetched again (docs/design/data-collection-redesign.md).
- 2026-10-26 — list-search: approved by the owner as designed, Search and Sort in four rounds (rows 175, 179, 180, 181; round 1 after row 172), with decision 41 added at approval: recommendations start when a mapping is saved, one rescore at a time with a follow-up run (docs/design/list-search.md).
- 2026-10-26 — office-head-picker: approved by the owner ("if there is a department, there will be a head so its always best to create the user first"): the head is picked from existing logins and stays required; the Super Administrator may create a login with no office yet, which sees nothing until it has an office; `users.office_id` and `users.role` become nullable together (docs/design/office-head-picker.md).
- 2026-10-26 — claim-assign-wording: approved by the owner: "Assign" replaces "allot" in every text users read (Responsible Unit, Dealing Officer, Assign Now), codes and rules unchanged, a reference-data migration for the stored labels (docs/design/claim-assign-wording.md).
- 2026-10-26 — build order after row 157 (owner, "approve all" on the coordinator's suggestion): rows 176 and 178, then 172, 175, 173, 174, 177, 179, 180, 181, then 156 and 169.
- 2026-10-27 — office-head-picker-followups: approved by the owner: screen fixes only (the New Office draft restored only on return from New User and never over `?parent=`, Cancel on New User, the State-wide user rule matching the server, picker error states, the reactivate address gated like the server); row 185 built right after row 178 at the owner's word (docs/design/office-head-picker-followups.md).
- 2026-10-27 — assistant-ollama (rows 188 and 189): approved by the owner: the Case Assistant answered by a local Ollama model (`qwen3.5:4b` by default), allowed in production as a recorded variation from the plan; court information by default in every scope, a case's internal records only after the explicit "Include This Case's Internal Records" switch on that case's tab and only for that case, never drafts, under the case page's visibility; My Work questions on the sidebar from the existing list services; SourceTrace keeps the plan's court-only rule; round 1 built right after row 172, round 2 after it (docs/design/assistant-ollama.md).
- 2026-10-27 — next-hearing-highlight (row 190): approved by the owner: one `HearingDate` badge for the next hearing on the case page, the case details modal, the case lists and the dashboard, banded by how soon in IST days (Today and Tomorrow strong, 2 to 7 days soft, later plain, Date Passed, No Date Yet, Disposed, a suggested date outlined); frontend only; no dark theme yet, the header and the other screens unchanged (docs/design/next-hearing-highlight.md).

## Portal UI redesign, round 1: design system and shell (2026-10-20)
Backlog row 101 `portal-ui-foundation`, branch `feature/portal-ui-foundation`; design `docs/design/portal-ui-redesign.md` (approved by the owner; visual reference `docs/design/ui/aslms-ui-direction-v4.html`). Frontend only: no migration, no API change, `docs/schema/schema.md` unchanged.

**Built**
- Design tokens and the split UI kit in `frontend/src/components/ui/` (`controls`, `data`, `feedback`, `layout`, `overlays`, each with its own CSS module; `index.tsx` now re-exports; the old `ui.module.css` is gone): Card, PageHeader, Kpi, Chip, Skeleton, Collapsible, Menu, SidePanel, Modal, Stepper, DataTable (cards on phones), Lead and DateChip alignment columns. `motion.ts` holds the motion hooks, which honour `prefers-reduced-motion`.
- Shell: `PortalShell.tsx`, `Brand.tsx`, `icons.tsx`, header with the Government of Assam emblem slot (placeholder; `src/lib/brand.ts` is where the official emblem goes), grouped sidebar, phone drawer and bottom bar, breadcrumbs inside each page's `PageHeader`. Navigation declared in `src/lib/routes.ts`.
- i18n seams: `lang` attribute, locale-aware formatting in `format.ts`, labels moved into `src/lib/messages.ts`, `i18n.ts`.
- Tests: `tokens.test.ts` (contrast of every token pair), `motion.test.tsx`, `ui.test.tsx`, `i18n.test.ts` (JSX literal check), extended `shell.test.tsx`, `routes.test.ts`.

**Decisions and reasons** (full list in the design note's "Deviations", round 1, items 1 to 10)
- Red text uses `--red-text #B42318`, because `--red #D92D20` is 4.45:1 and 4.49:1, under the 4.5:1 the design requires; `--red` stays for fills.
- Only the Alerts entry has a count pill in round 1; Case inbox and Files counts wait for `/inbox/mine/counts` (round 2). Case claim and My calendar are declared with `built: false` until rounds 2 and 3.
- `Dialog` keeps its 760 px width until round 3 moves workflow dialogs to the Action dialog template.
- Where `matchMedia` is unavailable the motion hooks act as under reduced motion.
- Case numbers carry the global `cno` class; bare `ref_no` stays monospace.
- No separate design note for the row; round 1 was built from the redesign note.

**Left for later**: rounds 2 to 5 (rows 102 to 105: inbox and claim, case page and calendar, dashboard and work lists, oversight and settings, sign-in pages, removal of deprecated token aliases, the responsive sweep). The official emblem is still to be supplied by the owner.

## Portal UI redesign, round 2: Case inbox, Case claim and the case details modal (2026-10-20)
Backlog row 102 `portal-ui-inbox-claim`, branch `feature/portal-ui-inbox-claim`; design `docs/design/portal-ui-redesign.md` (approved; no separate note for the row). No migration; `docs/schema/schema.md` gets one as-built note (no table or column change).

**Built**
- Backend, read-only: `services/my_cases.py` (new) behind `GET /inbox/mine` and `GET /inbox/mine/counts` (Working on, Files with me, Claimed by me, Disposed); `GET /inbox/claimed` gained the filters unallotted, stage, holder and action, with stage and custody on its items; `whole_department` on `/inbox/counts`; `services/inbox.py`, `ownership.py` and `api/schemas.py` adjusted to match.
- Sight basis `transfer_in` in `services/visibility.py` (`member_bases`): while a transfer to a department is `requested`, the receiving department's admin, and an officer holding claim or allot, can read the case. Sight only, never a write (owner approved question 1 of the design).
- Portal: Case inbox (`MyCases`, `DepartmentCases` with the full filter bar, More filters and removable chips) and Case claim (Recommended, Unclaimed pool, Transfers to us) with the large case details modal (tabs, "Why this is suggested", ownership actions in the fixed footer, collapsible orders with the PDF inline, Print, Download). Old inbox URLs redirect (`Redirects.tsx`). Navigation counts come from `/inbox/mine/counts`, re-read every two minutes and on window focus. The old `Claimed`, `Pool`, `Recommended` and `Transfers` tab components are replaced.
- From the round-1 review: a closing Dialog, Modal or SidePanel is inert (`inert`, pointer-events none) and ignores clicks, `ConfirmDialog` drops a submit while closed or busy, so an append-only write such as a note cannot be sent twice; the drawer closes when the viewport grows past 820 px.
- Tests: `test_my_cases.py`, `test_visibility_transfer_in.py` (receiving admin reads while requested; an officer without claim or allot does not; sight lost on decline or withdraw; no write through the basis), additions to `test_api_inbox.py`; frontend `inbox.test.tsx` rewritten, `shell.test.tsx`, `motion.test.tsx`, `claimFixtures.ts`.

**Decisions and reasons** (full list in the design note's "Deviations", round 2, items 1 to 16)
- Claimed by me also counts a transfer the person accepted when a watcher row was promoted to primary, so accepted transfers are not lost from the person's list.
- `overdue` and `due_week` match only a custody row with a due date and a pending action other than none, so a file on an ownership leg with no action is never shown as overdue.
- Department cases opens on the caller's first whole-read department; a State-wide reader without one chooses first.
- Transfers to us defaults to status `requested`; From us shows any status.
- The transfer modal shows "Why this is suggested" only if the receiving department also holds a recommendation (a transfer is not a suggestion).
- Department cases rows carry no Allot button; Allot stays on the case page (round 3 moves it to "More actions").
- The success notice stays on Case claim, with "Open case page".

**Left for later**: rounds 3 to 5 (rows 103 to 105: case page and calendar, dashboard and work lists, oversight and settings, responsive sweep); round-1 and round-2 review advisories in row 106 and the rows beyond it.

## 2026-10-20 — Government of Assam emblem installed; push permissions applied (on `main`, outside a cycle)

**What changed**
- The owner supplied the official Government of Assam emblem (350 × 365 PNG, 20 Oct 2026). It is kept unaltered as `frontend/public/brand/assam-emblem-lockup.png`. The lion capital is cut from the same file with no other change, as `assam-emblem-mark.png`, for the 40 px header slot. `frontend/src/lib/brand.ts` names both. The header and drawer show the mark. The sign-in and first-sign-in pages show the full emblem above the portal name (`BrandLockup`), ahead of their round-5 redesign. Nothing is drawn or traced (design portal-ui-redesign, decision 21).
- Two fixes were needed for the files to be served at all: the page gate in `frontend/src/proxy.ts` leaves `/brand/` out of the matcher, because the sign-in page must show the emblem before anyone signs in, and the `web` image now copies `public/` (`frontend/Dockerfile`). Until now the image had no `public/` folder, because nothing was in it.
- `.claude/settings.json` gets the entries of design github-and-ci, decision 10 (deviation 1), which the owner approved on 20 Oct 2026:
  - `allow`: `git push origin main`, `git push origin refs/tags/feature/*`, `gh run list*`, `gh run view*`;
  - `deny`: `--force`, `-f`, `--force-with-lease` and `--mirror` pushes.
- **Deviation:** Claude Code checks `ask` before `allow`, so the broad `ask` entry `git push*` would have overridden the two push allows. It is replaced by narrower `ask` entries: `--delete`, `--all`, `--tags`, `origin :…`, `origin +…` and `origin feature/*`. Any other push is unlisted and is still prompted in the default permission mode. The guard hook still refuses the force forms.
- Tests: `shell.test.tsx`: the header shows the official mark by default, both files are present under `public/brand/`, and the placeholder is still shown when no emblem is set. `proxy.test.ts`: `/brand/` files are outside the gate. Vitest has 710 tests, lint and typecheck are clean, and portal_smoke passed against the rebuilt `web`.

**Left for later**: an SVG or a larger PNG (at least 800 px high) would sharpen the header mark on high-density screens; the owner may supply one, and only the files and the sizes in `brand.ts` change.

## 2026-10-20 — The application's name; show-password button (on `main`, outside a cycle)

**Owner decision (20 Oct 2026).** The application is the **Assam State Litigation Management System**, abbreviated ASLMS. "Legal Case Monitoring Portal" was a working title and is no longer used. The sign-in pages no longer name the Gauhati High Court.

**What changed**
- The portal uses the new name (`T.portalLong`) in the header, the page title and the sign-in and first-sign-in pages. On phones the header shows "ASLMS", and the full name stays available to screen readers.
- The e-mail footers in `services/alert_rules.py`, the test e-mail in `cli/alerts.py`, the API title (`api/main.py`, `frontend/openapi.json`), `pyproject.toml`, `README.md`, the `CLAUDE.md` heading and the architect's definition all use the new name.
- Existing file names, such as `Legal_Case_Monitoring_Portal_Plan.docx`, and earlier entries of this log are not changed.
- Every password field now has a show / hide button. `TextField` with `type="password"` adds an eye button that toggles, with `aria-pressed` and the label "Show password" / "Hide password". This covers the sign-in, reset, first-sign-in and administrator forms. Tests are in `ui.test.tsx`.
- A new sign-in page template is being chosen with the owner from mockups. It will be built separately.

## Portal UI redesign, round 3: the case page, action dialogs and My calendar (2026-10-20)
Backlog row 103 `portal-ui-case-calendar`, branch `feature/portal-ui-case-calendar`; design `docs/design/portal-ui-redesign.md` (approved; no separate note for the row, the developer's choices are in its "Round 3, row 103" section). No migration; `docs/schema/schema.md` gets one as-built note (no table or column change).

**Built**
- Backend, read-only: `GET /me/calendar` (`services/calendar.py` `my_calendar`, route in `api/routers/alerts.py`, `MyCalendarOut` in `api/schemas.py`): hearings of my cases, my action due dates and next dates to confirm, each with a `critical` flag, in date, kind, case order. `frontend/openapi.json` regenerated.
- Portal case page: summary header (next hearing, file holder, stage, owner, one primary action), tabs Overview, Hearings, Orders, Documents, Notes, Timeline, More; Overview with latest order and recent activity, secondary facts folded; Orders rows show the judge and "Next date read"; Timeline rows lead with the date chip.
- Workflow dialogs on the Action dialog template (the kit's `Dialog`, 560 px or 720 px `wide`, Cancel or Back left and one primary right in a fixed footer, case number as subtitle); Send file as a 3-step dialog with people as radio cards; Add note in a 720 px dialog.
- My calendar (month grid, legend filter, day agenda, dots on phones) and Alerts as its own menu entry; the old hearings calendar kept as the Department hearings view; `/alerts/calendar` redirects keeping its query string.
- Tests: `backend/tests/db/test_my_calendar.py` (three kinds for an officer, colleague's and unseen cases absent, overdue or near-due is critical, no confirm items without next-dates review, range limits, default range covers the month grid, ordering, reading writes nothing, 403 without a view function, merged-away case not listed); frontend `calendar.test.tsx`, `departmentHearings.test.tsx`, and updates to `case.test.tsx`, `workflow.test.tsx`, `alerts.test.tsx`, `shell.test.tsx`, `routes.test.ts`, `tokens.test.ts`.

**Decisions and reasons** (full list in the design note, "Round 3, row 103", items 1 to 15)
- With only one of `from` / `to` given, the other is the grid edge of that month; more than 62 days or `to` before `from` answers 422 `bad_range`.
- Action due dates are limited to custody rows the caller holds and the visibility rule; confirm items are the review queue's, so they need an active primary owner and a proposed date from today on.
- The header names the court and item of the next hearing only when the latest listing is on the next hearing day, so it never shows an earlier day as the next one.
- Claim and Accept transfer move to More actions when another action is primary; Decline and Withdraw stay on the Ownership card, so the page keeps one primary action.
- Every `Dialog` is now 560 px, administration dialogs included until round 5 restyles them.
- The calendar's legend is screen state, not in the URL; switching views drops `month`, `day` and `department`.

**Left for later**: rounds 4 and 5 (rows 104 and 105: dashboard and work lists, oversight and settings, sign-in pages, removal of deprecated token aliases, responsive sweep).


## System health: court API and ASLMS service checker (2026-10-21)
Backlog row 109 `api-health-checker`, branch `feature/api-health-checker`; design `docs/design/api-health-checker.md` (approved by the owner on 20 Oct 2026, 19 numbered decisions). No migration; `docs/schema/schema.md` has an as-built note (no table or column change). This screen is an addition the owner asked for, not in the plan; it complements Prometheus and Grafana (row 77) and the data-health screen, and replaces neither.

**Built**
- Function `admin.service_health` ("System health"), seeded by `aslms seed` (`access_seed.py`, `domain/reference.py`), given to no user type by default; the super admin holds it. Every endpoint needs it, reading included.
- API (`api/routers/system_health.py`, schemas in `api/schemas.py`): `GET /system-health` (cards and overall line), `GET /system-health/napix/{api}` (card detail), `POST /system-health/napix/{api}/test` ("Test now"), `GET /system-health/services` (the ten ASLMS checks). `frontend/openapi.json` and `schema.d.ts` regenerated.
- Services: `services/system_health.py` (the 17 court cards from `napix_call_log` over 7 days with no call made, `card_status`, the overall line), `services/napix_samples.py` (one held-data input chooser per card), `services/napix_api_check.py` (guard, one live call through the integration layer, whitelisted summary, audit row), `services/service_checks.py` (API, database through the pool and direct, Redis, queue worker, scheduler, ClamAV, backups, document store, web portal).
- `NapixHighCourt.case_by_cnr(cnr, *, fallback=True)`: the test passes `fallback=False` so a gateway 404 on `/CNR` is reported as it is and the alternate path is never tried.
- `ops_metrics.worker_alive_at(session)`: the worker liveness rule is now one function shared by the exporter and this screen.
- Settings (also in `.env.example`): `HEALTH_TEST_API_MIN_SECONDS` (60), `HEALTH_TEST_PER_USER_HOUR` (30), `HEALTH_TEST_TIMEOUT_SECONDS` (30), `HEALTH_POOL_ADDRESS`, `HEALTH_POSTGRES_DIRECT_HOST`, `HEALTH_POSTGRES_DIRECT_PORT`.
- CLI: `aslms system-health [--json]`, read-only.
- Portal: `/system` ("System health" in the Settings group): status ring, 17 court cards in four groups with 24 hourly bars and answered rates, a detail and test panel, the ten service checks; new inline SVG chart components in `components/ui/charts.tsx` with a reduced-motion fallback.
- Tests: `tests/db/test_api_system_health.py` (every endpoint needs the function, reading never calls the gateway, one call per API from held inputs, no held data means no call, names never leave the server, a test writes no case data, a gateway 500 is one attempt, empty 200 reported as the known fault, 628 reads answered, the CNR 404 never tries the alternate path, per-API interval, per-user hourly cap, quota floor, unknown window allows a test, concurrent test refused), `test_service_checks.py`, `test_system_health_seed_cli.py`, unit tests `test_system_health.py` and `test_service_checks.py`, frontend `system.test.tsx`, `charts.test.tsx`, `systemHealth.test.ts`, `routes.test.ts`.

**Decisions and reasons** (full list in the design note)
- A grantable function rather than super-admin-only or reusing `admin.napix_refetch`, so live court tests do not reach every Central operator.
- A card's "answered" counts a valid not-found or input refusal as up; only transport, gateway, auth and empty-answer failures count as failed. Status (Working, Unsteady, Failing, No recent calls) comes from one pure function.
- "Test now" makes exactly one call, with no retry or batch, using an input only from data already held; no typed input in this item (the owner may reopen). The answer is summarised from a whitelist and never shown verbatim; party and advocate names never leave the server.
- Refusals before any call and writing nothing, in order: unknown API, switch off, no held sample, one test per API per interval, per-person hourly cap, quota floor, one at a time (a transaction-scoped advisory lock, safe under PgBouncer transaction mode). Every test that made a call writes one `napix.api_tested` audit row; the interval and cap count those rows.
- The test runs synchronously in the API request, not through the `request` lane. `NAPIX_ENABLED` is never set in code or tests; tests patch `Settings.napix_configured`.
- The screen alerts nobody and keeps no history of its own; alerting stays in Prometheus and Alertmanager. Mail and SourceTrace are out of scope.

**Deviations**: none from the plan or the approved note. The note's header carries a stray second `approved_by: (pending)` line; the owner's approval is recorded in the first.

**Left for later**: typed test inputs, a "test all court APIs" button (rejected for now by decisions 6 and 7), and service cards for mail and SourceTrace once the real connector exists. The owner's browser check with `NAPIX_ENABLED` on for one run is not done by the team.

## 2026-10-21 — System health: the pool card as the app role (on `main`, outside a cycle)

- After api-health-checker merged, `aslms system-health` in the running stack showed "Database through the pool — Unsteady, its details could not be read". The services connect as `aslms_app`, and migration 0001 revokes every right on `alembic_version` from that role, so the card's revision query was refused. The tests had run as the owner role and never saw it.
- The card now reads the revision in its own savepoint. When the revision is refused, the fact reads "checked when the services start" (`init`'s db-guard already refuses to start the services on a database behind the code), and the card stays ok. The grant is not widened. Test: `test_pool_card_as_the_app_role_without_the_revision_table` (`SET LOCAL ROLE aslms_app`).
- The first restore check of the backups was run by hand (`docker compose exec backup aslms ops restore-check`). The Backups card had read "no restore check in the last 8 days", because the weekly Sunday run had not yet come round since the backup service started.


## Portal UI redesign, round 4: the dashboard and work screens (2026-10-21)
Backlog row 104 `portal-ui-dashboard-work`, branch `feature/portal-ui-dashboard-work`; design `docs/design/portal-ui-redesign.md` (approved; no separate note for the row, the developer's choices are in its "Round 4, row 104" section, items 1 to 14). No migration; `docs/schema/schema.md` has an as-built note (no table or column change).

**Built**
- Backend, read-only: `GET /dashboard/me` gains `headline`, `upcoming` and `attention` (A7) in `services/dashboard.py`, with schemas `DashboardHeadlineOut`, `DashboardClaimCountsOut`, `DashboardWeekHearingsOut`, `DashboardFilesWithMeOut`, `DashboardOverdueOut`, `DashboardUpcomingOut` and `DashboardMeAttentionOut` in `api/schemas.py`. `frontend/openapi.json` and `schema.d.ts` regenerated. Existing personal fields are unchanged.
- Portal dashboard: greeting, five headline numbers, Upcoming hearings, Needs your attention; the views My work, Department and State in the query string (`/?view=`), the rest of the old personal block folded under "More about my work" (`components/dashboard/Headline.tsx`, `Blocks.tsx`).
- Files, Search, Cause list and My profile moved to the Work list and Settings templates: cards on phones, details in a side panel, the due date leading each Files row in a `DateChip`, Cause list entries with `Lead` and show-only `Chip`s, and the new kit component `SettingsLayout` (Details, Notifications, Change password, Devices; `?group=`).
- Kit: `DataTable` ignores a row click that lands on a link or control inside the row; `format.ts` and `messages.ts` additions.
- Tests: `backend/tests/db/test_dashboard_headline.py` (headline figures, upcoming hearings of the week in order, attention order and limits, merged and unseen cases hidden, existing personal fields unchanged, the headline writes nothing, the API answers the headline); frontend tests in `dashboard.test.tsx`, `files.test.tsx`, `search.test.tsx`, `causelist.test.tsx`, `profile.test.tsx`; the spacing check in `tokens.test.ts` now covers `dashboard`, `files` and `causelist`.

**Decisions and reasons** (full list in the design note)
- `headline.next_dates_to_confirm` is the next-date queue count for the caller, so the number equals the total of the review list it opens; `files_with_me` equals `/inbox/mine/counts.files`.
- `file_received` items are files with me from the last 7 days, excluding legs the caller wrote themselves and files already listed as overdue or due soon.
- Upcoming is My calendar's hearings from today to today + 7 in date order, showing "Court n . item m" because the alert item carries no parties.
- A login with State and personal work opens on My work; without personal work it opens on State. The ticket panel heads the last view the login has.
- `DashboardMeAttentionOut` is named so because `DashboardAttentionOut` already names the department block's section.
- Search keeps one primary button on the page (the filter bar's Apply); "Search the court", Claim and Open case page are secondary.

**Deviations**: none from the plan or the approved note; the choices where the note was silent are in its "Round 4" section.

**Left for later**: round 5 (row 105: Reports, Audit log, Data collection and Administration on the Report, Work list, Dashboard and Settings templates; sign-in pages with the brand; removal of deprecated token aliases; responsive sweep). `SettingsLayout` is reused there for Administration.


## Portal UI redesign, round 5: oversight, settings and the final sweep (2026-10-21)
Backlog row 105 `portal-ui-oversight-settings`, branch `feature/portal-ui-oversight-settings`; design
`docs/design/portal-ui-redesign.md` (approved; no separate note for the row, the developer's choices are in its "Round 5,
row 105" section, items 1 to 10). Frontend only: no API change, no migration, `docs/schema/schema.md` unchanged.

**Built**
- Reports on the Report template: the choices in a card on top, the results below, Download Excel and Download PDF always
  in the page header's secondary actions (disabled until the report on screen has loaded, then carrying exactly its
  parameters).
- Audit log on the Work list template: filters in a card, rows as a `DataTable` (cards on phones), a row opening its entry
  page, a count of the entries shown.
- Data collection on the Dashboard template: panels on a two-column board, the lanes, call counts and discovery figures as
  headline numbers, the duplicate kinds as chips.
- Administration on the Settings template: the groups (users, user types, offices, designations, Department mapping,
  tickets) as a sub-menu on laptops and a select on phones; Users and Tickets lists as `DataTable`s.
- The sign-in, code, reset and first-sign-in pages on `AuthFrame`, the owner's template A (split panel with the full name,
  three benefit tiles and the official emblem lockup; the two-step indicator on sign-in and code); the error and not-found
  pages with the brand over the empty-state pattern.
- The deprecated token aliases removed; new `--panel-*` tokens for the sign-in panel, contrast-tested.
- Tests: `components/auth/frame.test.tsx` (the brand and panel on every public page, steps, show password, error pages);
  Report, Work list, Dashboard and Settings template tests in `reports.test.tsx`, `audit.test.tsx`, `data.test.tsx` and
  `admin.test.tsx`; `tokens.test.ts` fails on any alias left and checks spacing in every CSS module;
  `src/app/pages.test.tsx` renders every page and allows at most one primary action, and refuses a server file calling a
  function of the client UI kit.

**Decisions and reasons** (full list in the design note)
- One primary per page is now checked across the portal; where a page had two, the secondary one became secondary (the
  users filter's Search, Enable login, Reactivate, Add admin, New office under an office, a ticket's Archive and Attach,
  Add pattern, the discovery tab's Claim, the load console's Resume, Save and Fetch now).
- Audit rows open the entry page, not a side panel, because the before / after values, IP address and browser stay on the
  entry page only (portal-audit-health decision 5).
- Administration keeps its group routes, so no address changes.
- `not-found.tsx` became a client component after the Compose portal smoke showed every page logging a server call to
  `buttonClass()`; the new check in `pages.test.tsx` keeps that from returning.

**Deviations**: none from the plan or the approved note; the choices where the note was silent are in its "Round 5"
section.

**Left for later**: the owner's browser check of round 5 (Verification, "After round 5": the same layout on Reports,
Audit log, Data collection and Administration; the sign-in page with the emblem; 375, 768 and 1280 px without sideways
scrolling except wide report tables). Administration tables other than Users and Tickets still scroll sideways inside
their card on phones.


## System health follow-ups: call records that survive a failed request (2026-10-21)
Backlog row 110 `api-health-checker-followups`, branch `feature/api-health-checker-followups`; design `docs/design/api-health-checker-followups.md` (approved by the owner on 21 Oct 2026 with the recommendations, 11 decisions). No migration (head stays 0020); `docs/schema/schema.md` has as-built notes (no table or column change) and the `ref_permission` count corrected to 52 rows, 50 active. Closes the six advisory findings of row 109 and two defects of the same kind found while designing.

**Built**
- `NapixRecorder.flush_apart(session_factory)` commits the `napix_call_log` and `napix_responses` rows in a session of their own, opens no session when nothing is pending, and clears the pending attempts only after the commit. `audit.write_audit_apart(...)` does the same for an audit row.
- System health Test now (`services/napix_api_check.run`): call rows committed apart in a `finally`, then the summary, then `napix.api_tested` written apart; an unexpected error in the summary still writes the audit row with `summary: null` and `summary_error` (the exception class name) and the request answers 500. The request transaction itself writes nothing.
- The data-health connectivity check (`napix_admin.health_check`) gets a `try/finally`, the same separate commits, and takes the lock `napix-api-test:overview` shared with the Connection test (409 `check_running`).
- Per-person lock `napix-api-test-user:<user>` taken before the per-API lock (409 `user_test_running`); the per-API interval and the hourly cap are checked again once both locks are held.
- Client (`NapixClient._attempt`): a token renewal is logged in the order it happened, as the HTTP 401 step (`ok` false, `error_family` NULL) and then the repeated attempt as its own row; a failed repeat is no longer copied onto the 401 row; durations no longer nest. `napix_api_check.final_attempt` removed.
- `services/system_health.py`: the answered rates, bars, median and p95, last-result rule and last 10 calls leave out the renewal step (`http_status = 401 AND error_family IS NULL`). The quota window and calls-by-person still count it.
- Summary dates read with `napix_values.as_date` (the sentinels `5000-01-01`, `1900-01-01`, `0000-00-00`, a blank and "Next Date Not Given" read as absent); business text stays a plain non-blank check.
- Owner's addition (decision 11): `POST /cases/search-court`, `POST /cases/{ref}/fetch-court` and `POST /admin/data-load/fetch` commit their call rows apart too. Their audit rows and case data stay in the request transaction.
- Portal: two messages in `frontend/src/lib/messages.ts`; `frontend/openapi.json` and `schema.d.ts` regenerated for the two new refusal codes.
- Tests: `tests/unit/test_napix_client.py` (renewal logs the 401 step first, a failure after renewal is logged once, a failed renewal on the 401 row, durations do not nest, a second 401 is an auth error); `tests/unit/test_system_health.py` (sentinel dates, business text); `tests/db/test_api_system_health.py` (rows survive a failure after the call and a failed audit, one test at a time per person, cap checked again after the locks, request transaction writes nothing, renewal counted once, past renewal rows not counted); `tests/db/test_api_napix_admin.py` (renewed success is ok, rows survive a failed audit and an unexpected error, the check and the Connection test exclude each other); `tests/db/test_court_search.py` and `tests/db/test_api_data_load.py` (call rows survive an unexpected error; `fetch-details` makes no court call); `frontend/src/server/api.test.ts` (the two messages).

**Decisions and reasons** (full list in the design note)
- A separate session, not a savepoint or a mid-request commit: a savepoint rolls back with the request, and a mid-request commit would release the advisory locks and commit half-done work. It keeps the CLAUDE.md rule that every call is logged and failures are never lost.
- The audit row is written apart too, so the per-API interval and the per-person cap, which count those rows, see every test that made a call. ASLMS's own defects after a call give a 500, not a hidden empty summary.
- The client emits the 401 step before the repeat, rather than pairing rows in SQL, since the rows carry no link. One predicate also covers old successful-renewal rows, so no data migration.
- A try-lock, not a blocking lock, so no pooled connection is held for another person's call; transaction-scoped, so safe under PgBouncer transaction mode (row 78).
- The connectivity check shares the Connection test's lock (decision 7, kept by the owner) to close the race of two Overview calls.

**Deviations from the design note**
- `POST /admin/data-load/fetch-details` makes no NAPIX call (it only queues `dossier` rows in the `request` lane), so it is already safe and not converted; a test proves no call and no call row. The other three routes are converted.
- Inventory of request-time callers: Test now, the connectivity check and the two `_with_napix` helpers (`api/routers/cases.py`, `api/routers/data_load.py`) are converted; the queue runner and the CLI already commit apart.
- The court routes interleave the call and case writes inside the service, so `NapixRecorder` takes an optional `session_factory`; when set (only by the two `_with_napix` helpers) every `flush(session)` commits apart. `_with_napix` also calls `flush_apart` in a `finally`.
- `CHECK_LOCK` and `napix_admin.lock_check` live in `napix_admin` because `napix_api_check` imports it (import cycle otherwise).
- The seam of `test_request_transaction_writes_nothing`: `get_session` replaced through `dependency_overrides` with a copy that reads `pg_current_xact_id_if_assigned()` before the commit (NULL proves no write).
- The stray second `approved_by: (pending)` line of `docs/design/api-health-checker.md` removed; the team-approve skill wording was already changed by the owner on `main`.

**Left for later**: data health's "failed today" count and failures list still include a renewal's 401 row (outside this row); past renewal rows whose repeat failed count twice until they leave the 7-day window (no rewrite of `napix_call_log`); typed test inputs and mail and SourceTrace cards (from row 109). No live NAPIX check was made (scripted gateway only).

## 2026-10-21 — No agency names in the portal (owner decision, on `main`)

- The owner's decision: the portal, its e-mails and documents written for others name only ASLMS and the Government of Assam, never SeMT or AMTRON. The owner said this earlier too. That first instruction was not recorded and was lost when the conversation was summarised.
- Removed from:
  - the sign-in frame's footer line (`T.auth.frame.maker`, now "ASLMS · Government of Assam");
  - `README.md` and the `CLAUDE.md` heading paragraph ("Owner: Government of Assam");
  - `docs/ASLMS_Process_Workflows.md`;
  - the sign-in mockup `docs/design/ui/aslms-sign-in-templates.html`;
  - a unit test's sample e-mail address.
- Earlier entries of this log, reports and design notes are history and stay unchanged.
- Guard tests: `frontend/src/lib/branding.test.ts` (no file under `src/` or `public/` names them; the application's name) and `backend/tests/unit/test_branding.py` (no file in the `aslms` package names them).

## 2026-10-21 — The NAPIX switch also reaches the API (owner decision, on `main`)

- Until now Compose passed `NAPIX_ENABLED` only to the `worker`. The `api` therefore always ran with the switch off, and the portal's own court calls answered `napix_off`: court search, fetch from court, the data-load fetch and System health's Test now. The owner approved passing it to the `api` the same way (`NAPIX_ENABLED: ${NAPIX_ENABLED:-false}`). It is still never written as on in any file, and the default stays off.
- The rule in `docs/operations.md` section 11 is updated to say so.

## 2026-10-21 — NAPIX signature check for PDF answers; warnings throttled (on `main`, outside a cycle)

- The owner saw the worker log flooded with "napix response_token mismatch". The call log showed the cause: all 20,287 Show Order answers in 24 hours failed the signature check, while every JSON answer verified. This is the gateway quirk for PDF answers recorded on 1 Oct. The PDFs are decrypted, checked (`%PDF`) and stored as before.
- `NapixClient.signature_matches` also accepts the unquoted Base64 and the encrypted `response_str` as signed forms.
- `_warn_mismatch` warns at most once per API every 10 minutes and counts the suppressed mismatches. Every call still records `token_verified` in `napix_call_log`, so nothing is lost.
- Tests in `tests/unit/test_napix_client.py`.
- Whether the gateway's real form is one of these will show in the call log after deployment. If it is neither, the warnings stay throttled. The System health inspector (row 123) will show the check per API.

## Portal UI polish (2026-10-21)

Row 115 `portal-ui-polish`, design `docs/design/portal-ui-polish.md`. No migration, no new endpoint, `frontend/openapi.json` unchanged, `docs/schema/schema.md` unchanged. It bundles the advisories of rows 106, 107, 108, 111 and 112 and adds a real-browser check.

**What was built**
- Round 1: the tab underline re-measures with a `ResizeObserver` and when fonts load; a bare `ref_no` in the case header stays monospace; an overlay's first focus goes to the first field, not Close; i18n lookups use `Object.hasOwn`.
- Round 2: the Transfers modal shows the clicked row's transfer; the modal's Orders tab pages past 50; a shared `useUrlOverlay` hook (Claim frame and System health) so closing leaves consistent history; a test for the double-confirm guard.
- Round 3: Send file on the custody card is secondary; the case header shows the printed item number.
- Round 4: Needs your attention lists a case once for "File received"; every Upcoming hearings row has a badge.
- Round 5: every legacy `Table` (26 files) became a `DataTable` and `Table` left the kit; a raw `<table>` stays only in `ReportView`, the cause list `EntryTable` and the month grids, enforced by `tables.test.ts`. The server-file guard in `pages.test.tsx` follows the components that server files render.
- Two backend reads: `case_ownership_view` needs `cases.view_scope` on the same membership for the `transfer_in` sight (as `visibility.member_bases`); `dashboard.me_block` adds the `confirm_next_date` case to `listed`. Tests in `test_visibility_transfer_in.py` and `test_dashboard_headline.py`.
- `uicheck`: package `frontend/e2e/` (Playwright, pinned), Compose service `uicheck` in `compose.dev.yml` under profile `uicheck`, run with `docker compose --profile uicheck run --rm uicheck`. It runs against the real `web` service with a dummy session cookie and a synthetic API answered in the browser, at 375, 768 and 1280 px. It fails on page overflow, inner sideways scrolling, clipped content, button and field sizes, lead-column widths, more than one primary, a missing fixture, any non-GET request and console errors. Output goes to `./data/uicheck/<run>/` (screenshots, `findings.json`, `index.html`).
- `docs/team/definition-of-done.md` gains a line: when `frontend/src` changes the integrator runs `uicheck` after `portal_smoke.py`.

**Decisions and reasons**
- Synthetic data and no sign-in bypass: the real sign-in needs the e-mailed code, and a token-minting command would be a bypass on a government system. This also keeps real party text out of screenshots.
- `uicheck` is a separate package so the portal image, its dependencies and the CI frontend job are unchanged. It checks geometry, not pixels (no golden images).
- Not in CI now: the browser image is about 2 GB (row 123).
- All legacy tables converted, not only row 112's screens, so no screen scrolls sideways on phones.

**Deviations from the design note** (full text in the note's Deviations, 1 to 9)
- Decision 8's first test asserts the service's `NotVisible` directly, since the router's login-level check answers 403 first.
- `DataTable` gained `rowHeader` and `rowClassName`; primary cell moves to the card top; two messages added (`T.case.partyNo`, `T.dash.ticketsOpenCol`).
- First focus falls back to the first control anywhere in the overlay (covers the phone drawer).
- The browser check found and fixed layout faults; `@types/node` is pinned; most fixtures are synthesised from `openapi.json`; the drawer is checked at 375 px only; redirect pages are not screenshotted.
- Review found two gaps, fixed: the guard treats a re-exporting barrel as a client module, and `DataTable` had `overflow: hidden` that cut wide tables on wide screens. `DataTable` now stacks as cards when it cannot fit (`fitTable`, `data-stacked`), `.dataWrap` is `overflow-x: auto`, and `uicheck` reports clipped content. Against the old image the new check gave 24 findings.
- Runs: first (`./data/uicheck/20261021-2006`) 77 page routes and 5 states, 205 screenshots, no findings, 121 s. After the fix (`./data/uicheck/20261021-2239`) 77 routes and 5 states, 205 screenshots, 244 passed, `findings.json` `[]`, exit 0.

**Left for later**: `uicheck` in CI (row 125, renumbered from 123 because row 123 was already the System health inspector); the owner's signed-in browser checklist on real data (row 124).

## System health request console (2026-10-22)

Row 123, design `docs/design/system-health-inspector.md` (approved 21 Oct 2026), branch `feature/system-health-inspector`. No migration, no table or column (head stays 0020).

**Built**
- The 17 court API cards on `/system` keep status and call-log history only and make no call; "Test now" left the card. A card opens a large modal at `?api=<key>&tab=request|response|history|docs` (`useUrlOverlay`, now with linked tab parameters). `?api=token` opens the Access token modal.
- Request tab: method, full URL (base URL without user-info), plain parameters pre-filled from held data and editable, validated per the specification and integration notes (`services/napix_inspect.py`, `services/napix_reference.py`), the plain string, masked envelope, `request_token`, cURL and Postman templates with placeholders. The request is built by a capturing preview of the real `hc.py` method (`integration/napix/preview.py`), so it is never a second copy of what is sent.
- Response tab: one live call per Send under the Test now guards (switch, quota floor, per-API interval, per-person hourly cap), HTTP and NAPIX status with meanings, timing, rate-limit headers, signature check, structure against the field inventory, and the full decrypted JSON for holders of `admin.service_health` and `cases.view_all` (audited `napix.response_viewed`, never the payload). A send is never applied to case data.
- Access token card (`services/napix_token.py`): held, issued, expires, accepted since issue, last renewal, read with no call from non-secret Redis metadata (`napix:token:meta`, `napix:token:requests:<date>`, 8-day expiry). "Check token" is one audited token request (`napix.token_checked`).
- Documentation tab: the three NAPIX PDFs behind the function, opened at the API's verified page, and an in-app reference. `api` mounts `./docs/specs/pdf:/app/napix-docs:ro`. Settings `NAPIX_DOCS_DIR`, `HEALTH_TOKEN_CHECK_MIN_SECONDS` (600), `HEALTH_RAW_MAX_BYTES` (2000000) in `core/config.py` and `.env.example`.

**Decisions**
- Nothing calls NAPIX on opening; every call is a person's Send, so quota use is attributable.
- No secret in any answer, log line or audit row, proved by tests; token requests write one log line (outcome, error family, HTTP status, duration).
- Review findings fixed (deviations 15 and 16 of the design note): a send with no body is refused with 409 `sample_hidden` when the held sample belongs to a case the caller cannot see; the last send shows names, CNRs, case and filing numbers only to the sender, `cases.view_all` holders, or for an unedited sample of a case the viewer can see, otherwise `‹not shown›` and `params_sha256` null.
- Token requests are not rows of `napix_call_log` in this item (design decision 11): every reader that counts calls would change, and whether a token request counts against the window is not yet measured.

**Deviations** (16 recorded in the design note, none changes a business rule): schema names `NapixTokenOut` and `NapixTokenCheckOut`; status `unknown` when no token is held and none requested; "Check token" is the modal footer primary; additive response fields; `params` in the audit row is a JSON object, plain string rebuilt in documented order; an unrelated calendar test now accepts " (Today)" on 22 Oct 2026.

**Left for later**: the owner-run live check, master switch on for that run only (row 128); a durable token-request record and the quota-counting decision (row 127).

## Ownership refinements (2026-10-22)

Row 120, design `docs/design/ownership-refinements.md` (approved 21 Oct 2026 with the architect's answers (a)-(h)), branch `feature/ownership-refinements`. Migration 0021 (head now 0021).

**Built**
- Migration 0021 (schema.md first): enum value `recommendation_status` + `claimed_elsewhere` and the `ref_event_type` row `recommendation_closed`. No table or column added; no grant change.
- A primary claim closes every other department's open recommendation as `claimed_elsewhere` (with `acted_at`, `reason`), writes one `recommendation_closed` event per closed row and lists them in the `ownership.claim` audit row (`closed_recommendations`). A stale Claim, Dismiss or Suggest by a closed department answers 409 `claimed_elsewhere`.
- A claim (primary or watcher) and an accepted transfer queue a request-lane `dossier` refresh through the queue and worker when the court record is missing or older than 24 h (`CLAIM_REFRESH_AFTER`); the outcome (`fresh`, `queued`, `in_progress`, `no_reference`, `failed`) is in the audit row and a failure never fails the claim.
- The matching engine never recommends a case that has ever had a primary owner and changes no band on it; `claimed_elsewhere` joins `NEVER_AGAIN`. Watchers arise only through post-claim suggestions or `stay_as_watcher` (plan deviation by owner decision).
- Court search by CNR, case number and filing number is answered from the ASLMS database before any guard (`court_search.answer_locally`): works with the master switch off, below the quota floor or over the hourly cap, audited as `case.search_court` with `calls` 0 and `source` local. The per-user hourly count leaves out zero-call rows. `fetch-court` answers 409 `already_fetched` before the guard.
- Alerts: every suggestion alerts the target department's claimers whatever its band (a suggestion raises one alert, not two); the closed department gets a named "Claimed by <DEPT>" ownership notice (`case_visible` false) and its open recommendation alert is closed.
- `aslms close-claimed-recommendations [--apply]`: one-off backfill, dry run by default, one `recommendation.close_claimed_backfill` audit row, no alerts for backfilled rows.
- Portal: the Search page ticks "Only cases I can open" by default (chip "Also cases I cannot open"; API default unchanged), the local-answer line "Found in the ASLMS database; the court was not asked.", the timeline line for `recommendation_closed` and recommendation statuses in words on the Ownership card; `schema.d.ts` and `openapi.json` regenerated.

**Decisions**
- Closing a rival recommendation is a status, never a deletion, so the legal-record history stays; the downgrade of 0021 refuses while any `claimed_elsewhere` row exists.
- The claim never fails on a refresh problem: the court record is a convenience, the ownership decision is the legal act.
- Local answers cost no NAPIX quota, so they are exempt from the guards and from the 30-per-hour count, yet still audited.

**Deviations** (eight recorded in the design note, none changes a business rule): migration written by hand because autogenerate cannot see an enum value or a reference row, and its downgrade test checks that the reference row stays while an event uses it (events are append-only); `answer_locally` takes a `settings=` keyword; validation factored into `_check_*` and `_local_*` helpers; a malformed CNR answers 422 from the request schema before any guard, as before; the backfill writes its audit row only when it closed something and closes human suggestions made after a claim as well; the 409 `claimed_elsewhere` also applies when no department is named; the scan counts the immediate closure under `closed_recommendation`; the ownership dialogs needed no change.

**Left for later**: the integrator runs `aslms close-claimed-recommendations` (dry run, then `--apply`) once after merge and migrating.

## 2026-10-23 — The developer never migrates the dev database (on the alerts-visibility-roles branch)

- During the row 121 build, the developer ran `alembic upgrade head` against the dev database, as its definition then told it to. Migration 0022 was applied on 22 Oct at 15:39 IST, before review, without the `migrate` step's backup or its `system.migrated` audit row. The next start refused: init's db-guard said the database is newer than the build.
- 0022's own downgrade was run on 23 Oct to return the dev database to 0021. It reversed the two matrix defaults (both audited) and removed the two alert kinds; no alert of those kinds existed. The services started again, and 0022 is applied by the proper `migrate` step after the merge.
- `.claude/agents/developer.md` now says to try migrations on a scratch database (`aslms_scratch`) and never to upgrade or downgrade the dev database. Autogenerate still only reads it.

## Alerts, private records and role defaults (2026-10-23)

Row 121, design `docs/design/alerts-visibility-roles.md` (approved 21 Oct 2026 with the architect's answers), branch `feature/alerts-visibility-roles`. Migration 0022 (head now 0022; 0021 went to row 120).

**Built**
- Two alert kinds, `new_note` ("New note", normal) and `listed_tomorrow` ("Listed for tomorrow", critical, immediate e-mail), added to `ref_alert_kind` by migration 0022 and the seed.
- `new_note`: one alert per permanent note (a finalised draft when the file moves), to the people working on the case who can read that note, key `new_note:<note id>`. It never carries the note text, and the note rule is applied on every alert reading path.
- `listed_tomorrow`: raised by the hourly date sweep from `ALERT_LISTED_FROM` (default 18:30 IST) from the next day's cause lists, once per case per date (key `listed_tomorrow:<case id>:<date>`), with court and item as printed (up to 5 entries). It closes and suppresses the `hearing_due` alert of the same case and date.
- New function `cases.view_private_all` ("View private records State-wide"; 53 functions, 51 active): private-to-office notes, documents and custody remarks are hidden from State oversight and the central operator unless the reader holds it. It is enabled for `auditor` by default, the super admin holds it always, and it takes effect only in a State-wide membership.
- Role defaults: `dept_head` gains `custody.recall`; `auditor` loses `assistant.use`. Migration 0022 changes a seeded matrix row only while it still holds the old default (`updated_by IS NULL`, no `access.matrix` audit row); each change writes an `access.matrix_default_changed` audit row and an `access_changed` event, a customised row is kept with an `access.matrix_default_kept` audit row. Fresh databases get the new defaults from the seed.
- `aslms alerts run --listed` runs the listing pass at once whatever the time; `.env.example` gains `ALERT_LISTED_FROM=18:30`. OpenAPI and the generated types regenerated (new `Permission` value); no screen change.
- Tests: `test_migration_0022.py`, `test_alerts_new_note.py`, `test_alerts_note_reading_paths.py`, `test_alerts_listed_tomorrow.py`, `test_notifications_send.py`, `test_custody_remark_visibility.py`, additions to the note and document visibility tests and the alert-rule and access-seed unit tests.

**Decisions**
- Private documents follow the notes rule, so no alert, e-mail or count can reveal a record to someone who cannot read it.
- Claiming a case and setting a stage stay quiet, by the owner's choice.
- The matrix migration never overwrites an administrator's choice.

**Deviations** (eight recorded in the design note, none changes a decision): migration number 0022 by build order; `.env.example` entry; regenerated OpenAPI; counters `listed_skipped: "before_window"` and `closed_listed`; title and body rendering details; `ref_permission` sort order; one existing test pinned to 14:30 IST; new test files.

**Left for later**: nothing new. The integrator applies 0022 with the proper `migrate` step (see the entry above on the dev database).

## 2026-10-23 — Field rows line up by their tops; uicheck checks it (owner, on `main`)

- The owner saw the Cause list filter row out of line: "List type" and "Court number" sat lower than "Words", and Search sat below the boxes. Field rows aligned their items by the bottom (`align-items: flex-end`), so a hint under one field ("At least 3 characters") raised that field's label and pushed the button down. The same rule was in the global `.row`, the shared filter bar (`.row`, `.dateGroup`, `.more`) and the Reports form.
- The fix, in every field row:
  - items align by their tops;
  - field labels are one fixed line (`--label-line`, 20 px);
  - in a row that holds a labelled field, anything without a label (a button, a link) drops by `--label-offset` so its top meets the boxes' tops.
- uicheck gained a field-row check: on one line of a row of labelled fields, label tops and box tops must match within 1 px. Against the old portal it flagged the Cause list and four Department mapping tabs (counsel codes, keywords, watchlist, discovery); after the fix it flags none.
- The owner had asked earlier that nothing be out of line. The polish round's checks measured sizes and leading columns, not label rows, so this was missed.

## 2026-10-23 — Owner decisions: no merge past a failing test; assistant approved; sign-in address error (on `main`)

- **A failing test is a failed gate, always.** The row 121 merge went ahead on the integrator's judgement although one or two discovery tests failed (each passed alone). The owner: "If something fails, correct it and then go ahead. Why go ahead with a failed test?" `.claude/agents/integrator.md` now says that one failure in any run stops the merge, and the developer fixes the cause. A flaky test is fixed, not skipped.
- The cause of those failures is fixed:
  - `tests/db/test_discovery_run.py` read `party_rows(...)[0]` as the row the runner took. Rows queued in one transaction share `created_at` and priority, so the runner may take either year first.
  - A `processed()` helper now finds the one row that is no longer pending. The first test checks that the taken row is one of the queued years, not a particular one.
  - Three consecutive runs: 10 passed each time.
- **Case Assistant (row 14) approved** by the owner with the recommended defaults. Court information from NAPIX is open to every assistant user for research. Internal material, including department uploads and uploaded court filings, follows normal visibility and is never sent to SourceTrace.
- **Sign-in from a different address.** When the page is opened at another address than the portal's (127.0.0.1 instead of localhost), the backend-for-frontend now answers `csrf_origin` with the portal's own address. The portal says "This page was opened at a different address from the portal's. Open the portal at http://localhost:3000 and try again." instead of "did not come from the portal". Test in `server/csrf.test.ts`.
- **No demo setup command** (owner): demo offices and users are created by hand.
- **The next hearing always shows its date** with the day count (owner, row 135 design): for example "Wed, 28 Oct 2026 · in 5 days". The final template is `docs/design/ui/aslms-final-template.html`.

## Court data freshness (2026-10-24)

Row 122, design `docs/design/court-data-freshness.md` (approved 21 Oct 2026 with the architect's recommended answers to the four owner checks), branch `feature/court-data-freshness`. Migration 0023 (head now 0023; the note's "0021" went to row 120 and 0022 to row 121). Closes items 10, 11 and 12 of `docs/ASLMS_Process_Workflows.md` section 6 and the two technical gaps listed with them. Tests and review passed (review round 4: may merge, no blocking findings).

**Built**
- **Disposed cases refreshed monthly for a year** (owner decision 10). A 02:30 IST daily task (`schedules.run_disposed_refresh`, job `disposed-refresh`) queues a dossier fetch for each disposed case with a CNR, not merged, fully fetched once, whose disposal day is within `DISPOSED_REFRESH_DAYS` (365) and whose last full refresh is older than `DISPOSED_REFRESH_EVERY_DAYS` (28). Lane `daily`, priority 55 (`PRIORITY["dossier_disposed"]`), cap `min(DISPOSED_REFRESH_DAILY_MAX (1,000), ceil(eligible / 28))`; a cap of 0 switches it off. The disposal day is `COALESCE(disposal_date, closed_at as an IST date)`. A dossier that shows a disposed case pending again sets `closed_at` to NULL and emits `status_changed` (`disposed` to `pending`), so the case rejoins the 20:00 status batches and the Sunday sweep. `aslms daily-cycle disposed` runs it by hand.
- **Corrected cause lists** (owner decision 11). New queue kind `causelist_recheck` (ref `YYYY-MM-DD`, lane `daily`, priority 21, `PRIORITY["list_recheck"]`), queued for today and tomorrow by the 18:30 run and for today by the 06:30 run (`CAUSELIST_RECHECK_MORNING`, default `true`). It makes Show Cause List calls only, one per current NAPIX list of the date that has a stored PDF and was not fetched or checked in the last `CAUSELIST_RECHECK_FRESH_MINUTES` (180). Same bytes: only `last_checked_at`. Different bytes: the PDF is parsed and the entries fingerprint (`entries_sha256`) compared; same entries is `same_entries` and writes nothing; different entries is a new `causelists` version (`version`, `supersedes_id`, own document and entries), the old row marked `superseded_at`, never edited or deleted. A PDF that fails to parse, yields no entries or is not a PDF never replaces a good list: a `source_failures` row of kind `causelist_reissue`, tried again next evening. A 628 on a held list is counted and changes nothing. `load_causelist_day` and the recheck share `pg_advisory_xact_lock` on the date. `aslms refetch-date <date> --recheck` queues it by hand (request lane, priority 20, `napix.refetch_requested` audit with `after.kind = "causelist_recheck"`).
- **Every reader takes the current version** (`superseded_at IS NULL`, `domain/causelists.py` `CURRENT_LIST` and `CURRENT_LIST_SQL`): calendar, case filters, inbox, matching, standing-counsel visibility, next dates, reports, reference benches, data load, napix admin, the cause-list screens, the case listing count, the listed-for-tomorrow pass and the System health samples. A source-scan test enforces it, with a named exception list. After a new version, cases in either version are rescored (a recommendation whose only evidence was in the withdrawn rows expires; suggestions, claims and ownership are untouched), next dates re-match, `hearing_due` alerts follow the current list, and each case whose placement changed gets a `listing_changed` event ("Cause list corrected", on the tracking card; dedupe `listing_changed:<new list id>:<case id>`).
- **Screens**: the Cause list screen shows a "Corrected list" chip and an "Earlier version" link; the case page's Listings grey out replaced rows ("Replaced by a corrected list"); data health gains `lists_corrected`, the recheck row and a `retention` block of table sizes; the Reports screen says "Calls are kept for 2 years; earlier days show no call figures" when a period starts before `calls_kept_from`. `GET /causelists/{date}/entries` answers the named list as `list`; each list carries `superseded`.
- **Call log kept 2 years, answers kept forever** (owner decision 12). A 03:45 IST daily task (`services/retention.py`, job `napix-log-purge`) deletes `napix_call_log` rows with `called_at` before the IST midnight of `today_ist - NAPIX_CALL_LOG_KEEP_DAYS` (730; 365-3650), in batches of `NAPIX_CALL_LOG_PURGE_BATCH` (5,000), each committed alone, for at most `NAPIX_CALL_LOG_PURGE_MAX_SECONDS` (600); more rows left ends the run `partial` and the next night continues. It writes a `job_runs` row and, when it deleted, one `napix.call_log_purged` audit row (system actor). Both new jobs are in `SCHEDULER_JOBS` and the 26 h JobLate rule. `aslms ops purge-call-log [--dry-run]` and `aslms ops retention-report` (row counts and sizes of the call log and `napix_responses` per API and year). `napix_responses` is never purged.
- **Technical gaps**: `aslms napix-probe-rate` now commits every call to the call log as it happens (`napix_store.require_call_log`); job dates come from `aslms/core/clock.py` (`IST`, `today_ist`, `ist_midnight`), the 21 `date.today()` calls are gone and a unit test refuses new ones.
- **Settings** in `.env.example`: `DISPOSED_REFRESH_DAYS`, `DISPOSED_REFRESH_EVERY_DAYS`, `DISPOSED_REFRESH_DAILY_MAX`, `CAUSELIST_RECHECK_FRESH_MINUTES`, `CAUSELIST_RECHECK_MORNING`, `NAPIX_CALL_LOG_KEEP_DAYS`, `NAPIX_CALL_LOG_PURGE_BATCH`, `NAPIX_CALL_LOG_PURGE_MAX_SECONDS`.
- **Tests**: `tests/db/test_migration_0023.py`, `tests/db/test_court_data_freshness.py`, `tests/unit/test_court_data_freshness_unit.py` (with the IST-date and current-version source scans), additions to `test_api_causelists.py` and to the case, cause-list, data-health and reports screen tests, and cases in `infra/prometheus/rules.test.yml`.

**Decisions**
- A daily slice (about 1/28 of the eligible cases a night) rather than one monthly burst: it spreads the allowance and one failed night delays little. Priority 55 sits after every live kind and the weekly sweep and before disposed-case order PDFs (80).
- The disposed refresh is a deliberate deviation from plan Table 4 ("weekly full refresh"): pending cases keep the weekly refresh, disposed cases get a monthly one for a year and none after; the owner's decision fixes the cadence.
- A new queue kind rather than a flag on `causelist_day`: eight readers find a day's row by that kind and ref.
- A re-issue is a new row pointing at the old (as `case_notes.supersedes_id`), not a version column on immutable entries. A new version only when the entries differ (owner check (c)); the morning recheck is on (check (a)); no orphaned `napix_responses` are purged (check (b)); the 1,000 a night cap stands (check (d)).
- The call-log purge needs no deviation: DB_STANDARD section 6 names it as the one exception and `aslms_app` has had DELETE since 0001. Purging `napix_responses` would need a change to the standard and a grant migration, so it is not done.
- `TZ` is not set in Compose: datetimes stay UTC-aware, logs stay UTC, and an explicit IST date can be tested.

**Deviations from the design note** (21 recorded in the note; none reopens a decision)
1. Migration 0023 by build order, with the CHECKs, enum value and reference row written by hand and the seven-column unique constraint named `uq_causelists_court_id_list_date_bench_id_napix_causeli_5f67`.
2. `CAUSELIST_RECHECK_MORNING` defaults to `true`, the owner's answer (a).
3. `CURRENT_LIST` lives in `domain/causelists.py` (re-exported by `services/causelists.py`) to avoid an import cycle with `matching`.
4. Readers not named in the note also take the current version: the listed-for-tomorrow pass, the System health samples and the new corrected-list counts; `causelist_view._validate` joins the scan's exceptions.
5. The data-health report gains a `meta` dict (`calls_kept_from`, `calls_kept_days`) on `Report.to_dict` and `ReportOut`.
6. `GET /causelists/{date}/entries` names the list `list` (field `list_` with an alias); lists carry `superseded`.
7. Disposed-refresh counters: `eligible` (the cap's base) and `due`; the 02:30 task writes the `job_runs` row, the CLI choice does not.
8. A recheck sets `last_checked_at` after an unparsable or empty re-issue, so a retried item does not call again that evening.
9. The hourly sweep refreshes an open `hearing_due` alert in place when the current row's court or item differs, with no notification.
10. The case page header ignores a superseded latest listing.
11. `napix_store.require_call_log(command)`; the probe commits each attempt with `NapixRecorder.flush_apart`.
12. The purge's dry run writes no `job_runs` row; `source_failures.resolve_prefix` resolves a list's `causelist_reissue` rows.
13. `queue.claim` orders by `priority, created_at, id` (rows queued in one transaction shared `created_at` and were claimed in arbitrary order, which made `test_discovery_run` fail once).
14. Re-issue tests replace the PDF parser with stored-form rows and answer with small PDF byte strings.
15. `queue.enqueue(..., as_new=True)` (review finding): a revived row takes the caller's priority, lane and a fresh `created_at`; the disposed refresh uses it, other callers are unchanged.
16. `listed_tomorrow` alerts follow a corrected list (review finding): refreshed in place when still listed, closed `expired` / `date_changed` when not, and the `hearing_due` alert it had closed is reopened when the court still gives the date.
17. The recheck commits after each list (review finding), taking the date's advisory lock again per transaction, so a late error keeps earlier lists and the retry calls only the rest. Catching the error per list was not taken: the item would end `done` with a list unchecked.
18. IST dates for document dates and the SourceTrace job's `run_date`; the unit scan also refuses the date of a UTC instant.
19. A system revival of a recheck row (review finding) takes the daily lane and priority 21 with no person.
20. One `status_changed` alert per restoration (review finding): key `status_changed:<case id>:pending:restored:<event id>`.
21. Tests: one test runs the real parser on `tests/fixtures/causelists/napix_lawazima_bench2048_2026-09-03.pdf`, stores it, reads it back (`stored_fingerprint == parsed_fingerprint`) and rechecks the same PDF with bytes appended (`same_entries`, no version).

**Left for later**
- Row 138 (advisory of the final review): `enqueue_daily_lists` revives an operator's done `causelist_day` row in the request lane with no person; the fix is the same one-line `as_new=True`; the code is identical on `main`.
- Row 139 (advisory of the final review): the runner writes call-log rows only when an item ends, while the recheck commits list results part-way; not new and not made worse by this row.
- A data-health button for the operator's recheck (CLI only for now), and purging `napix_responses` once the pilot's real sizes are known (`aslms ops retention-report`).
- Operations: apply 0023 with the `migrate` step before the first 18:30 run; the first real call-log deletion is in October 2028.

## Case details before order PDFs (owner, 24 Oct 2026)

2026-10-24. Backlog row 142, branch `feature/details-first`; no design note (a priority-only change asked by the owner), no migration.

**Why.** Daily-lane order PDFs of pending cases ran at 40, the same as daily dossiers, while the backdated load's cause-list days and dossiers ran at 41-48 and the queue claims by `priority, created_at`. About 166,000 pending order PDFs at 40 starved the load lane: only 18 load days finished in the 7 days before. The owner wants the remaining cause lists and every case's details completed first, with order PDFs after them.

**Built**
- `services/load_policy.py`: order PDFs of the daily, load and discovery lanes are 60 for a pending case and 80 for a disposed one (`LIVE_ORDER_PDF = 60`, `DISPOSED_ORDER_PDF = 80`), after daily dossiers 40, the load 41-46, discovery 41-43, the weekly sweep 50 and the disposed refresh 55. Request-lane order PDFs (a person's search, fetch from the court or claim refresh) stay at 40 (`REQUEST_ORDER_PDF`), so a person's own case still gets its orders quickly. `queue.PRIORITY["order_pdf_live"]` is 60.
- The load presets rank only the two detail kinds (41 / 44 and 42 / 46); `load_priority` gives a load order PDF 60 in every preset. `cases_first` and `cases_with_orders` both order dossiers before cause-list days; `lists_first` puts cause-list days first; order PDFs come after details in all three. `set_order` re-prioritises only pending load cause-list days and dossiers.
- Discovery order PDFs move from 49 to 60 (80 for a disposed case): at 49 they would still run ahead of the weekly sweep (50) and the disposed refresh (55), which are details, and a found case's details already come at 41; the same rule in every non-request lane keeps the policy one line and lets the one-off command use a single target.
- `aslms data-load pdfs-after-details [--apply]` (`data_load.pdfs_after_details`): a dry run by default, printing the counts by lane, status and target and the rows running now; with `--apply` every `order_pdf` row of the daily, load and discovery lanes below 60 in any status but `running` (pending, failed, skipped or done) takes 60 when its case (by the CNR in the ref) is pending and 80 otherwise, in batches of 5,000 (one commit each, `FOR UPDATE SKIP LOCKED`, so it never waits on or deadlocks with the worker) under a `job_runs` row `pdfs-after-details`. It repeats its keyset pass until a pass moves nothing (at most 5), so a row that was running or locked and came back below 60 behind the keyset is caught; `left` reports the rows still below 60 afterwards (run it again later). One audit row `data_load.pdfs_after_details` (counts, passes, left, request-lane rows kept, job run id) when anything moved. Request-lane rows are never touched. Idempotent: a second run moves nothing and writes no audit row. Needs `admin.data_load` (the `system` actor before a super admin exists). Runbook: `docs/operations.md` section 11.
- Docs: the queue priority table of `docs/ASLMS_Process_Workflows.md` section 2.6 and the load bullet of 2.5, decision 3 of `docs/design/data-load-console.md` (amended), the discovery note in `docs/schema/schema.md` and `docs/design/department-discovery.md`, the module docstrings.
- Portal: the preset "Case details with their orders" reads "Case details, then cause lists (order PDFs always come after details)" (`frontend/src/lib/messages.ts`); no other frontend change.
- Tests: the priority table and every origin (`tests/unit/test_data_load_unit.py`, `test_discovery_terms.py`), request PDFs at 40 and daily at 60 / 80 (`tests/db/test_queue_lanes.py`), the command's dry run, apply in batches and passes, every non-running status, idempotence, audit row, job run and permission, a failed and a skipped row revived at 60 through `queue-retry-failed` and `enqueue_order_pdfs`, a row that came back behind the keyset, a locked row skipped and moved by a re-run, and the claim order (a load dossier at 44 claimed before an older order PDF at 60) in `tests/db/test_pdfs_after_details.py`.

**Decisions**
- A pending row keeps the better priority on a later enqueue (`LEAST`), and a failed, skipped or done row is revived by `queue.enqueue` with `LEAST(old, new)` (every week for not-available PDFs, `schedules.enqueue_weekly`) or by `queue-retry-failed` at its own priority; so the command covers every status but `running` in the three lanes, and no old priority survives anywhere. Rows queued afterwards take 60 / 80 by the policy.
- One case-status rule, the enqueue path's (`QueueOrigin.order_pdf_priority`): only a pending case's order PDF takes 60; a disposed or `unknown` case, or a ref whose CNR matches no case, takes 80, in the policy and in the command alike.
- The command writes its audit row only when it moved rows, as `close-claimed-recommendations` does.

**Left for later**
- Operations, after the merge: `aslms data-load pdfs-after-details` (dry run), then `--apply`, once; safe while the worker runs; never killed hard (a hard kill leaves moved rows with no audit row).
## Case Assistant (2026-10-24)

Row 14, design `docs/design/assistant.md` (approved 23 Oct 2026 with the recommended defaults), branch `feature/assistant`. Migration 0024 (revises 0023; head is now 0024). Tests and review passed with no blocking finding; advisories 1 to 8 and 11 were fixed, 9 and 10 are left for later.

**Built**
- **The query contract on the SourceTrace connector**, separate from ingestion and provider-neutral: `AskRequest`, `AskScope`, `CaseContext`, `Turn`, `Answer`, `Citation` and the protocol `AssistantConnector` (`ask`), the new `SourceTraceProtocolError`, and the fake's `ask` for tests. The nature rule of `sourcetrace_ingest` is split so the assistant and ingestion share one definition of what may be sent.
- **`ASSISTANT_MODE`** = `off` (default), `preview` or `sourcetrace`. `sourcetrace` stays `not_implemented` until the real connector (row 36); with no connector every question is refused with 503 `assistant_off` before anything is stored. The fake is never returned.
- **Preview mode**: `services/assistant_preview.py` answers by PostgreSQL full-text search over the stored text of the corpus, with fixed answer wording ("Preview: passages found in the court records, not an AI answer.") and verbatim excerpts with page numbers as citations. All words first, then any word as a fallback for the case and My cases scopes (never for All court orders). No AI and no model of any kind.
- **Services**: `assistant.py` (conversations, `ask` in three short transactions, reading rules, audit, the court-record view), `assistant_sources.py` (the eligibility rule written once for both modes), `assistant_preview.py`.
- **API** (`assistant.use` on all): `GET /assistant/status`, `POST /assistant/ask`, `GET /assistant/conversations`, `GET /assistant/conversations/{id}`, `GET /assistant/court-orders/{order_id}` and `/file`; `GET /me` adds `assistant_mode`.
- **CLI** `aslms assistant status | ask | check`; `ask` is refused in prod. Ten `ASSISTANT_*` settings in `core/config.py` and `.env.example`. Preflight reports `ASSISTANT_MODE=preview` in prod as an ERROR.
- **Portal**: the case page Assistant tab, the sidebar Assistant page (conversation list and thread), the Sources used panel, suggested questions, the preview banner and badge, Copy to note (`NoteDialog` and `NoteComposer` take `initialBody`), the court-record page `/assistant/orders/[orderId]`, and `uicheck` fixtures.
- **Audit**: `assistant.asked`, `assistant.answered` and `assistant.court_order_opened`, holding digests, ids and counts, never text.
- **Database** (migration 0024): the new `assistant_messages` columns, three CHECKs, a partial unique index (one answer per question), the append-only trigger, `my_cases` added to `assistant_scope`, and one CHECK on conversations.

**Owner's decisions (23 Oct 2026)**
1. **Court information from NAPIX is open to every assistant user, for research.** Court orders and judgments of every case in ASLMS, whoever owns it, may be searched, cited and opened through the assistant with `assistant.use` alone (standing counsel included). The reason is that officers research earlier judgments and similar pending cases, and this material is public on the High Court website. A court order of a case the user cannot see opens only from a citation in the user's own answer, in a read-only court-record view that is audited.
2. **Internal material is private and never sent to SourceTrace.** Notes, note attachments, internal and admin documents, custody remarks, drafts and department uploads never cross the existing visibility. Department uploads, uploaded court filings included, stay private to the department under the normal document visibility, and a filing kept private to the office is never in the corpus.
3. **The scope switch This case | My cases | All court orders.** The case tab starts on This case; the Assistant page has My cases and All court orders. Switching asks the last question again. A one-line note under the question box names what is searched.
4. **A scrolling conversation.** The thread sits in a box of fixed height with its own scroll bar; the question box and the Sources panel stay in view; a new answer scrolls to the newest message.
5. **Preview mode is full-text search with no model, and is refused in prod.** It lets the owner check the assistant now. `aslms ops preflight` fails `init` in prod, and `assistant_state` answers `off` there.

Other decisions kept from the design: conversations are private to the user (not even the super admin or the Auditor reads them), append-only and never deleted; 30 questions an hour per user; 200 messages per conversation; one unanswered question per user; filing citations are re-checked against the reader's current visibility on every read; what is sent to SourceTrace is fixed now (the question, the last six turns, court-public case facts, the order corpus description and the filing allow-list; never notes, owners, recommendations or the user's identity).

**Deviations from the design note** (full text in the note's Deviations)
1. Branch based on `feature/court-data-freshness`, so 0024 revises 0023.
2. 0024 autogenerated against a scratch database at 0023; CHECKs, trigger, grants and enum value written by hand.
3. `ADD VALUE 'my_cases'` runs last, in an autocommit block.
4. `case_contexts` returns dictionaries; `assistant.py` builds the `CaseContext`s (import allow-list).
5. `Citation.rank` added.
6. `ask` returns ids (`AskResult`); the router and CLI read messages back through `assistant.message`.
7. Merges hold back a provisional case that has conversations; `case_dedupe` does not re-point them. This corrects the schema's earlier "re-pointing" wording.
8. Extra ids in `scope_info` and in the audit rows (`orders`, `via`, `conversation_id`, `attempts`), no text.
9. A per-user advisory lock in transaction A, so two conversations cannot both pass the hourly count.
10. A failed answer's `content` holds its explanation in words; a stop-word-only preview question gets "Use more specific words".
11. `CitationOut.open` is null for an unavailable source; the ordinary order file route only when the reader also holds `documents.view`.
12. The preview takes the best page of every document first, then second pages, so related orders are not crowded out.
13. Preflight reads `assistant_state` instead of importing the connector.
14. Setting bounds chosen (the note gave defaults only).
15. Ask is the one primary of the Assistant page and secondary on the case tab; chips fill the box without asking; switching scope re-asks the last question.
16. `uicheck` also checks the court-record view with `?m=`; fixtures' `/me` has `assistant_mode: "preview"`.
17. An unavailable source names nothing (no ids, type, date, page, excerpt or case number).
18. Court-order citations are re-checked on every read too; they never hide the answer.
19. The ordinary order link follows the membership that sees the case, not the login's union of functions.
20. One unanswered question per user across all conversations (409 `question_in_flight`).
21. A case given outside the case scope is refused (422 `scope_mismatch`) before any lookup; an unseen case answers exactly like an unknown one.
22. Control characters in a question are refused (422 `bad_question`, reason `control_characters`).
23. An unexpected connector failure logs the exception class, the conversation id and the question digest only.
24. The preview's time is one budget; related orders run last in a savepoint and only they are dropped on a timeout or error.

**Left for later**
- Row 36: the real connector's `ask`, the citation mapping `_map_citations` by `sourcetrace_ref` (review finding 9) and the questions S1 to S5 for SourceTrace, including whether it keeps questions.
- Row 140 (review finding 10): the CLI `ask --user` check of the named login.
- Row 141: the owner's browser check at 375, 768 and 1280 px and the dev-database run of the preview.
- Streaming answers, Acts, rules and policies citations, District Court material and OCR (row 96) stay out.
- Operations: apply 0024 with the `migrate` step after the merge.

## October follow-ups (2026-10-24)

Row 137, design `docs/design/followups-oct.md` (approved 24 Oct 2026 by the owner with the six recommended answers, including the DB_STANDARD.md sentence), branch `feature/followups-oct`. It bundles rows 113, 114, 126, 129, 130, 132, 133 and 134, which stay marked "merged into 137". No migration and no table change: `docs/schema/schema.md` is unchanged. Tests and review passed; the final re-check said "may merge"; the full suite after merging `main` gave 2246 passed, 3 skipped.

**Built, by area**
- **NAPIX connections and call records (114-1).** `db/session.get_apart_engine`: a small engine of its own for apart writes (`DB_APART_POOL_SIZE` 3, `DB_APART_POOL_TIMEOUT_SECONDS` 10, no overflow), used by every `flush_apart`, `write_audit_apart` and request-path `NapixRecorder`. `deps.napix_request` replaces `napix_client` at the five request paths: a per-process semaphore of `NAPIX_REQUEST_SLOTS` (6), a wait of up to `NAPIX_REQUEST_WAIT_SECONDS` (20) with no database connection held (the read-only transaction is committed first, and a session that has written raises `RuntimeError`), the guard run again inside the slot, then 503 `napix_busy` with `Retry-After: 15` when no slot frees. The refusal writes nothing and is not counted against the hourly searches. The main pool's 5 + 10 and 30 s are now explicit constants. `aslms ops preflight` checks the connection budget (slots + 1 worker + 1 scheduler + apart pool + 4 reserve against `PGBOUNCER_DEFAULT_POOL_SIZE`; an error at `APP_ENV=prod`, a warning otherwise). `aslms ops pool-check` is a read-only load check through PgBouncer. The database load test `test_napix_connections_load.py` has a control that reproduces the old starvation.
- **Audit rows always written (114-2, 114-3, 114-4).** Test now, the console send, Check token and the connectivity check build a minimal `after` first and write their audit row in a `finally`, with `unexpected: <ExceptionClass>` (the class name only) when something unexpected happened, then raise again. An empty `flush_apart` resets `response_ids`.
- **Renewals are not failures (113).** `domain/ops.py`: `renewal_step()`, `failed_call()` and `COUNTED_CALL_SQL`. The renewal's 401 step stays in every call count and quota count and leaves every failure reading: the data-health screen (today's failed, families, last failure), the data-health report, the quota window card, the per-person failed columns and the Prometheus metric, which gains `outcome="renewal"` (`NapixErrorsHigh` no longer counts renewals; a promtool case covers it). The load report names the step `renewal`.
- **System health console (129, 134).** The stored answer's size is read before its payload (`response_too_large`, "This answer is too large to outline here."); party names go to 200 characters as `party_name` while `advocate_name` stays 99; each opening of the full answer is fetched again and so audited; a typed value never confirms a hidden sample (`edited: true`). uicheck fixtures for the token card and the CNR console; Copy, Download, Help and Try again at 36 px (`size` props on the kit with unchanged defaults).
- **Ownership (130).** `close_claimed_backfill` keeps a suggestion made after the claim open (a repeat `--apply` closes 0); `matching.apply_scores` takes the case lock before reading claimed state, in case-id order, with one deadlock retry; `alerts._suggestion_event` returns early on a missing target.
- **Working bases per membership (134-1).** `visibility.working_names` and `working_condition_any`; `custody.shows_remark`, `works_on_case`, the hearing calendar and `acting_member`'s error choice read every membership, so a login with a State-wide and a department membership sees its working cases' remarks.
- **Listed-for-tomorrow (134-3).** One listing per court item (list type, court number, printed item), the NAPIX copy preferred over the website list over the local directory; rows with no court number are never merged.
- **Migration audit helper (134-2).** `aslms/db/migration_audit.py` (`audit_once`, `event_key`, `record_downgrade`, `application_no`) for future reference-data migrations; runbook section 6 says a downgrade of such a migration is a restore. 0022 is not edited.
- **No local model (132).** The premise was corrected by measurement: PyMuPDF 1.28.2 in the host venv and in the `api` and `worker` images holds no onnxruntime; the telemetry line most likely came from a host process. `tests/unit/test_no_local_model.py` and the preflight check `no_local_model` (fatal at every `APP_ENV`) stop the system if an AI runtime appears. The pin stays `>=1.24,<2`.
- **`migrate` refuses a stale image (133).** Compose mounts `./backend:/src:ro` into `migrate`; `aslms ops migrate` hashes `/app/aslms` and `/app/migrations` against `/src` and exits 5 on any difference before any backup, or continues with a note when `/src` is empty. `restore` is not gated.
- **Portal and checks (126, 134-4).** uicheck keeps every non-geometry finding on a redirect (`GEOMETRY_KINDS`, `kept`); `DataTable` measures when its rows or columns change; the two order-sensitive discovery tests were already fixed on `main` (ffc128e).

**The owner's six approved answers**
1. When every court-search slot is in use, wait up to 20 s without a database connection, then refuse with "Court searches are busy; try again in a few seconds" (503, retry after 15 s); not counted against the hourly searches; six slots per api process.
2. A listing held on both the website PDF list and the NAPIX list shows once, the NAPIX copy; a row with no court number is never merged.
3. A future PyMuPDF that brings onnxruntime stops the start at every `APP_ENV`.
4. `migrate` refuses any difference in `aslms/` or `migrations/`.
5. Renewals stay in "calls" and leave "failed" everywhere.
6. One sentence on migration audit rows added to `docs/DB_STANDARD.md` (at the end of section 7, see deviation 12 of the design note).

**Deviations** (the design note's Deviations section lists all 19 with reasons; none changes a business rule or an API field)
- `renewal_step()` uses `IS NOT DISTINCT FROM 401` so a timeout stays a failure, with a second helper `failed_call()`.
- The main pool's numbers are constants, not settings; preflight reads `pgbouncer_default_pool_size`.
- The busy refusal is raised by `deps.napix_request` as the HTTP answer itself; the guard runs again in the slot in the court-search routes and inside the services elsewhere.
- The deadlock retry is per case inside the case's savepoint, not a rollback of the whole batch.
- The full-answer query counts openings (`Collapsible onToggle`) because the body stays mounted.
- `GET /me/calendar` was already correct per membership; the hearing calendar was the one changed.
- The DB standard sentence sits at the end of section 7, which has the reference data; there is no migrations section.
- Review fixes: the quota window card, per-person failed columns and load report also leave renewals out; Test now, the console send and Check token keep their audit row when the call itself raises; the load test dropped a pool assertion that could never fail.
- `next build --webpack` was used in the worktree; the integrator's `docker compose build web` builds with Turbopack.

**Left for later** (follow-up rows 143 to 148)
- Row 143: the matching engine's deadlock retry only helps inside a case's savepoint; `rescore_all` holds up to 500 locks per batch; no test of the retry path.
- Row 144: the console's `response_id` still tells the sender that an answer was stored (a residual oracle).
- Row 145: the preflight `no_local_model` scan takes about 5.7 s on the Windows host venv at every start.
- Row 146: Check token's audit row loses the token request's outcome when the error is raised inside `token()`.
- Row 147: a failing `flush_apart` or `write_audit_apart` in a `finally` replaces the call's own exception.
- Row 148: no test of a call error followed by an enrichment error in `napix_api_check.run`.
- Operations: after the merge, rebuild with `docker compose build` and `docker compose --profile ops build migrate`; the design's Verification steps 3, 6, 7 and 9 (pool-check numbers, uicheck, the migrate refusal, the onnxruntime log count) are the integrator's. Rows 124, 125 and 128 (owner checks, CI adoption of uicheck) are unchanged.

## Case workspace and Administration hub (2026-10-25)
Row 135, design `docs/design/case-workspace-admin.md` (approved by the owner 23 Oct 2026 with the recommended answers to its five open questions), branch `feature/case-workspace-admin`. Migration 0025 (revises 0024; head is now 0025). Tests and review passed.

**Built**
- **Plain case vocabulary.** No eOffice words in the portal, alerts, e-mails and user documents ("Files" becomes "Cases", Send case and Recall case, "With: <designation>", Case received and Case recalled). Code names, API paths and JSON fields are unchanged; `/files/*` routes redirect. Wording guard tests in both suites (`tests/unit/test_wording_guard.py`, `frontend/src/lib/wording.test.ts`) with allow-lists for the computer-file sense and the legal verb.
- **Case page.** Template A with a sticky action rail (Your task with the latest remark, "See all remarks (n)", next hearing countdown in days, quick actions, the case's journey) and a remarks and notes history panel (`Rail.tsx`, `Remarks.tsx`).
- **Cases list.** Cases with me, Sent by me and Pending action with lead badges and a "Held by" control; `/cases/with-me`, `/cases/sent`, `/cases/pending`.
- **Administration.** Template A with the Users side panel (status filter) and user types as cards opening grouped plain-language switches with a batch Save and a leave guard.
- **API (all additive and read-only except one write).** `GET /cases/{ref}/custody` takes `order` and returns `remarks_shown`; `CustodyCardOut.due_soon`; `SentItemOut.current`; `PermissionOut` group fields; `GET /admin/access/defaults` and `/overview` (`users.view`); `GET /admin/users?status=`; `PUT /admin/access/types/{role}` (`access.manage_types`; 1 to 60 changes, 400 `reserved` or `retired`, nothing saved on refusal, audit `access.matrix` per changed function).
- **Migration 0025.** A reference-data migration: `ref_note_kind` `file_noting` becomes "Office note" and `ref_event_type` `custody_moved` becomes "Case moved", only where the seeded text is still held. Seed matches (`NOTE_KIND_LABELS`, `EVENT_TIMELINE_LABELS`).
- **Tests.** `test_migration_0025`, `test_access_matrix_batch`, `test_access_defaults_overview`, `test_custody_card_due_soon`, `test_custody_history_order`, `test_custody_sent_current`, `test_users_status_filter`, `test_permission_groups`, `test_wording_guard`; frontend `rail.test`, `remarks.test`, `cases-list.test` (renamed from `files.test`), `cases.test`, `wording.test`, `routes.test`; uicheck fixtures, routes and states.

**Decisions and reasons**
1. The migration writes no audit row, as 0016 did, because it changes the seed's own labels; each label changes only while unedited, so an administrator's change is kept.
2. Alerts already stored with old titles are left as sent (open question 5), so the record of what was sent is not rewritten.
3. The batch save refuses `admin.tickets` and retired functions as a whole, so no partial matrix is ever saved.
4. User-type cards count users through the same scope function as the Users list (`access.user_scope_roots`), so the numbers agree.

**Deviations** (the design note's Deviations section lists 13 with reasons; none changes a business rule, a function or an API field)
- The rail sits beside the tabs only from 1100 px and while the workspace is at least 936 px wide (measured); the main column minimum is 600 px, not 640.
- A sent leg has no `due_soon`, so Sent by me uses the default 2-day window (`SENT_DUE_SOON_DAYS`).
- Remarks and Notes are in-panel tabs, not URL parameters; only `?remarks=all` is in the address.
- The browser's Back button is not caught by the leave guard (only links, close and reload).
- Two Case Assistant buttons that were 30 px on phones are now normal size (uicheck size rule).
- A local uicheck run passed this item's routes at 375, 768 and 1280 px; it also reported the System health code blocks scrolling sideways and the court-record view never reaching network idle, neither touched here.

**Left for later**
- Office statistics stay out of scope (row 136, the MIS screen).
- Operations: apply 0025 with the `migrate` step then `init`; rebuild with `docker compose build`; the Compose uicheck run and the design's browser checks (Verification steps 5 and 6) are the integrator's and the owner's.

## 2026-10-25 — Database audit; backups off in development; old folders kept (owner, on `main`)

- **A read-only audit** of the dev database (2.6 GB) and the files (store 12 GB) found nothing big that is unused: the unused tables total under 1 MB. The space goes to:
  - backups, 18 GB, on the data disk;
  - NAPIX case data stored three or four times, about 310 MB;
  - two never-used indexes;
  - backfill `order_stored` events.
- **Follow-ups:** row 156 (storage tidy-up, to be designed) and row 155 (act and advocate names never resolved to their masters, 0% filled; the owner will resolve it later).
- **Backups:** the owner does not need them now.
  - The backup service is put behind the profile `backup` in `compose.dev.yml`, so development starts without it. The pilot (`compose.yml` alone) keeps it running.
  - `migrate` still writes its own pre-migrate dump.
  - The existing 18 GB of dumps and the store mirror are deleted by the owner by hand (the agent was refused the delete).
- **Old folders are kept:** the owner asked to remove them only if their data is verified elsewhere, and it is not:
  - `data/causelists`: 1,773 of its 1,775 PDFs are the GHC website copies and are not in the document store;
  - `data/storage`: 521 of its 522 PDFs, from the pre-reset build, are not in the store.

## One Case inbox (2026-10-25)
Row 152, design `docs/design/case-inbox-merge.md` (approved by the owner 25 Oct 2026, including decisions 3, 4, 8 and 14), branch `feature/case-inbox-merge`. No migration, no visibility change.

**Built**
- **One "Case inbox" menu with six tabs.** Working on, Sent by me, Claimed by me (`cases.claim`), Disposed, Department cases (whole-department and State-wide readers) and Pending action (`custody.track`). The Cases menu is folded in; old `/cases/*`, `/files/*` and `/inbox/files` addresses redirect with the query string. The case page stays at `/cases/<ref>`. The nav pill is the Working on count, the pending figure only for trackers.
- **Working on** reads `GET /inbox/mine?view=working`, with a Show control (All / With me / With my offices) and a side panel.
- **API, additive and read-only.** The custody brief gains `due_soon` (same rule and window as the custody card, `request_due_soon_days`) and `sent_by` (`CustodySentByOut`, moved up in `schemas.py`). The `working` view now also lists every case whose custody row the caller holds whatever its status, ordered by the caller's own due date first, then the next hearing. The `files` view stays for compatibility; the portal no longer reads it.
- **Tests.** `backend/tests/db/test_my_cases.py` (`test_working_includes_disposed_case_with_me`, `test_working_order_my_due_first`, `test_brief_due_soon_window`, `test_brief_sent_by_from_current_leg`, `test_brief_has_no_remark`, `test_working_count_matches_list`, `test_claimed_items_carry_new_brief_fields`, `test_openapi_brief_lists_the_new_fields`); frontend `inbox.test.tsx`, `routes.test.ts`, `shell.test.tsx`, `cases-list.test.tsx`; uicheck routes, states and fixtures for the Case inbox.

**Decisions and reasons**
1. No combined API: Working on extends `/inbox/mine` because two paged lists cannot be merged and paged correctly in the browser, and the counts would disagree.
2. A case with me stays in Working on after it is disposed (owner's choice at approval); it also appears under Disposed.
3. The brief carries no remark; the remark stays on the case's custody card (custody-workflow decision 25).

**Deviations** (the design note's Deviations section lists six with reasons; none changes a business rule, a visibility rule or the API)
- Case inbox is the current menu entry on every case page.
- The side panel shows where a case is from the row's brief; the columns stay "-" unless `custody.with_me`.
- `/inbox` and `/cases` choose the first tab from `/me` alone, without `/inbox/counts`.
- `/inbox/mine/counts` is read only with `cases.view_scope`, so a login holding only `cases.view_all` gets no 403 banner.
- uicheck has one login, which is a tracker; "a non-tracker does not see Pending action" is covered by vitest only.
- The side-panel remark request carries `offset=0`.

**Left for later**
- Title Case labels and the multi-level menu are row 153, after the owner's mockup.
- The Compose uicheck run and the design's browser checks are the integrator's and the owner's.

## Navigation polish, round 1 of 3 (2026-10-25)
Row 153, design `docs/design/portal-ui-polish-2.md` (approved by the owner 25 Oct 2026 with the recommended answers to open questions 1-7), branch `feature/portal-ui-polish-2`. One migration, 0026 (reference data and one index).

**Built**
- **Title Case labels.** A shared helper in the frontend (`lib/titleCase.ts`, `lib/labelRules.ts`) and in the backend (`aslms/core/titlecase.py`); a vitest over `messages.ts` and a pytest over function labels keep every label in Title Case (tests `titleCase.test.ts`, `labels.test.ts`, `test_titlecase.py`).
- **Full user-type names** (Super Administrator to Auditor) with the plan's Table 1 descriptions. Migration `0026_portal_ui_polish_2.py` relabels a row only while its label still holds the old seeded text, sets a description only where it is NULL, and adds the unique index `uq_ref_role_label_lower` on `lower(label)`. The seed sets labels on insert only. API messages naming types use the full names.
- **Edit Name for user types.** `PATCH /admin/access/types/{role}/name` behind `access.manage_types`, audited `access.type_edited` with before and after (tests `test_access_type_name.py`, `test_migration_0026_type_names.py`, `test_seed_and_refno.py`).
- **Side menu expands one level only** (Administration, Data Collection, Reports, System Health): `NavTree.tsx`, 220 ms, chevron, one open branch, treeview keys, phone drawer, reduced-motion fallback.
- **Checkbox alignment rule** in the kit (`CheckField inline`) with a uicheck step.
- **Dashboard greeting and view switch** (`SegmentedSwitch` options with `title` and `disabled`).

**Decisions and reasons**
1. The migration writes no audit row (as 0016 and 0025), because it changes the seed's own labels; an administrator's edit is never overwritten.
2. Reference values and alerts already sent are not re-cased, so the record of what was sent is kept.
3. No visibility or permission change; the only new write is Edit Name.

**Deviations** (the design note's Deviations section lists 15 with reasons; none changes a decision, a function or a business rule)
- The migration is 0026, not the next number after 0025 assumed elsewhere; row 154, if it needs one, takes 0027.
- Edit Name refuses control characters (`label_bad_characters`) and collapses ordinary white space.
- Units in labels are written out ("Hours", "Days"); `SENTENCE_EXCEPTIONS` (65 entries) holds the sentence fragments exempt from the rule.
- `tests/db/test_memberships.py` gave five seeded `ref_role` rows distinct labels, because the new index refuses equal ones.
- `access.type_edited` reads "User Type Name Changed" in the Audit Log; two label keys were renamed.

**Left for later**
- Round 2 (row 162, Office Picker, Users toolbar, User Details modal, simpler Department Mapping) and round 3 (row 163, Filter Layout B, View Cause List modal).
- Operations: apply 0026 with the `migrate` step, then `init`; rebuild with `docker compose build`. The Compose uicheck run and the design's browser checks are the integrator's and the owner's.


## Office Picker, Users toolbar, User Details and Department Mapping (2026-10-26)
Row 162, design `docs/design/portal-ui-polish-2-admin.md` (a pointer to `docs/design/portal-ui-polish-2.md`, decisions 27-43, approved by the owner 25 Oct 2026), branch `feature/portal-ui-polish-2-admin`. Round 2 of 3. No migration.

**Built**
- **API (read-only).** `GET /admin/offices/choices?purpose=...` (purposes `users`, `membership`, `office_parent`, `counsel_codes`, `keywords`, `watchlist`, `audit`) answers the offices one picker may offer, in tree order, each with its ancestors; `subtree=false` on `GET /admin/users` and `office_subtree=false` on `GET /audit` narrow a filter to the office itself. Tests `test_office_choices.py`, additions to `test_api_users_list.py`, `test_api_audit.py`, `test_audit_search.py`.
- **Frontend.** The kit's `OfficePicker` (ARIA combobox over the office tree, filter by name or code, path under a match, keys, clear, Include Sub-offices, Inactive badge) used in the Users filter, Add User, Add Office, New Office's parent, the mapping add rows, Map and Change Office, Reports' Holding Department and the Audit Log office filter; the Users toolbar with More Filters and filters in the query string; the User Details modal on `/admin/users/<id>` (Overview, Offices, Functions with Given and Taken marks, Activity), `?user=<id>` redirecting; Department Mapping without notes or per-rule weights in the forms, one toolbar and add row per tab, a menu per row, Recommended From Cause Lists always shown, Scoring with sliders, the band bar and a save bar. Five new uicheck states and fixtures.

**Decisions and reasons**
1. The list endpoint is `/admin/offices/choices` (the offices router carries `/admin`), declared before `/admin/offices/{code}`.
2. `include_inactive` needs `offices.manage` (except for `audit`, which always lists inactive offices) and widens `users` only; the other purposes stay active only.
3. Each office's `ancestors` names every office above it, also those outside the caller's subtree, so a match shows its full path. Visibility of what a caller may pick still follows the function held in each membership.
4. Change Office is offered only on counsel codes, because only `PATCH /admin/counsel-codes/{id}` accepts an office change; the other mapping rows offer Deactivate or Reactivate.
5. Keywords and Watchlist search filters in the browser (those lists have no `q` and are unpaged).
6. Reports' Holding Department offers every active department from `GET /custody/recipients`, since a case may be with any department.
7. No visibility, permission or business rule changed; no new write.

**Deviations** (15 listed with reasons in the design note's "Deviations, round 2"; none changes a rule or a function)
- The status "Off" reads "Sign-in Off"; More Filters shows only to the Super Administrator; the Watchlist add row drops Reason; "+ sub" is a new `SENTENCE_EXCEPTIONS` entry.

**Left for later**
- Round 3 (row 163): Filter Layout B, date navigator, View Cause List modal.
- Row 165: Change Office for keyword, name-pattern and watchlist rows needs an API change; `q` on those three lists.
- The Compose uicheck run and the design's browser checks are the integrator's and the owner's.


## Filter Layout B, date navigator and View Cause List (2026-10-26)
Row 163, design `docs/design/portal-ui-polish-2-filters.md` (a pointer to `docs/design/portal-ui-polish-2.md`, decisions 21-25, approved by the owner 25 Oct 2026), branch `feature/portal-ui-polish-2-filters`. Round 3 of 3. Frontend only, no migration, no API change.

**Built**
- **Kit.** `FilterCard` (one form with hero, fields, actions, More Filters and summary zones; auto-fill grid so a phone never scrolls sideways) and `FilterBar layout="card"` with `hero`, `more`, `wordsHint` and `countLine`.
- **Pages on Layout B.** Search, Department Cases, Cause List, Reports, Audit Log and the Data collection queue; each shows a strip with its count and removable chips.
- **Cause List.** Date navigator (Previous Day, Next Day), Lists Held from `totals.lists`, Previous List and Next List inside the no-lists notice, and the View Cause List modal (printed entries as a `DataTable`, Original PDF tab with a `probeFile` pre-check in `lib/api/client.ts`, `view` and `vtab` in the address).
- **Tests.** `filterbar.test.tsx`, `ui.test.tsx`, `causelist.test.tsx`, `audit.test.tsx`, `reports.test.tsx`, `search.test.tsx`, `inbox.test.tsx`, `data.test.tsx`; uicheck fixtures for a held day and five Layout B states (69 passed locally with Chromium against `next dev`).

**Decisions and reasons** (12 deviations are listed with reasons in the design note's "Deviations round 3"; none changes a rule, function, API or what a caller may see)
1. `FilterCard` is always one `<form>` so the hero is not remounted when data adds the right zone; More Filters fields mount on first opening and leave the tab order while closed.
2. Department Cases draws only the filters its list already takes; Cause-List Date, Status and Bench of the note's table stay out because they would need API changes.
3. A court-wide cause-list file has no bench id and is named by its list id in `view`; a tab change replaces the address so Back still closes the modal.
4. The PDF tab asks for the file first so `no_pdf` and `file_missing` show the API's message; a holder of `documents.download` alone gets Download without the viewer.
5. Audit Log shows From and To always with quick choices; the Period select is gone and the API's period refusal shows under To. Queue's Reference Starts With now applies on Search.
6. The Office Picker list is kept inside the viewport near the right edge (found by the browser check).

**Left for later**
- The Compose uicheck run and the design's browser checks are the integrator's and the owner's.


## Partial counsel-code match (2026-10-26)
Row 154, design `docs/design/partial-code-match.md` (approved by the owner 25 Oct 2026 with answers a-e), branch `feature/partial-code-match`. Owner decision of 25 Oct 2026: an exact counsel code stays a strong recommendation; a partial match is also recommended, lower, as a possible match the department decides on by claiming.

**Built**
- **Matching engine** (`services/matching.py`, `matching_rules.py`): a printed code that no active mapping names exactly is compared with each department's code as a set of comma-separated parts (respondent markers removed, dots significant). Contained, contains or same parts gives a `counsel_code_partial` signal carrying `printed`, `relation` and a server-written `reason`. Engine version 2.
- **Scoring settings**: sixth weight `weight_counsel_code_partial` (default 0.600), kept by the service inside the possible band and below the counsel-code weight; versions and history as before.
- **Migration 0027** (`0027_partial_code_match.py`): the column, two CHECKs and, on a database with settings, a new version with an audit row and a `config_changed` event. `schema.md` was extended first; `frontend/openapi.json` regenerated.
- **API**: the unmapped-codes report lists partly matching mappings in the caller's office subtree; signals reach `GET /inbox/recommended` and the per-case scores.
- **Portal**: the Scoring tab shows the sixth weight with the band checks and a dash in history for older versions; Case Claim's Why box shows the reason with its 0.600 contribution; the Recommended From Cause Lists panel says Partly matches and pre-fills the office when exactly one mapping is in scope.
- **Tests**: `test_matching.py`, `test_api_matching.py`, `test_matching_rules_admin.py`, `test_alerts_generate.py`; vitest `mapping.test.tsx`, `claim.test.tsx`, `signals.test.ts`, `mapping.test.ts`.

**Decisions and reasons**
1. The smaller part set must hold a part outside the generic stop-list (extendable by single-part generic State codes), so `AG` or `SC` alone never reaches `SC, AG`.
2. An exact match wins and a department with an exact signal loses its partial ones; several departments may each get a possible match.
3. No alert for a possible match; nothing is ever assigned automatically.
4. Because the partial weight must sit between the possible threshold and the counsel-code weight, no settings save can push an exact match out of its band; the existing expiry test now uses the code's own override.

**Deviations** (8 in the design note's Deviations, none changes a rule)
- Migration is 0027, not 0026 (0026 went to row 153); label "Partial Counsel Code" in Title Case; `counsel_code_scope` sits in `matching_rules.py`; reason wording without a date or side; the migration's event insert is guarded; the inbox test lives in `test_api_matching.py`; `test_migration_0016.py` seeds without settings when the column is missing.

**Left for later**
- Apply 0027 with the `migrate` step after the merge, then rebuild.
- The per-code weight override and Notes field leaving the mapping form belong to row 153's polish rounds.

## Department Mapping layout, owner changes (2026-10-26)
Owner requests of 26 Oct 2026 after looking at round 2 (row 162); commits c21e158 and 76b2084 on `main`, frontend
styles and markup only, no API or rule change.

**Decisions and reasons**
1. Recommended From Cause Lists moves from the side column below the Counsel Codes list (changes design
   `portal-ui-polish-2` decision 42's layout, not its content): the side column squeezed both lists.
2. Each recommended code is one row where the box is at least 860 px wide: Code | entries and last seen |
   example case | Office and Map; a "Partly matches" line or an error takes a full-width line under it;
   narrower boxes keep the stacked entry. A card grid was tried first and the owner found it confusing.
3. The codes, keywords and watchlist tables and the recommended list each scroll inside a box of at most
   min(60vh, 560px), a keyboard-reachable labelled region, so a long list never stretches the page.
4. The add rows' narrow column (Code, CNR, Kind) is 220 px, not 180 px: a field's own minimum width is 200 px,
   so the box used to spill into the gap before Office.

## Case numbers on the court's code (2026-10-27)
Row 157 `case-ref-court-prefix`; design `docs/design/case-ref-court-prefix.md`; migration 0028.

**Built**
- DB_STANDARD v1.3 and `schema.md`: a system-made case number is `ASLMS/<court code>/CASE/<year>/<number>`, for example
  `ASLMS/GHC/CASE/2026/054584`. The one-time renumbering is the only exception to "never changed".
- Migration 0028: `courts.ref_code` (`GHC` on all four Gauhati High Court establishments), CHECK
  `ck_courts_ref_code_format`, exclusion `ex_courts_ref_code_one_court` (one code per court of record, through
  `btree_gist`), CHECK `ck_cases_ref_no_court` against new `GOA` case numbers. Existing cases moved from
  `ASLMS/GOA/CASE/` to `ASLMS/GHC/CASE/` keeping year and number, with `updated_at` kept (trigger disabled for the
  step) and search vectors recomputed. The `CASE` counters moved to `GHC` (the greater of the counter and the highest
  number held). One summary audit row `case.ref_renumbered`. The downgrade is reversible and refuses when a case
  number carries a court code other than `GHC`.
- `services/refno.py` numbers on the court; every creation path, department discovery included, goes through
  `get_or_create_case` and is refused when the court has no code. The bench sync gives a new Gauhati High Court
  establishment `GHC` and skips one it cannot map. An office code equal to a court code is refused.
- Old `GOA` case numbers resolve by rule in `resolve_case_ref` and in the case filters, the audit and alert `case=`
  filters and the CLI `--case` options; this does not widen visibility. The timeline shows the current number for a
  stored payload. The portal replaces an old case number in the address with the new one.

**Decisions and reasons**
1. The prefix names the court because not every case is a Government of Assam matter. The Supreme Court's code will be
   `SCI`, never `SC`, which means Standing Counsel in cause lists.
2. Year and number are kept, so a person can still match a number to the old one by eye.
3. Discovery cases are numbered on the court like all others; this supersedes `department-discovery` decision 8
   (`ASLMS/EDU/CASE/...`).
4. Events, audit rows and job results keep the numbers of their time (append-only history). Notes, documents,
   tickets, transfers, next dates and alerts are unchanged and keep their office codes.
5. The migration stops, changing nothing, when the rule cannot map every case (a department-prefixed case, a case
   on another court, an office named `GHC`, an existing `GHC` counter); the tests cover each stop.

**Deviations**
- The design said "the next free number (0027 or later)"; 0026 and 0027 were taken, so it is 0028.
- The extension `btree_gist` is created by the migration; it is recorded under Extensions in `schema.md`.

**Left for later**
- Apply 0028 with the `migrate` step after the merge, then `docker compose build`.
- Codes for the Supreme Court (`SCI`) and district courts are set when those courts are added.

## Office head picker (2026-10-27)

Backlog row 176 `office-head-picker`; design `docs/design/office-head-picker.md` (approved by the owner, 26 Oct 2026).

**What was built**
- Migration 0029: `users.office_id` and `users.role` nullable, kept together by CHECK `ck_users_placed`. NULL means the login has never held an office; the first membership becomes primary and writes the mirror. The downgrade refuses, naming the count, while such a login exists.
- `HeadIn` takes `user_id` or `email` (exactly one) with `designation` / `designation_id`; `full_name`, `password` and `mobile` answer 422. `offices.resolve_head` checks the person before anything is written and fills the designation text from its id. No login is created from the office forms.
- `POST /admin/users` with `office_code` and `role` both null creates a login with no office (Super Administrator only, 403 `super_admin_only`). `GET /admin/users` lists such logins by default for a State-wide caller and has a `no_office` filter. `UserOut.office`, `UserOut.role` and `UserFunctionsOut.role` are nullable.
- Portal: kit `UserPicker` (combobox over `GET /admin/users?q=&limit=20`), the Head of the Department section on New Office and Reactivate, the head-change request on the same picker, the No Office Yet tick, badge, filter and empty states, and a dashboard card for a login with no office.
- CLI: `aslms users create --no-office`; `aslms offices create --head-email` names an existing login only.
- Tests: `test_office_head_picker.py`, `test_cli_office_head_picker.py`, `test_migration_0029.py`, `userPicker.test.tsx`, `officeHeadPicker.test.tsx`, and six uicheck states.

**Decisions and reasons**
1. The owner chose "create the user first": the head is picked from existing logins, so one person can head several departments. Keeping new-login fields beside the picker was rejected.
2. The head stays required; "Name the Head Later" and `login_no_office` are withdrawn. A login with no office or no active office may be named head.
3. Only the Super Administrator creates a login with no office, because such a login sits outside every department's scope and only the Super Administrator creates departments.
4. NULL mirror columns with a migration, rather than placeholder values, so no office or type is recorded that the person never held.
5. No new endpoint and no new audit action; the existing `user.create`, `membership.added`, `ticket.approved` and `office.create` / `office.reactivate` rows cover it.
6. A login with no office signs in, changes its password and confirms its profile like an exited login, but holds no function and sees nothing.
7. The designation is a dropdown of the State-wide designations, optional on the server for the CLI.

**Deviations** (also in the design note's Deviations): the new tests sit in new files rather than the files the note listed; the service also refuses the retired fields (400 `bad_field`); the ticket form's greyed reasons follow decision 9, not decision 2's generic text; a Cancel button was added to New Office; `?return=` follows only portal paths; options carry an `aria-label`; the CLI refuses `--no-office` with `--designation`.

**Left for later**
- Add Admin and Swap Admin dialogs on `UserPicker` (new backlog row 184, `office-head-picker-admin-swap`).
- Apply 0029 with the `migrate` step after the merge, then `docker compose build`.

## Assign wording in place of Allot (2026-10-27)

Backlog row 178 `claim-assign-wording`; design `docs/design/claim-assign-wording.md` (approved by the owner, 26 Oct 2026, "Keep it, make it clear"); migration 0030.

**What was built**
- Portal: "Assign Now (Optional)" with one explanatory line and the fields "Responsible Unit" (empty choice "Whole Department") and "Dealing Officer" (empty choice "No Dealing Officer Yet") on one row in the case claim modal and the inbox Claim dialog (no fieldset); the "Assign This Case" dialog; the ownership card line with labelled parts; Department Cases column "Responsible Unit · Dealing Officer", "Not Assigned" and the matching filters; dashboard, inbox, exit-dialog and error texts.
- Server texts: alert and e-mail ("Case assigned: ..."), the custody reason label "Assigned", the `cases.allot` function label "Assign Cases" and two more function descriptions, report grouping labels, and the error messages in `ownership.py` and `memberships.py`.
- Migration 0030 (reference data only): relabels the `allotted` event type and the `dept_officer` description, each only while it still holds the seeded text; reversible under the same condition; no audit row. `seed.py` carries the new texts for fresh databases.
- Guards: an "allot" rule in `wording.test.ts` and `test_wording_guard.py`, with no allow-list.
- Tests: `test_migration_0030_assign_labels.py`, `test_assign_alert_text.py`, additions to `test_api_workflow.py`, `test_reports.py`, `test_alerts_generate.py`, the vitest claim, inbox, dialogs, case and wording tests, and two uicheck states.

**Decisions and reasons**
1. The portal says "Assign"; codes, API paths, fields, event types and audit actions keep "allot". A rename would break the API and audit history for a wording change.
2. The section explains itself and points to Send Case for passing a case on for an action, using the portal's own words.
3. Rows already written (alerts, audit) keep their stored text; they are records.
4. Wording only: no rule, visibility or API change; the plan's "cases allotted to them" is deviated from in words, not in meaning.

**Deviations** (also in the design note)
- The note asked for no migration beyond the two labels; its number is 0030, because 0029 went to `office-head-picker`.
- Two more function descriptions and the seed's `EVENT_TYPE_LABELS` were reworded because the guard covers them.
- The backend guard strips dotted function codes (`cases.allot`) inside a sentence before applying the rule.
- The Assign dialog carries the claim dialogs' hints; "Responsible unit" and "Dealing officer" on the card are in `SENTENCE_EXCEPTIONS`.
- The uicheck Assign state opens from More Actions, present at all three widths.

**Left for later**
- Apply 0030 with the `migrate` step after the merge, then `init` (seed) and `docker compose build`.
- The owner's browser check in the design note's Verification.

## Office head picker follow-ups (2026-10-27)
Backlog row 185 `office-head-picker-followups`; design `docs/design/office-head-picker-followups.md` (approved by the owner, 27 Oct 2026, as designed). The four advisories of the row 176 review. Frontend and tests only; no migration, no API or schema change.

**What was built**
- New Office: the kept form is restored only when the address carries `?draft=1` (the link to New User and its Back and Cancel return use it); without the marker any stored draft is cleared and the form starts from the address. An explicit `?parent=` always wins over the draft. New User opened from an office form has a secondary Cancel that returns to the form.
- `usersStateWide(me)` in `frontend/src/lib/can.ts` mirrors the server rule (Super Administrator or `cases.view_all`, as `access.user_scope_roots`); `Tickets.tsx` uses it in place of the wider `stateWideUsers`, so a State-office `users.view` holder without `cases.view_all` no longer gets a failing picker and keeps "Someone From Another Office".
- User Picker and Office Picker: an error state ("could not be loaded") with Try Again for network and 5xx failures, in place of "No person matches"; a 4xx shows the message with no Try Again.
- `?reactivate=1` opens Reactivate only when the office is inactive, Department-tier and the caller holds `offices.manage`; otherwise the address is cleaned and no dialog opens.
- Tests: a backend test pinning the State-wide user-list rule for a State-office reader without `cases.view_all` (`test_api_users_list.py`), vitest additions (`officeHeadPicker`, `userPicker`, `officePicker`, `can`), and a new uicheck state `/admin/offices/new (User Picker search failed)`.

**Decisions and reasons**
1. A marker in the address, not an expiry time, decides whether a draft is restored: an expiry still shows a stale draft inside the window and hides a fresh one after it.
2. The screen mirrors the server's rule in one helper rather than adding a `/me` field; display only, the server still decides.
3. Failed searches are told apart from empty ones; retrying is offered only where it can help (not for 4xx).

**Deviations** (also in the design note)
- Cancel on New User sits in the action row beside whichever primary is shown, alone before the e-mail check.
- The Office Picker follows the 4xx rule too (no Try Again on 4xx).
- A small `.retry` class in `officePicker.module.css`; `PickerRetry` and `retryable` live in `OfficePicker.tsx` and are imported by the User Picker.
- The address is cleaned only when it carried `?reactivate=1` or `?head=`.
- The uicheck fixtures answer an inactive Department-tier office for `/admin/offices/<code>`.
- Two extra tests (empty form under `?draft=1` with nothing stored; Office Picker 4xx).

**Left for later**
- The owner's browser check in the design note's Verification. `docker compose build` after the merge.

## Data Collection redesign, round 1 of 4 (2026-10-27)
Backlog row 172 `data-collection-redesign`; design `docs/design/data-collection-redesign.md` (approved by the owner, reopened 26 Oct 2026 for four tabs: Overview, Collect Now, Automatic Collection, Problems and Fixes). Round 1 of four; no migration, so `docs/schema/schema.md` is unchanged. The build was interrupted once and resumed from a checkpoint commit.

**What was built**
- Backend reads, all behind the load reader and none calling NAPIX: `GET /admin/data-load/overview` (collection state and position, cause-list days, cases and orders held, what is left in every queue lane, problem counts, two-date estimate), `GET /admin/data-load/pulse` (live figures: quota window, queue by kind and lane, fetching now, recent calls, request-lane work), `GET /admin/data-load/schedule` (daily schedule in plain words with last runs, daily updates of the last 7 days). `coverage` became `coverage_view` (months plus `earlier_orders`).
- Services: `data_load.overview`, `pulse`, `measure_all` (estimate rates), `coverage_view`; `schedules.PLAIN_SCHEDULE`, `NOT_DATA_COLLECTION` and `schedule_view`; `data_health.daily_cycle` gained `back` and `forward` (defaults unchanged).
- CLI: `aslms data-load status` prints the headline and the two estimate lines; `--json` keeps the old progress JSON.
- Function description of `admin.data_load` reworded by the seed (decision 33).
- Portal: four-tab Data Collection frame with the old addresses redirecting; Overview (four tiles with bars, honest counts, past-months collection, estimate in two dates, Month by Month with Not Reached Yet, a Problems line; live by visible-tab polling: pulse 5 s, overview 30 s, months 120 s); Automatic Collection (Load Control with Start, Pause and Resume dialogs, What Goes First, Court Allowance, schedule, Daily Updates, Search by Department Names with its empty state); Collect Now holding today's forms unchanged, One Case results in a `ScrollBox`; the State dashboard link. `LoadConsole.tsx` and `Discovery.tsx` removed.
- Portal-wide kit: no upper-case labels (`styles.test.ts` guard), `ProgressBar`, `ScrollBox`, table captions hidden unless the table has no visible heading of its own, motion on tokens; uicheck rules `gutter` and `doubled-heading` on every page.
- Tests: `test_data_collection_overview.py`, `test_data_load_status_lines.py`, `test_plain_schedule.py`, updated `test_data_load.py` and `test_api_data_load.py`; `collection.test.tsx`, `ui.test.tsx`, `styles.test.ts`, `tables.test.ts`, `routes.test.ts`; uicheck fixtures and self-test.

**Decisions and reasons** (design decisions 1, 2, 5-21 and 34-41)
1. Counts are honest across every lane (request, daily, load), not the load lane alone, so the headline matches the queue.
2. The estimate gives two dates (case details; every order PDF as well); with the collection paused only the details line has no date, and a line with nothing waiting reads "nothing left".
3. Live figures come from visible-tab polling and never count as activity for the session timeout.
4. The schedule's plain words live on the server, and a test requires them to equal the beat schedule exactly, at the times the words give.
5. Month states follow decision 19 (`done`, `failed_days`, `not_reached`, `in_progress`, `not_in_load`); default range is the load period's first month to the later of its last month and this month, at most 36 months.

**Deviations** (the design note's Deviations section lists all 19)
- Problems and Fixes does not exist until round 2, so the Problems line links to the queue's failed rows and `/data/duplicates`; cases without details and orders not available are plain text (`PROBLEM_LINKS`).
- `requests_active` counts request-lane rows until round 3 makes requests records.
- Health's connectivity check stays on Health until round 2; its re-fetch forms and Sync Masters moved to Collect Now.
- Upper case was also removed from `causelist.module.css` and `claim.module.css`, found by the new guard.
- The 3 px gutter (defect D1) was not reproduced against live data; fixed by reading and now measured by the `gutter` rule.
- Two existing tests that pinned "the default range is the load period" were updated.

**Left for later**
- Rounds 2, 3 and 4: rows 173 (Problems and Fixes), 174 (collection on demand), 177 (Update From the Court).
- The live gutter check: row 187. The owner's browser check at 375, 768 and 1280 px and the Compose uicheck run (integrator), then `docker compose build`.

## 2026-10-27 — Owner: a local Ollama model as the Case Assistant's production fallback; internal records of one case only after the officer switches them on in its Assistant tab; My Work questions from the sidebar
Backlog rows 188 (`assistant-ollama`, round 1) and 189 (`assistant-ollama-work`, round 2); design `docs/design/assistant-ollama.md`, approved by the owner on 27 Oct 2026 as designed. This entry records the owner's decisions; history above is not rewritten. It **varies** the line under "Superseded decisions" that says "AI: Ollama / local model and the in-portal knowledge repository are REMOVED": one local model, served by Ollama, is re-admitted behind the connector interface, for Case Assistant questions only. The knowledge repository stays removed.

**The owner's decisions, in four rounds (27 Oct 2026)**
1. *The engine.* SourceTrace stays the intended AI (plan §3.2 and §5.9; row 36), but it is not available yet. A local model served by Ollama is added as an alternative Case Assistant backend, **allowed in production** as the official fallback until SourceTrace arrives. No cloud LLM: the model runs on the ASLMS host or a server the Government controls, so no court text leaves Government infrastructure. Default model `qwen3.5:4b`, changeable by a setting; Ollama 0.40+. The owner's local test (RTX 4070 Laptop GPU, 8 GB; 3.7 GB on the GPU; `think: false`, `num_ctx` 16384, `temperature` 0) answered in 1.4–2.6 s after a first load of about 2 minutes, cited its numbered sources and refused to invent, with two slips (a "returnable" date called the listing date; one sentence misread). So answers keep their cited excerpts visible and citations are checked on the server.
2. *The data boundary.* Court information in every scope (court orders, the court filings row 14 allows, case details and hearings) for the cases in scope the asker may see. Internal records only from the case page's Assistant tab, only for that case: "internal notes about the case will only be accessed if the assistant is being used from the case assistant tab while working on the case. these details cannot be used when accessed from other parts. like suppose if i am working on case A, my assistant will work on the internal notes of case A but it will not access internal noting of other cases." Never drafts. Always limited to the asker's own sight under the case page's rules. The wider access applies to the Ollama mode only; SourceTrace keeps the plan's rule.
3. *The asker's own work.* Questions such as "Which of my cases has a pending action due this week?" are answered "from the assistant available from the sidebar and not the internal case assistant", from a fixed allow-list of work questions mapped to the existing screens' services, with no query written by the model (round 2).
4. *The final rule on internal records.* Default court information only, everywhere. On a case's Assistant tab only, the button "Include This Case's Internal Records" loads that one case's internal records into that conversation: recorded in the audit log, a banner, sources labelled internal, from that moment only; switching off starts a fresh conversation; the server refuses internal records for any conversation not switched on, any other case, and the sidebar and the other scopes; a keyword suggestion may offer the switch but the assistant never switches itself on; conversations switched on are visible only to the asker; the assistant informs and never acts. Two rounds: row 188 then row 189.

**Variations from the plan, flagged for the owner** (also rows in the software documentation's 13.2): plan "All AI through SourceTrace" — as built, Case Assistant answers may be written by a local model on Government servers until SourceTrace is connected, never a cloud model; plan "Notes and internal documents never sent to the AI" — unchanged for SourceTrace; the local model reads one case's internal records (never drafts) only after the officer presses Include This Case's Internal Records in that case's Assistant tab, recorded in the audit log, and only what the officer may open. CLAUDE.md's two rules were changed in the same item.

**Observed Ollama fields** (Verification 10): not observed by the build — no Ollama server was reachable from the build (and no test calls one). The client follows Ollama's published API documentation and the owner's test of `/api/chat`: `/api/version` `version`; `/api/tags` `models[].name|model|size|digest` (and `remote_host` / `remote_model` on cloud stubs, which are refused); `/api/ps` `models[].name|size|size_vram|expires_at`; `/api/chat` `message.content`, `message.tool_calls`, `done`, `done_reason`, `prompt_eval_count`, `eval_count` and the durations. The owner's live check (Verification 4, 5, 9 and 10) confirms them and records any difference here.

## Case Assistant answered by a local Ollama model, round 1 as built (2026-10-27)
Backlog row 188 `assistant-ollama` (branch `feature/assistant-ollama`, in review); design `docs/design/assistant-ollama.md`; the owner's decisions are in the entry above. Round 2 (row 189, My Work) is not built here.

**What was built**
- `ASSISTANT_MODE=ollama` beside `off` / `preview` / `sourcetrace`, allowed in production. The Ollama HTTP client is `backend/aslms/integration/ollama/client.py` (the only code that reaches Ollama), the connector and its context building are `services/assistant_ollama.py`, and the gathering of one case's internal records is `services/assistant_internal.py`. The service (`services/assistant.py`) and `assistant_preview.py` were extended (the preview's search became `search_passages`; its behaviour is unchanged).
- Migration 0032 (revises 0030; row 169's 0031 is on its own branch): the message mode CHECK admits `ollama`; `assistant_conversations.internal_included_at`, the CHECK `ck_assistant_conversations_internal_case` and a trigger that lets the value be set once and never cleared. No new table or grant.
- The switch "Include This Case's Internal Records" is a server-side state of one case-tab conversation, set once, audited as `assistant.internal_included` (ids only, no text), with no "off": a fresh court-only conversation is started instead. Internal records are read only when the mode is ollama, the stored scope is `case`, the switch is set, the records belong to that case and the asker passes the case page's rules at that moment; never drafts. A deterministic keyword check may suggest the switch; the assistant never switches itself on.
- Answers: citations are checked on the server (only supplied source numbers count; an answer with no valid marker is stored as `no_match`); cold start answers 503 `assistant_loading`, one slot 503 `assistant_busy`, an unreachable server 503 `assistant_unavailable`.
- Settings `ASSISTANT_OLLAMA_*` in `.env.example`; preflight `no_cloud_model` and `no_local_model` widened; a System health card; `aslms assistant` gained status, warm, include-internal and check; Compose `extra_hosts` and the optional `ollama` profile (`compose.ollama-gpu.yml` for a GPU); runbook section 20; the portal's local-model state, banner and switch; CLAUDE.md's two AI rules and the software documentation's variations rewritten in the same item.
- Tests: `backend/tests/db/test_assistant_ollama.py` (55 tests), `backend/tests/unit/test_assistant_ollama.py` (25), a `FakeOllama` transport in `backend/tests/fakes/ollama.py`, and portal tests in `assistant.test.tsx`. No test calls a real Ollama server.

**Decisions and reasons**: retrieval stays in ASLMS and the model only words an answer from numbered sources, because the owner's test showed small slips (a "returnable" date read as the listing date); the sources stay visible and the prompt has a fixed rule for dates. Visibility is enforced by calling the case page's own readers, not by copying them. The switch is a stored state, not a client-sent origin flag, which could be forged. SourceTrace's contract gained no field.

**Deviations from the design note** (design note, Deviations 1 to 18): the portal says "journey", not "file movement" (wording guard); new citation fields `visibility`, `internal` and `what`; `AssistantOpenOut.kind` gains `case_tab`; the Case Details read guard applies in every scope; `aslms assistant check` prints five counts in round 1; two existing guards were extended; the portal smoke ran on a private container (90 pages HTTP 200, 27 Oct 2026); the software documentation's `TOC_PAGES` was not checked against a rendered copy.

**Left for later**
- Ollama's response fields were not observed (no server was reachable from the build): the owner's live check, row 195, records them and confirms the Compose tag `ollama/ollama:0.40.0` and the pilot machine.
- Round 2, row 189 `assistant-ollama-work`: the My Work tab, its tests, and the `my_work` scope value.
- After the merge: `migrate` (0032; the integrator re-points `down_revision` if row 169's 0031 merges first), `docker compose build`.

## uicheck repair (row 197) (2026-10-28)
Backlog row 197 `uicheck-repair`, on `feature/uicheck-repair`. No design note: the coordinator's brief and the owner's decisions of 28 Oct 2026 below. Frontend and checks only. No migration, no API or schema change; `npm run gen:api` leaves no diff.

**Why the check was stale.** Since row 154 (`partial-code-match`, 26 Oct 2026) the uicheck image could not build. `UnmappedCodeOut.partial_matches` became required, the e2e fixture lacked it, and `npx tsc --noEmit` in `frontend/e2e/Dockerfile` failed. `docker compose --profile uicheck run --rm uicheck` then quietly reused the `aslms-uicheck` image of 25 Oct 2026, with its old spec, fixtures and `openapi.json`. The integrator's baseline (39 failed) therefore mixed stale expectations with real findings. Rows 157 to 188 had never been checked by a current image in Compose.

**What was fixed**
- The fixture: `partial_matches` on the unmapped codes, with a pair `partial_relation` can return (department `SC, SEBA` contained in the printed `SC, SEBA, SECONDARY EDUCATION AND MADRASSA BOARD, ASSAM`). The image builds again.
- Stale checks and fixtures:
  - the field-row checkbox self-tests now load at 1280 px, the width the check is given (at 375 px the test row wrapped);
  - the No Office Yet state presses More Filters only while it is closed (the Users page opens it when a filter inside is set);
  - the Assistant thread fixture gives citations the API's labels `S1`..`Sn` (a synthetic sentence filled the number badge).
- Portal defects:
  - Scoring's own-weight table labels its phone-card button line "Actions", as the other mapping tables do (it overflowed at 375 px);
  - the Keywords table's caption is hidden under its own heading (doubled heading);
  - "Try Again" in the User and Office Pickers and "Start a Court-Only Conversation" are the normal 36 px size (size rule for buttons standing alone on phones);
  - on the sign-in and first-sign-in frame, `main#main` is the form's half and the brand panel sits outside it like a banner (gutter rule). A vitest pins the landmarks.
- **The breadcrumb rule.** A crumb whose address has no page is plain text, never a link. `CRUMBS_WITHOUT_PAGE` in `frontend/src/lib/routes.ts` lists such levels (today only `/assistant/orders`). A test in `routes.test.ts` keeps it equal to the `src/app/(portal)` folders that have no `page.tsx`. The court-record view's "Orders" crumb used to link to a 404, and its prefetch kept the page from ever settling (the uicheck timeouts).

**Owner decisions (28 Oct 2026, "approve")**
1. Sideways scrolling is right for code. The kit `CodeBlock` carries `data-scroll-x`, the third allowed place after `Tabs` and `ReportView`, amending portal-ui-polish decision 21. Wrapping was rejected.
2. Text fields are exempt from the uicheck "clipped" rule, because a text field scrolls its own value: a `textarea`, or an `input` of type text, search, email, url, tel or password. Nothing else is exempt and no tolerance changes. Self-tests check that long values in such fields pass and that a cut-off `div` or `button` still fails.
3. "Try Again" in the pickers and "Start a Court-Only Conversation" stay at the normal size. This supersedes office-head-picker-followups decision 5 on size.

Row 151 (`uicheck-after-row-135`) is closed by this repair. Verification ran the full check against a `web` image built from the branch, on a private Docker network apart from the owner's stack.

**Left for later**
- After the merge: `docker compose build` and the owner's usual `up` for `web`, so the running portal carries these fixes. The running stack was not touched.


## Next hearing highlight (2026-10-27)
Backlog row 190 `next-hearing-highlight`; design `docs/design/next-hearing-highlight.md` (approved by the owner, 27 Oct 2026, checks 1 to 3 accepted). Frontend only; no API change, no migration.

**What was built**
- One kit badge `HearingDate` and the IST band helper `hearingBand`. Bands: Today and Tomorrow strong red; 2 to 7 days soft amber "In n Days"; later plain date; Date Passed; No Date Yet; Disposed. A pending suggested date from an order is outlined with "Suggested". Two sizes; the text wraps and is never truncated; `<time dateTime>`; an impossible calendar day reads No Date Yet (`isCalendarDay`). Meaning is always in words, never colour alone.
- Used on the case header, the rail, the Overview next-date card, the case details modal, the Next Hearing column of Working On, Claimed by Me, Disposed, Department Cases, Recommended and Pool, Search (row and side panel), and the dashboard's upcoming hearings and Department and State hearing tables.
- The four old date helpers were retired. New token `--on-red` with contrast tests. uicheck states written at 375, 768 and 1280 px (run by the integrator).
- Commits: a8a55d9, 2cba036, 8e2747e, 5ed392d, c62fc26, 183a11f (tester), c185ffa (impossible-day fix), 5c47969 (review advisories). Tests: vitest 82 files, 1682 passed; eslint and tsc clean; backend guard suites 99 passed.

**Decisions and reasons**
1. One component and one band helper so every screen gives the same word and colour for the same day; bands are computed on the IST day.
2. Words plus colour, so the meaning does not depend on colour.
3. A suggested date is outlined and labelled, never drawn as firm, matching the next-dates rule that a person confirms it.

**Deviations** (the design note's Deviations section lists all 7)
- Court and item line hidden for a disposed case (a date held for a disposed case is stale).
- With the date hidden, the later band reads its countdown rather than nothing.
- The " · " separator is its own `aria-hidden` part.
- More message keys retired than the design listed: `rail.noNextHearing`, `case.nextAt`, `claim.nextAt`, `inbox.nextHearing`.
- Fixtures compute the IST day with a local `istDayPlus`.
- The uicheck fixture of unmapped codes lacked `partial_matches` (row 154); fixed in its own commit, 8e2747e.
- Small badge uses `--t-sm`, medium `--t-md`.
- No dark theme exists, so the design's dark-mode wording became tokens only; "within 48 hours" is drawn as Today and Tomorrow.

**Review**: may merge, nothing blocking. Advisory 2 (the medium badge wraps on phones) and advisory 3 (the Suggested separator `aria-hidden`) were fixed in 5c47969. Advisory 1 stays with the integrator: run the FULL Compose uicheck, because the sample case fixture changed for every case-page state.

**Left for later**
- Dark theme not built (owner check 1).
- The header shows only the court date, and other screens are unchanged (owner check 3).
- The owner's browser check at 375, 768 and 1280 px, and `docker compose build` after merge.
## Session timeout (2026-10-27)
Backlog row 169 `session-timeout`; design `docs/design/session-timeout.md` (approved by the owner 26 Oct 2026). Migration 0031 (`0031_session_timeout`, revising 0030; merge migration 0033 joins 0031 and 0032 into one head because 0032 was applied first). Reading inside the PDF viewer not counting as activity and unsaved text not being kept were accepted by the owner.

**Built**
- Server-side sessions: table `user_sessions` (one row per e-mailed-code sign-in; `refresh_tokens.session_id` added). Idle limit 30 minutes and hard limit 12 hours, both checked on every authenticated request and on every refresh; the answers are 401 `session_idle` and 401 `session_limit`. `POST /me/activity` is the activity ping and answers `max_hours`; token answers carry `session_expires_in`.
- A 5-minute `sessions-sweep` beat job and `aslms sessions sweep [--dry-run]` end lapsed sessions at their true deadline. Every session end writes one audit row (`auth.signed_out_idle`, `auth.session_limit`, logout, replaced and so on).
- Settings `SESSION_IDLE_MINUTES`, `SESSION_WARNING_SECONDS`, `SESSION_MAX_HOURS` (`.env.example`, runbook section 15). `ASLMS_REFRESH_TOKEN_DAYS` is retired.
- Web relay: cookie lifetimes end with the session. Portal session watch: one clock and store shared across tabs, the 2-minute "Are You Still There?" warning with Stay Signed In, the limit notice, the sign-in banner; a browser deadline that only clears cookies. uicheck states written (the integrator runs them).

**Decisions**
- The server is the only authority on when a session lapsed; the browser deadline never calls the API logout, so the true end is recorded as `idle` or `limit` and not as the person's logout.
- The 14-day sliding refresh life of earlier decisions is superseded: a refresh token now ends with its session, at most 12 hours after sign-in.
- Background polling does not count as activity; clicks, typing, scrolling and navigation do.

**Deviations** (fifteen, all in the design note's Deviations): migration number 0031 not 0028, joined to 0032 by merge migration 0033 (1); a sign-in sweeps the device's lapsed sessions first (3); the earlier deadline names the end (4); logout also ends the access token's session (5); the browser's deadline does not log out at the API (12); and ten smaller ones. Side effect of 12: signing in again on the same browser within about the last minute after a browser idle sign-out records the old session as `replaced`, not `idle`, because it had not yet lapsed on the server. Accepted.

**Tests and review**: pytest 2568 passed, 3 skipped; ruff, eslint and tsc clean; vitest 1627 passed; 15 edge tests by the tester. Review round 1: one blocking finding (an idle or limit sign-out recorded as the person's logout) and four advisories, all fixed (deviations 12 to 15). Re-review: may merge; advisory A1 is deviation 12's side effect above (accepted), advisory A2 added as a line to the owner's Verification step 3.5 (a cookie replay can still work for about a minute after a browser idle sign-out). A flaky custody test seen in one run was fixed separately on main (f1c1427).

**Left for later / owner steps**
- After the merge: apply 0031 and the merge 0033 with the `migrate` step, then `docker compose build`. Everyone signs in once after the deploy (existing refresh tokens have no session).
- The owner's browser check in the design note's Verification (with `SESSION_IDLE_MINUTES=3`, `SESSION_WARNING_SECONDS=60` for the run); the integrator runs uicheck.

## 2026-10-28 — Designs approved: Case Assistant polish (row 198) and next hearing direct from the latest order (row 199)

Backlog rows 198 `assistant-polish` and 199 `next-date-direct`; designs `docs/design/assistant-polish.md` and `docs/design/next-date-direct.md`, approved by the owner on 28 Oct 2026 ("approve"). History above is not rewritten.

- **Row 198** as designed, with every owner check at its default: the collapsed "Sources (n)" button kept; quick facts count toward the hourly question limit; before row 199 the quick-fact next date also shows an officer-entered date labelled "entered in ASLMS" (never sent to the model); the bench and the order-read next date added to the model's Case Details; repeat threshold 0.50; earlier answers not sent to the model (`ASSISTANT_OLLAMA_HISTORY_ANSWERS=none`); preview answers keep their passages; Enter sends on phones too; the plan variation accepted (quick facts are answered from the court record, not written by the AI; recorded in the software documentation's variations table).
- **Row 199** as designed, with owner checks A–G and I–K as proposed and **H decided by the owner**: "dont give the provision for entering a date if a date has passed because that would defeat the purpose of alerts. court dates should be trated as ultimatums." A passed court-given date stays the case's next hearing as Date Passed and nobody may enter over it; entering is allowed only where the court gave no date at all. Earlier owner rules of the same day folded into the design: court-given dates (court record or latest order, specific dates and counted periods) cannot be edited by any user; the misread path is two grantable functions, Report Wrong Next Date and Correct Misread Next Date. This **supersedes** the next-date rules listed in the design's Context (the 26 Sep 2026 log entry on periods, the owner decisions of 17 Oct 2026, and the named decisions of `next-date-extraction`, `portal-next-dates`, `next-hearing-highlight` and `alerts-notifications`).
- Order of work: row 198 then row 199, straight after row 175 (owner, 28 Oct 2026).

## List search and sort, round 1 (2026-10-28)
Backlog row 175 `list-search`; design `docs/design/list-search.md` (approved by the owner). No migration, so `docs/schema/schema.md` is unchanged. Round 1 of 4; rounds 2 to 4 are rows 179 (case-list sorting), 180 (Administration and other pages) and 181 (case page tabs).

**Built**
- Backend: shared list `q` (`services/list_search.py`: 2 to 100 characters, words, literal wildcards, five date forms) and allow-listed sort (`services/list_sort.py`: `SortSpec`, 400 `bad_sort` naming the allowed keys, blanks last, id tie-breaker in the same direction, case numbers by type, number, then year).
- `GET /admin/counsel-codes/unmapped/page`: every unmapped code with keyset paging that carries the sort (entries, code, last seen), a compact-code search, total and matched; the old endpoint is unchanged. `total_all` on `GET /admin/counsel-codes`; `q`, `sort` and `dir` on the discovery terms and a term's cases.
- Every mapping save commits and starts the rescore at once, one rescore at a time with one follow-up after a change during a run.
- Kit: `ListToolbar`, `ListSearch` (clear button, Escape, Enter, spinner), `ListCount`, `NoMatches`, `ListSort`, `OrderLine`; `DataTable` sortable headers (arrow, `aria-sort`, three-click cycle, live region, phone Sort By); `lib/sort.ts`, `lib/listSearch.ts`, `useDebounced`, `useListState`.
- Screens: Recommended From Cause Lists reads every code in pages of 100 inside its `ScrollBox` with search, Sort By and "1,066 codes not mapped"; Counsel Codes, Keywords, Watchlist and Rules with Their Own Weight search and sort in the browser; Court Search names and cases on the server; the Case inbox views show Search Words on the first row; filter-form lists say "No cases match these filters." with Clear All, which keeps the sort. uicheck states and 1,066 synthetic codes in the fixtures.

**Decisions**
- Server `q` and `sort` for paged lists, the browser only for lists held whole; neither widens visibility.
- A mapping save says "Recommendations will update in a few minutes." because the rescore runs in the background.

**Deviations** (eleven, all in the design note's Deviations): `count_counsel_codes` for `total_all` (1); Names Searched filtered and sorted in Python because a term's departments are derived live (2); `case_no_exprs` through a correlated subquery, with unnumbered cases last (3); one rescore at a time by `pg_advisory_xact_lock` plus a running-row check (4); `rescore_dispatched` on save answers (5); Alerts and Next Dates keep their own empty wording (6); `ListCount` singular noun (7); browser-sorted Mapping lists name their default "Office Order" (8); Court Search suggestions unfiltered (9); `ScrollBox` border padding (10); test locations (11).

**Left for later**
- Rounds 2 to 4 (rows 179 to 181). After the merge: `docker compose build`; the integrator runs the Compose uicheck.
- Review advisories (rescore cut-off on `now()`, unvalidated `q` on `GET /admin/counsel-codes`, the unmapped-codes cache after a deactivation) are row 201.

**At merge (28 Oct 2026)**: the screen check found three phone faults on `/admin/mapping/codes`, fixed before the merge: "Show 100 More" and the kit's `NoMatches` "Clear Search" now use the normal button size, and the phone `ListToolbar` no longer wraps (a wrapping column sized every line to the sort row's minimum, so the search box ran past the card once a sort was chosen). Screen check 446 passed, 0 findings.

## 2026-10-28 — Operations on 28 Oct: four cause-list days, the 70 cases without details, the switch lost by a screen check, documents brought up to date (owner, on `main`)

- **Four cause-list days never asked for.** 2, 3, 4 and 5 Oct 2026 had never been queued: the backdated load period ended on 1 Oct and the daily cycle began on 6 Oct, and nothing looks for days between them. Queued with `aslms data-load start --from 2026-10-02 --to 2026-10-05` and fetched; cause lists are 666 of 666 days, 0 failed. The permanent fix (a nightly sweep queuing days nobody asked for, "Days Not Asked For" on the Overview, and a check that the daily cycle catches up after an outage) is backlog row 200 (owner: "yes add it").
- **The 70 cases without details stay as they are** (owner: "dont want the row"). 68 have a CNR that the court's CNR lookup answers with no dossier (`court_search.py` raises `NapixNotFound` when the answer has no `cino`; the dossier item is skipped after one attempt), all filed 2007–2019; 2 are interlocutory applications with no CNR (I.A.(Crl.)/195/2025 and I.A.(Crl.)/487/2026). No backlog row.
- **The court-data switch lost from 03:21 to 07:19.** A Compose `uicheck` run recreated the api through `depends_on` without `NAPIX_ENABLED=true`; court searches from the portal would have been refused for those four hours. Restored with the switch; since then the screen check runs on a private network against temporary images and never through Compose on the shared stack (runbook section 16).
- **Documents brought up to date** (owner: "go ahead"): `CLAUDE.md` Current focus (rows 169, 175, 188, 190 and 197 merged and live; migrations through 0033 applied), `ASLMS_Process_Workflows.md` (the rows since 25 Oct), `schema.md` (merge migration 0033), the runbook (merge migrations; the screen-check rule), Software Documentation 1.2 and Hosting Guide 1.1. From row 198 on, each cycle updates the two Word guides and the process workflows document with its own change.

## Case Assistant polish (2026-10-28)
Backlog row 198 `assistant-polish`; design `docs/design/assistant-polish.md` (approved by the owner on 28 Oct 2026). No migration; the `assistant_messages` paragraph of `docs/schema/schema.md` was corrected to what is now stored.

**Built**
- Backend: `services/assistant_facts.py` answers six quick facts (next hearing, parties, advocates, status, last order date, bench) from the case's court record with no model, recognised only as whole-question English patterns on the case tab's This case scope, cited to the case's Case Details as `S1`, stored with connector `facts` and `model_info.engine = case_record`. Prompt version 2 for the local model. Earlier answers are no longer sent (`ASSISTANT_OLLAMA_HISTORY_ANSWERS`, default `none`; `short` and `full` kept for comparison; `ASSISTANT_OLLAMA_HISTORY_TURNS` counts earlier questions); a no-match answer is never sent back as history. The model's Case Details gain the coram and the next date read from the latest order. Each model answer records `history_answers` and `overlap_prev` (word 4-gram containment in the previous answer) in `model_info` and on the audit row. `aslms assistant repeat-check` (stored conversations, or a live fixed set of 8 questions; PASS under 0.50; refused in prod) and `aslms assistant ask` shows quick facts.
- Portal: Enter sends and Shift+Enter makes a new line; answers show no source list, each `S#` marker is a button opening the source in a dialog, with a "Sources (n)" button for the full list (answers without markers keep their list); Copy to Note keeps its references in step with the markers (row 188 review advisory 1); quick facts are marked "From the Case Record".
- Documents: `docs/operations.md` (earlier answers, repeat check, quick facts), `docs/ASLMS_Process_Workflows.md` section 4.9, `docs/ASLMS_Software_Documentation.docx` 1.3 (variation recorded), `.env.example`.

**Decisions and reasons**
- The repetition was measured on the owner's stored conversation (0.90 overlap on one follow-up answer) before the fix; it came from the model seeing its own earlier answer plus nearly the same sources and temperature 0. Hence questions-only history, a stronger prompt and a measurable check instead of a repeat penalty.
- Quick facts are stated from the record, not written by the AI: a wrong or long model answer on a fact the record holds was the owner's complaint. **Deviation from plan section 5.9**, recorded in the software documentation's variations table.
- Owner checks at their defaults: quick facts count toward the hourly limit; the quick-fact next date states an officer-entered date as "entered in ASLMS" until row 199 (never sent to the model); Enter also sends on phones.

**Deviations** (twelve, in the design note's Deviations): wording for passed and missing next dates (1); parties line counts in words (2); dialog words for note and file movement sources (3); button size and where "Sources (n)" shows (4, 5); `short` history format (6); `overlap_prev` only on model-written answers (7); `repeat-check` rules (8); a failing quick fact is stored as a failed answer (9); names (10); tests (11); hosting guide not regenerated (12).

**Left for later / owner steps**
- Deploy: no migration; `docker compose build` and restart with the court-data switch carried. The owner's live check in the design note's Verification (Enter, no repeats on follow-ups, crisp quick facts, source dialog, Copy to Note, 375 px dialog); run `aslms assistant repeat-check` on a real case.
- The hosting guide's environment table (Annexure B) takes the `ASSISTANT_OLLAMA_HISTORY_ANSWERS` row at its next revision.
- Row 199 `next-date-direct` follows and changes the quick-fact next date rule.

## Next hearing shown directly from the latest court order (2026-10-28)
Backlog row 199 `next-date-direct`; design `docs/design/next-date-direct.md` (approved by the owner on 28 Oct 2026). Migration 0034; `docs/schema/schema.md` carries the as-built `cases` and `next_dates` paragraphs. This changes the rule of row 26 `next-date-extraction` (a reading was firm only when the court's own date agreed; periods were always confirmed).

**Built**
- Migration `0034_next_date_direct`: six derived columns on `cases` (`next_hearing_on`, `next_hearing_basis`, `next_hearing_next_date_id`, `next_hearing_differs_on`, `next_hearing_differs_id`, `next_hearing_set_at`) with three CHECKs, an index and two partial indexes; reference data: event type `next_date_differs`, alert kind `next_date_reported`, functions `next_dates.report_wrong` and `next_dates.correct` (55 `ref_permission` rows, 53 active); `next_dates.review` relabelled "Enter Next Dates".
- `services/next_hearing.py`: the case's one next hearing, computed in one function and stored by `refresh` (the only writer): the court's record, else the latest order's reading, else the court's last date as Date Passed, else a date entered by hand, else none. Basis `court`, `order`, `around`, `confirmed` or `manual`. Every list, filter, sort, calendar, alert, the dashboard, the Case Assistant's quick fact and the court-record view read it; `CaseSummaryOut.next_hearing_date` is removed in favour of `next_hearing`.
- `services/next_dates.py`: a reading of the case's current order dated today or later is written `not_needed` and shown directly, around for periods, qualified dates and returnable dates. The review queue is enter-only (unclear orders and orders giving no date). A court-given date cannot be edited by anyone (409 `court_date_fixed`); an open manual date is superseded and audited when the court gives one.
- The discrepancy flag: the court's date wins; an exact order reading that differs is flagged (`next_date_differs` event, "Order Differs", the `next_differs` filter and a dashboard count). An around reading never raises it.
- Two grantable functions: `next_dates.report_wrong` (department head, department admin, department officer, directorate user) and `next_dates.correct` (Super Administrator). `POST /next-dates/{id}/report`, `/correct` and `/keep`; the only path that changes a reading taken from an order. The court's record never changes.
- Calendar and alerts: order readings drive My Calendar and `hearing_due` without confirmation, with "around" wording for periods; `listed_tomorrow` stays a cause-list alert.
- `aslms next-dates direct` (dry run, `--apply`) retires the old pending suggestions and writes one `next_dates.direct_apply` audit row; `aslms next-dates hearing-refresh` (`--all`, `--case`, `--dry-run`); the 5-minute `next_dates_read` job does rollovers and the backfill.
- Portal: the one `HearingDate` badge gains Around and the discrepancy words on every screen; the Next Dates to Enter list and dialogs; Report Wrong Next Date and Correct dialogs; the `?nd=correct` link from the alert.

**Decisions and reasons (owner's answers, 28 Oct 2026)**
- Directly shown, not suggested: the owner said the court's directions must be visible from the latest order and only missing or unclear ones go to a person. A period is shown as an approximate date with its words.
- The court's record wins and the difference is flagged (owner). Court dates are ultimatums (owner): a passed court-given date stays as Date Passed and entering a replacement is refused.
- Stored on `cases` in derived columns, not computed per list and not over `cases.next_hearing_date`, which stays the court's verbatim value ("every NAPIX field is kept").
- Qualified and returnable dates shown as around and `none` orders joining the enter queue are owner checks A to C of the design note, reversible.

**Deviations** (the design note's Deviations, sixteen): the Super Administrator meets 403 before 409 (1); the shortened function description (2); `next_hearing_set_at` also moves `updated_at` (3); rollover rules (4); a dated reading also closes older dates (5); `none` raises its event only on a claimed case (6); the dashboard `confirm_next_date` item lists enter items (7); the local model is never given a manual date (8); a never-computed case is computed on read (9); and the review findings: rows the caller cannot open show only the court's tiers (15) and a later report takes a numbered alert key (16).

**Left for later / owner steps**
- Deploy: `migrate` (0034), `init` (seed), `docker compose build`; then `aslms next-dates direct` (dry run, then `--apply`) and `aslms next-dates hearing-refresh --all`. The owner's live checks are in the design note's Verification.
- Owner checks A to K of the design note stay open until the owner's browser check.
- The hosting guide was not regenerated (no environment change). Software Documentation 1.4 records the change.

## Data Collection redesign, round 2 of 4: Problems and Fixes and Court Calls (2026-10-29)
Backlog row 173 `data-collection-redesign-tabs`; design `docs/design/data-collection-redesign-tabs.md`, a pointer to decisions 2 to 4 and 42 to 46 of `docs/design/data-collection-redesign.md` (approved by the owner on 26 Oct 2026). No migration; no schema change, so `docs/schema/schema.md` is unchanged.

**Built**
- `GET /admin/data-load/gaps` (`kind=cases|orders`, `limit` 1-200, `offset`): the cases held without details with the state of their dossier row, or the orders whose PDF is not available or failed, with counts by state and the documents without searchable text. Read only, never calls NAPIX, 503 `search_timeout` on a slow query. Tests in `backend/tests/db/test_data_collection_gaps.py`.
- Portal: the Problems and Fixes tab (Court Connection, Failed Fetches with Retry and Retry All, Possible Duplicates now "To Confirm", Data Gaps with Collect These and Try Again); the Court Calls section on System Health (recent resets, e-mail, the call log); the old Health, Queue and Calls and Duplicates tabs removed, their addresses redirecting; links `/data/problems#failed`, `#duplicates`, `#gaps`.

**Decisions and reasons**
- Additive `counts` on the gaps answer, because a page of 50 cannot give the count with its split that decision 45 shows.
- Readers holding only `admin.data_load` cannot read `/admin/napix/*`; no guard was widened, so they see the last court call from the pulse and a summary by kind instead of failed items.
- Collect These reuses `POST /admin/data-load/fetch-details` until the Several Cases request arrives in row 174, which repoints it.

**Deviations** (nine, in the design note's "Deviations, round 2"): `counts` on the gaps answer; Collect These sends at most 50 listed cases; the readers-only fallback; Failed Fetches summary from Overview `waiting_work`; "To Confirm"; anchors and the old query string not read; the data-health report's link now opens Overview; Court Calls layout and wording; unused `T.data` strings left for a cleanup.

**Verification**: browser screen check on a private network (run `20261029-0847`, 147 routes and states, 350 screenshots, 0 findings), recorded in the design note; the shared stack was not touched.

**Left for later**
- Row 174 (manual requests at once), row 177, and the advisories of row 191 (which also touch these screens' links).
- Pruning the unused `T.data` strings.
- Deploy: no migration; `docker compose build` and restart with the court-data switch carried.
- No hosting-guide or software-documentation regeneration: no environment variable, command or deploy step changed.

## 2026-10-29 — Next.js security upgrade added and approved (row 205, owner)

Row 173's build printed Next.js's vulnerability notice. `npm audit --omit=dev` reports one critical finding on `next` 16.4.0: GHSA-2464-fhr4-w9xw (image optimiser with SVG, through `sharp` on glibc), GHSA-673q-mjm6-r5xr (`use cache`) and GHSA-p3m5-59mp-jv5r (Server Actions), all fixed from 16.4.1. Read against the portal: `sharp` 0.35.5 already in the lock file, the `web` image on Alpine, no `use cache`, no Server Action, so none is exploitable today. The owner approved upgrading to 16.4.3 as row 205 `nextjs-security-upgrade`, built straight after row 174; frontend only, no migration. Design `docs/design/nextjs-security-upgrade.md`.

## 2026-10-29 — The Case Inbox in four tabs (row 206) approved; Close Case (row 207) added (owner)

The owner found the six Case Inbox tabs confusing and approved four, each answering one question: With Me (files with me now, whatever the court status, most urgent first, the count on the tab and the side-menu pill), My Cases (every case I am connected to with a badge saying why: Assigned to Me, Claimed by Me, With Me), Sent by Me (files I sent that are still out, Show Earlier for the history; a send on a case the sender can no longer open only under Show Earlier) and Department (heads, claimers and trackers; quick filters Overdue and With Another Office, meaning outside the department and its units). Replaces Working On, Claimed by Me, Disposed, Department Cases and Pending Action; old addresses redirect. The labels avoid "File With" because of the 23 Oct wording guard. No Disposed tab or switch: for the department a case is Open or Closed, and a disposed case stays open (with the Disposed badge) until an officer closes it, so a disposed case with me stays in With Me (the 25 Oct case-inbox-merge rule kept). The same build fixes the case page's More menu, clipped by the scrolling tab bar, and four other clipped menus (kit `Menu` in a portal). Built straight after row 174 and ahead of row 205, aiming for the owner's demo at 10:00 on 30 Oct 2026.

Row 207 `close-case` (designing): a grantable function Close Case, default for department heads and officers; only the officer the file is with or the department head may close, the head also when the file sits with the department or a unit with no named officer; only claimed cases and only when the court's status is disposed ("close case and dispose cases are" not the same: disposed is the court's, closed is the department's); a required remark saved as an append-only note with an audit row and a timeline event; closing ends the file's movement and clears its pending action; no manual reopen, the case reopens only when the court's status changes from disposed, with an alert. It adds an Open / Closed switch to My Cases and Department and needs a migration. Design `docs/design/case-inbox-simplify.md`.

## The Case Inbox in four tabs, built (row 206 `case-inbox-simplify`) (2026-10-29)

Built on `feature/case-inbox-simplify` from the design `docs/design/case-inbox-simplify.md` approved by the owner on 29 Oct 2026. No migration; no schema change, so `docs/schema/schema.md` is unchanged.

**Built**
- Backend (read paths only): `view=all` on `GET /inbox/mine` (active rows first, disposed after) with `all` in `/inbox/mine/counts`; `still_out` on `GET /custody/sent` (current, visible rows only; without it the history is unchanged); on `GET /inbox/claimed`, active first with `case_state=all` and the due-date order with `action`. Tests: `test_custody_sent_still_out.py`, `test_inbox_claimed.py`, `test_my_cases.py`.
- Portal: the Case Inbox has four tabs, With Me, My Cases, Sent by Me and Department, replacing Working On, Claimed by Me, Disposed, Department Cases and Pending Action; no Disposed switch (disposed rows carry the Disposed badge, Open / Closed comes with row 207). The With Me count is on the tab and the side-menu pill. Department has the quick filters Overdue and With Another Office. Old Case inbox, Files and Cases addresses redirect with the query kept, through one `OldInboxRedirect` and the maps in `routes.ts`.
- Kit `Menu` placed in a portal, fixed from the button and closing on scroll and resize; the tab bar draws its focus ring inside each tab. This fixes the case page's More menu and the other clipped menus (mapping row menus, User Details menus). `uicheck` extended with the four tabs, the old addresses, the More menu states and a menu-clipped check.

**Decisions and reasons**
- No Disposed tab or switch, and a disposed case with me stays in With Me, because the department's notion is Open / Closed (row 207), not the court's status.
- Labels "With Me" and "With Another Office" avoid "File With" under the 23 Oct wording guard.
- Visibility rules and Case Claim are untouched.

**Deviations** (design note, "Deviations"): the kit `Chip` gains an optional `hint`; Show Earlier survives Clear All; the tracker's Department list offers only the Overdue chip, because `/custody/held?scope=owned` has no held-elsewhere filter; one redirect component; Tab closes an open menu and returns focus to the button; a scroll closes the menu only when it moves the button (found by a local uicheck run).

**Verification**: the developer's local uicheck against `next start` of this branch (503 passed, 7 skipped by width, 0 findings); the integrator runs the temporary-image uicheck; the owner's browser check is in the design note's Verification.

**Left for later**
- Row 207 `close-case` (Open / Closed, own migration); row 179's pointer note (decision 21).
- Deploy: no migration; `docker compose build` and restart with the court-data switch carried.
- `docs/ASLMS_Process_Workflows.md` updated (the Case inbox paragraph and two pointers). No hosting-guide or software-documentation regeneration: no variable, command or deploy step changed.

## 2026-10-30 — Close Case approved (row 207 `close-case`)

The owner answered the design's points on 30 Oct 2026 and approved `docs/design/close-case.md`:
- Only officers of the owning department close a case as its holder; the owning department's head closes it wherever it is; the Super Administrator may close any case (all under the same conditions: claimed, court status disposed, a closing remark, no transfer waiting).
- Manual reopen kept as a function, `cases.reopen`, by default for the Super Administrator, the department head and the department admin, with a required Reopening Remark; the automatic reopen when the court's status changes stays.
- No closing while a transfer waits for a decision; the old "Closed" stage is retired from Set Stage.
- "If a case is reopened at any stage, an alert should be generated": every reopen, automatic or manual, raises one alert to the department (a manual reopen does not also send a note alert).
- The designer's five gap choices approved (a department admin closes only as a holder of the department; others given `cases.reopen` may reopen; the manual reopen alert kind; one alert per reopen; the court status recorded at a manual reopen).
Changes earlier decisions: row 207's "No manual reopen"; case-inbox-simplify 4 and 9 (the Open / Closed switch); custody-workflow 2, 19 and 27; the DB_STANDARD section 6 wording on `cases.closed_at`. Own migration (0035, or the next free number at build time). Placed after rows 174 and 205 in the build order.

## 2026-10-30 — Ten design notes approved (rows 186, 187, 191, 196, 200, 201, 202, 203, 204, 208)

The owner approved, as written ("approve all", 30 Oct 2026): 186 `user-picker-enter-retry`, 187 `data-collection-gutter-live-check` (with the owner's signed-in measuring step, built after row 174), 191 `data-collection-redesign-advisories` (advisory 1 closed as already fixed by row 173), 196 `causelist-pdf-access` (bench chooser, per-list PDF links, the always-shown note), 200 `causelist-day-gap-sweep` (nightly 04:15 sweep; missed days within 7 days go to the daily lane, older ones to the load lane; catch-up at scheduler start), 201 `list-search-followups` (rule fingerprint in place of timestamps), 202 `assistant-polish-followups` ("Facts From the Case Record" shown open for quick facts), 203 `next-date-direct-followups` (a correction ranks where the order's reading stood: changes one sentence of next-date-direct decision 18), 204 `data-collection-redesign-tabs-followups` and 208 `case-inbox-simplify-followups` (old overdue links go to With Me's overdue list). Build order after rows 174, 205 and 207; 187 and 191 after 174 merges.

## 2026-10-30 — Authenticator app sign-in approved (rows 209 `totp-authenticator` and 210 `totp-authenticator-portal`)

Changes otp-and-profile decision 1 (authenticator apps set aside). The owner's rules, given over the discussion of 30 Oct 2026 and approved with `docs/design/totp-authenticator.md`:
- Sign-in codes stay free: the e-mailed code and the authenticator app only; SMS is a provision shown as Not Available, never charged ("i dont want to incur charges using SMS ... build the provision so that later on ... i can enable in the portal").
- The authenticator is optional for every login, the Super Administrator included ("if they enable it, only then it will be required"); once switched on the login always uses the app code and is never offered the e-mailed code; anyone may switch it off with a current app code ("yes and this will be for everyone").
- One recovery code shown on screen, never e-mailed, replaced after each use; a lost phone is reset only by the Super Administrator on a ticket; the Super Administrator's own from the command line.
- Password reset: e-mailed code alone without the app; e-mailed code and an app code when the app is switched on (owner confirmed).
- Any authenticator app; no warning e-mail after wrong codes; passkeys later.
- The designer's two choices confirmed: a session opened with the recovery code may move the app to a new phone; reset tickets raised by the department admin in scope or by the person, as head-change tickets are.
Row 209 is the backend with migration 0036 (or the next free number) and the new `.env` key `ASLMS_TOTP_KEY` (keep a sealed offline copy); row 210 the portal, after row 209. Placed at the end of the build queue.

## Data Collection redesign, round 3: Collect Now carried out at once (2026-11-01)

Row 174 `data-collection-fetch` (pointer note `docs/design/data-collection-fetch.md`, decisions 22-33 of `docs/design/data-collection-redesign.md`), branch `feature/data-collection-fetch`. No migration, no new table or column.

**What was built**
- Engine: the "now" priorities for manual requests, `collect` and `stop`, requests as records (the audit row of `data_load.collect_requested`, with `data_load.collect_stopped`) read live through the requests list, a request's detail and its items, and the "use everything" figures with one bulk request at a time under an advisory lock.
- Portal: Collect Now with requests and live progress, One Case, Several Cases (check, then a confirm with the "use everything" panel), a day, and Stop; the kit's `CollectProgress` (for round 4's case page); Collect These on Problems and Fixes sends a Several Cases request.
- The existing buttons' answers gain `request_id`; search results gain `dossier_fetched_at`; the worker wakes early for a "now" row; the uicheck draws the six request states.

**Decisions and reasons** (29 deviations with reasons are in the design note, "Deviations, round 3")
- A request's items are exactly the rows of its own run. Review rounds 1 to 4 tried time and lane rules (deviations 4, 18, 19) and each let later work (a weekly sweep, a claim's court refresh, a person's court search) reopen a finished request. Round 4's blocking finding was settled by tagging: the request's id (`audit_log.id`) is chosen before its rows are written and stored on them in `fetch_queue.result.request_ids` (deviation 20).
- Retry All, `aslms queue-retry-failed` and the single Retry never reopen a finished request: both clear the ids; the single Retry brings a failed "now" row back at 30 in its own lane (27).
- A request's spawns go to the request lane with its id and priority, whatever lane the claimed row was in, so Stop reaches them and a "now" priority never sits in the daily or load lane (28, 21).
- Spawned order PDFs are found through the request's own rows (CNRs, fresh cases, resolved provisional rows), their orders and the unique (kind, ref) index, then the id; no queue scan, no new index (29, 26).
- Polled readers are bounded and run under the report statement timeout (26).
- A provisional reference matches its own establishment only (23). More than 200 pasted lines are refused by the request model, 422 (24). The worker's wake check asks only for kinds a pass can claim (25). A "now" priority ends with its run (18). A bulk request with only retries left still holds the allowance (22).
- Collect requests check no case visibility, as Fetch Details does: the screen shows references only (3).

**Review**: five rounds; round 5 passed with `mayMerge` true.

**Left for later**
- Row 211 `data-collection-fetch-followups`: `collect.py` `spawned` rebuilds the order reference from the order's current number and date, so a dossier that later corrects them can drop a pending tagged PDF from a running request's list (display only, rare).
- Round 4 (the case page's Update From the Court) uses this engine, as a new row; the integrator runs the full uicheck.
- Deploy: no migration; `docker compose build` and restart with the court-data switch carried. No change to the Word guides, `operations.md`, `.env.example` or the Process Workflows (no variable, command or deploy step added; `aslms queue-retry-failed` behaviour is in the note).

## Next.js security upgrade (2026-11-01)

Row 205 `nextjs-security-upgrade` (design `docs/design/nextjs-security-upgrade.md`), branch `feature/nextjs-security-upgrade`. Frontend dependencies only: no source change, no backend change, no migration, no new table or column.

**What was built**
- `next` and `eslint-config-next` raised from 16.4.0 to 16.4.3 in `frontend/package.json` and the lock file (the `@next/*` packages follow). This fixes GHSA-2464-fhr4-w9xw, GHSA-673q-mjm6-r5xr and GHSA-p3m5-59mp-jv5r; `npm audit --omit=dev` now reports 0 vulnerabilities.

**Decisions and reasons**
- Both packages are pinned to exactly 16.4.3 (no caret), as the design's decision 1 asks; the first commit used a caret, which would let a later `npm install` move to a newer 16.x, so a second commit removed it. Lock file versions unchanged by the pin.
- No other dependency was bumped.

**Verification** (from the commit message): lint, typecheck, vitest (1878 passed), `npm run build` on Next.js 16.4.3, e2e tsc, `gen:api` with no diff, and the runbook section 16 screen check on a private network against images built from the branch (163 routes and states, 386 screenshots, 0 findings).

**Left for later**: nothing new. Deploy: `docker compose build` and restart with the court-data switch carried; no migration. No change to the Word guides, `operations.md`, `.env.example`, `schema.md` or the Process Workflows (no variable, command, table or behaviour changed).

## Close Case: a department's case is Open or Closed (2026-11-02)

Row 207 `close-case` (design `docs/design/close-case.md`, approved 30 Oct 2026 with the owner's answers of that date), branch `feature/close-case`. Migration 0035.

**What was built**
- Table `case_closures` (one row per closing; a case may close, reopen and close again): owning department office, the active primary ownership, `closed_as` (`holder` / `head` / `super_admin`), the closing remark note, the `closed` custody leg, the court's disposal date, and the reopening columns (automatic or manual, author, reason, note). A case is Closed while a row has `reopened_at` empty. A partial unique index allows one open closure per case; a trigger lets the reopening columns change once and freezes the rest. As built in `docs/schema/schema.md`.
- `services/case_closure.py`: close, automatic reopen (when a court record reads the case no longer disposed) and manual reopen. Each writes a case-scope note, a custody leg (`closed` to the owning department's office with no officer and no pending action; `reopened`), a timeline event (`case_closed`, `case_reopened`) and an audit row.
- Functions `cases.close` (Department Head, Department Officer) and `cases.reopen` (Department Head, Department Admin), both in Case Work; the Super Administrator holds every function.
- API: `POST /cases/{ref}/close` and `/reopen`; `closure` and the `close*` / `reopen*` flags on the case detail; `closure=open|closed|all` on `/inbox/mine` and `/inbox/claimed` with split counts; `closed` on every case summary; dashboard Ready to Close (`ready_to_close` attention, `cases.to_close`, `cases.closed`). Send, Recall and ownership moves answer 409 `case_closed` on a closed case; held lists and custody counts leave closed cases out.
- Portal: Close This Case and Reopen This Case dialogs, Ready to Close on Your Task, Closed badge and closure line, Open / Closed switch on My Cases and Department, Ready to Close chip on With Me, remark links to the Notes tab. Seven uicheck states with two dedicated fixture cases.
- Reference data: note kinds `closing` and `reopening`, event types, custody reasons `closed` and `reopened` (CHECK rebuilt with nine); the case stage `closed` is retired through `RETIRED_CODES` (old rows keep their label, it can no longer be set).

**Decisions and reasons**
- Closing is a record of its own, not a column on `cases`: it has an author, a standing, a remark, a leg and a reopening, and every round must stay on record. `cases.closed_at` keeps meaning the court disposal mark.
- Who may close (owner, 29 and 30 Oct 2026): only officers of the owning department as holder, the owning department's head wherever the file is, or the super admin; only a claimed case, only when the court's status is disposed; a remark is required and kept append-only.
- Reopening: automatic when the court's status changes from disposed, with a department alert; manual Reopen Case kept as a function (owner, 30 Oct 2026), replacing the backlog text "No manual reopen".
- A closed case found on a cause list is refreshed by a queued `dossier` fetch.

**Deviations**
- DB_STANDARD section 6 says `closed_at` on `cases` is "set on disposal + owner closure". The owner closure is recorded in `case_closures` instead and `cases.closed_at` stays the disposal mark. The plan is unchanged; flagged for the owner.
- Developer deviations (design note, Deviations 1 to 11): the cause-list fetch uses `requeue=True` so a done row runs again; two extra foreign-key indexes; the trigger also lets the two snapshot user keys go NULL; the manual reopen alert expires with informational workflow alerts; Send Case moves into More Actions while Ready to Close so the page keeps one primary; route gates return 403 before the 404; the Department tab reads `case_status` as a hidden shared filter; the list tests sit in `test_close_case_lists.py` and `test_api_close_case.py`; enum codes appended; the remark link uses an anchor named by the note reference; the portal sends `closure=open` for Open.

**Left for later**: archiving or retention after closure (policy owner); a State-wide closed count on the State dashboard and reports. Deploy: apply 0035 with the `migrate` step, then `init` (seed), then `docker compose build` with the court-data switch carried. Documents changed: `docs/ASLMS_Process_Workflows.md` (closing and reopening, section 4.3). No change to `operations.md`, `.env.example` or the Word guides (no variable, command or deploy step beyond the usual migrate).

## Case Inbox follow-ups: three advisories of row 206 (2026-11-02)

Row 208 `case-inbox-simplify-followups` (design `docs/design/case-inbox-simplify-followups.md`), branch `feature/case-inbox-simplify-followups`. Frontend only, no migration.

**What was built**
- Decision 1: Clear All on the tracker-only Department list keeps `department` fixed (`held_owned` in `frontend/src/lib/filters.ts`), so the list no longer switches to the first tracked department.
- Decision 2: the tracker's Overdue chip (`action=overdue`, or an old `overdue=true`) counts as an active filter in `Held.tsx`, so an empty result shows the no-matches state with Clear All.
- Decision 3: old My-Cases-bound addresses carrying an overdue filter (`/inbox/claimed-by-me`, `/inbox/disposed`, and the My Cases target of `ClaimedRedirect`) now land on With Me's overdue list through `myCasesTarget` in `routes.ts`, as `/inbox/working` already did.
- Vitest cases for each decision in `cases-list`, `inbox`, `sort` and `routes` tests.

**Deviations**: none. **Left for later**: nothing new. Deploy: `docker compose build` and restart with the court-data switch carried; no migration. No change to `schema.md`, the Word guides, `operations.md`, `.env.example` or the Process Workflows (no variable, command, table or rule changed).

## Cause-list days nobody asked for: the gap sweep and the catch-up (2026-11-02)

Row 200 `causelist-day-gap-sweep` (design `docs/design/causelist-day-gap-sweep.md`, approved 30 Oct 2026), branch `feature/causelist-day-gap-sweep`. No migration.

**What was built**
- `services/causelist_gaps.py`: `collection_start`, `missing_days`, `ranges`, `queue_days`, `not_asked`, `run_sweep`, `catch_up`, plus `lane_for` and `plan`. It writes only `fetch_queue`, `job_runs` and (for `--apply`) `audit_log`, and makes no NAPIX call.
- The nightly `causelist-gap-sweep` at 04:15 IST (`aslms.causelist_gap_sweep`) queues every day from the earliest day asked for by the load or daily lane to yesterday that has no `causelist_day` row. It is idempotent and writes a `job_runs` row.
- A catch-up (`aslms.lists_catchup`) at every scheduler start and inside the 06:30 and 18:30 list runs, writing a `lists-catchup` row only when it queued a day. This answers the owner's third question: the daily cycle did not catch up after an outage.
- `queue.PRIORITY["list_catchup"] = 22`; `CAUSELIST_CATCHUP_DAYS` (default 7, 0 to 31) in `core/config.py` and `.env.example`; both jobs added to `job_repair.SCHEDULER_JOBS`.
- `GET /admin/data-load/overview` gains `not_asked`; the Cause Lists tile shows "Days Not Asked For" with the dates; the Automatic Collection schedule gains the 04:15 entry; `aslms data-load gaps [--apply]` (dry run by default, `--apply` audits `data_load.gaps_queued`); `aslms data-load status` prints the days-not-asked line.
- Tests: `backend/tests/db/test_causelist_gaps.py` (including the 2 to 5 October reproduction), extensions to the overview, status-line, ops and freshness tests, and Vitest cases in `collection.test.tsx`.

**Decisions and reasons**
1. The period starts at the earliest load or daily row; request-lane rows are left out so one old date fetched by a person does not stretch it.
2. A day is "not asked for" only when no row exists at all; the sweep never revives `failed` days (they have the retry ladder) or re-fetches `skipped` ones.
3. Lane by age: within the window the daily lane at 22 (yesterday, today and tomorrow at 20), older in the load lane at the load priority, so recent lists are not stuck behind the backdated load. This refines the owner's "load lane" proposal; flagged for confirmation.
4. No nightly cap: load-lane days run only above the rate reserve, so a long gap costs time, not live work.
5. The days are named in words with dates, not as a fourth progress segment; counted to yesterday only.

**Deviations from the design note** (all in its Deviations section): the catch-up inside the 06:30 / 18:30 runs is in a savepoint; the window is strict (window 0 sends yesterday to the load lane); `not_asked` is null when the start is after yesterday; helpers `lane_for` and `plan` added; several ranges joined with commas; the Word guides' contents page numbers were not checked against a rendered copy (no renderer on that machine).

**Left for later**: a Prometheus metric or alert for days not asked for; the contents page numbers of the two Word guides to be checked at the next regeneration. Deploy: `docker compose build`, then restart `api`, `worker`, `scheduler` and `web` with the court-data switch carried; no migration, no seed. Documents changed: `schema.md` (operations addendum), `operations.md` (section 22), `ASLMS_Process_Workflows.md`, both Word guides, `.env.example`, `CLAUDE.md`, `backlog.md`.

## The original cause-list PDF without first choosing a bench (2026-11-02)

Row 196 `causelist-pdf-access` (design `docs/design/causelist-pdf-access.md`, approved 30 Oct 2026), branch `feature/causelist-pdf-access`. Frontend only: no backend file, API, table or migration; `schema.md` unchanged.

**What was built**
- View Cause List on the Cause List page is enabled whenever the day is held and at least one bench has a list. With a bench chosen it opens that bench as before; with All Benches it opens the new `BenchChooser` ("Choose a Bench", a `DataTable` of the day's benches in court order with Court, Judges, Lists, Entries, and per row View and Original PDF); with only one bench holding lists it opens that bench at once. On a day with no list it stays disabled with "No cause list is held for this day."
- A non-dismissible info `Notice` above the entries while All Benches is chosen, saying the court publishes a separate list and PDF per bench.
- View PDF and Download PDF links on each list heading of `EntryTable` (inline and attachment URLs of the existing `GET /causelists/lists/{id}/file`, shown by `documents.view` and `documents.download`); muted "PDF Not Available" or "PDF Not Fetched Yet" text when no file is stored.
- `lib/causelist.ts`: `benchesWithLists`, `listsById`, `benchPdfState`; wording in `T.causelist`; `viewListHint` retired.
- Tests: Vitest in `causelist.test.tsx` (chooser, no-list bench, View and Original PDF, court-wide file, single bench, chosen bench, no-list day, note, heading links, no extra request) and `lib/causelist.test.ts`; three new `uicheck` states.

**Decisions and reasons**
1. The court publishes one PDF per bench and list, so there is no single original for All Benches; a chooser (not a disabled button) answers the owner's complaint that data was on screen with no way to the original.
2. Choosing a bench writes no `bench_id`, so closing the modal returns to the page as it was; the chooser is local state.
3. PDF links sit on the list heading because the PDF is per bench and list.
4. No server change: the file endpoint's gates are unchanged and stay on the server; opening a cause-list PDF stays unaudited (`portal-causelist` decision 9) and makes no NAPIX call.

**Deviations from the design note** (its Deviations section): accessible names naming the bench in the chooser; the Lists column marks a corrected version with "Corrected List"; heading links are small secondary anchors; the All Benches note is also hidden while an earlier version is open by `list_id`; the uicheck fixture gives the synthetic entries the sample bench's list id; the software documentation contents page numbers were not checked against a rendered copy.

**Verification**: screen check on a private network on commit 8631bc0: 551 passed, 7 skipped, 173 routes and states, 0 findings (the six `/causelist` states at 375, 768 and 1280 px). The owner's signed-in check is in the design note's Verification.

**Left for later**: row 216 (contents page numbers of the Software Documentation). Deploy: `docker compose build web`, bring `web` up with the court-data switch carried; no migration. Documents changed: `ASLMS_Process_Workflows.md` and `ASLMS_Software_Documentation.docx` (1.7, via `build.js`); no change to `schema.md`, `operations.md`, `.env.example`, the Hosting Guide or `docs/team/README.md` (no table, variable, command or setting changed).

## Next hearing follow-ups (2026-11-02)

Row 203 `next-date-direct-followups` (design `docs/design/next-date-direct-followups.md`, approved 30 Oct 2026), branch `feature/next-date-direct-followups`. The seven advisories of the row 199 review. No table, column, index, reference code or migration; `schema.md` unchanged (the six `cases.next_hearing_*` columns keep their meaning).

**What was built**
- `NextHearingOut.corrected` (computed, not stored; `openapi.json` and `schema.d.ts` regenerated): true for a `manual` date linked to an order whose order reading is `rejected`. `basisLine`, `next_hearing.words`, the alert texts and the Case Assistant's quick fact use it, so a plain entry from Next Dates to Enter is no longer called a correction.
- `services/next_hearing.py`: one step-2 candidate builder (open readings and corrections of orders dated the latest order date, newest by `created_at`, `id`) used by `compute` and `reportable_row`; step 3 takes the later of the court's passed date and the latest order's passed reading, the court's record on a tie.
- `access.memberships_holding(session, permission)` reads the holders of a function in SQL; `next_dates.correctors` builds `member_of` only for those rows (same result and order).
- `refresh_all(..., commit=None)` and `CLI_PAGE = 1000`: `aslms next-dates direct --apply` (also after its first step) and `hearing-refresh --all` commit each page of 1,000 cases; `emit_event` returns `bool` and `direct` counts an enter item only when its event is written (the dry run only when it does not exist yet).
- `assistant_sources.case_details(..., open_ids=())`: the model's Case Details shows the `confirmed` tier only for a case the asker may open; other cases get `court_public` (`manual` and `confirmed` blanked, `differs` dropped); `_gather_in` and `_details_out` pass the ids.
- Tests: `test_a_correction_stands_where_the_reading_stood`, `test_a_correction_beats_a_second_open_reading`, `test_an_older_orders_reading_is_not_the_latest_orders`, `test_step_3_takes_the_later_passed_date` (`tests/db/test_next_hearing.py`); `test_corrected_flag_only_for_corrections`; new cases in `test_access`, `test_assistant_facts`, `test_next_dates_review`, `test_alerts_generate`, `test_next_hearing_words`, and the `hearingDate` Vitest files.

**Decisions and reasons**
1. The server says when a manual date is a correction (a rejected reading of its order is the state; the `next_date_reviewed` event is only the timeline).
2. A correction stands where the reading it corrects stood (step 2), above a passed court date and above any older reading; only a court date ahead after the order outranks it, with decision 7's audit row. Otherwise the corrector could never fix a misread order once a listing date had passed. **This changes a sentence of approved decision 18** of `next-date-direct` ("ranks it below any court record"); restated in that note's "Follow-ups (row 203)".
3. A reading of an older order is never step 2 or 3: when the latest order is not read yet the case shows a court date, else an entered date, else none, and entering is allowed (no false `court_date_fixed`).
4. The repair commands commit per page so a stop keeps the pages written and locks are held per page; running again completes an interrupted run.

**Left for later**: the Overview card's "Next Date From Orders" still lists the latest open reading of any order, as information. The integrator measures how many cases the new ranking moves (design Verification 3). Run the two repair commands as in `operations.md` section 21 (quiet window, worker and scheduler stopped). Deploy: `docker compose build`, `up` with the court-data switch carried; no migration, no seed. Documents changed: `docs/design/next-date-direct.md`, `operations.md` (section 21), `backlog.md`, `CLAUDE.md`; no change to `schema.md`, `.env.example`, `ASLMS_Process_Workflows.md` or the Word guides (no table, setting or command added and the owner-facing description of a corrected date is unchanged).

## Case Assistant polish follow-ups (2026-11-02)

Row 202 `assistant-polish-followups` (design `docs/design/assistant-polish-followups.md`, approved 30 Oct 2026), branch `feature/assistant-polish-followups`. The four advisories of the row 198 review. No table, column, index, reference code, endpoint shape or migration; `schema.md` unchanged.

**What was built**
- `NO_ANSWER_TEXT` now reads "No answer supported by the records was found. Open Sources to see the records searched and check them yourself." Stored answers keep their old text (append-only).
- A quick fact's source dialog and its item in "Sources of This Answer" show "Facts From the Case Record", open, in place of "Text Given to the Model" (no model was called); a model answer keeps the old block, collapsed.
- S1 of a quick fact is the facts form of the case record, `assistant_facts.source_text(values, nh)` (pure) through `source_of`, rendered at read time under the reader's sight: case number, CNR and court; printed and listed parties and counts; printed and listed advocates; status with disposal date and nature; last order date and number; bench and the latest hearing's bench; the next hearing in the answer's own words, the court's own record and a differing order date. A reader who can no longer open the case gets `next_hearing.court_public`, so a date entered by hand or a confirmed reading is not shown.
- `messages_out` keeps one cache per call keyed by `(case_id, compact, hearings, listings, facts_form)`, so Case Details is read once per conversation read; `assistant_sources.case_details` reads next hearings for all its cases in one `next_hearing.outs(..., detail=False)` call.
- Tests: `test_source_text_lists_every_value` (unit); `test_quick_fact_source_backs_every_value`, `test_quick_fact_source_hides_a_manual_date_from_a_reader_who_lost_the_case`, `test_case_details_read_once_per_conversation_read`, `test_case_details_reads_next_hearings_once`; new cases in the Ollama and vitest suites and a `labels.test.ts` key.

**Decisions and reasons**
1. The "nothing found" line names the Sources button, the only place the sources now sit (decision 16 of row 198).
2. **Deviation from the review, flagged for the owner:** the block is renamed, not hidden, so the dialog still shows the evidence behind the stated values.
3. The model's Case Details is unchanged (still never the manual date); only the quick fact's S1 carries the wider facts form, so no extra field goes to the model.
4. The cache lives for one `messages_out` call, so it never crosses readers or requests; the short form keeps its "Next hearing:" line.

**Deviations from the design note** (its Deviations section): `facts_of` also returns `case_no_text`, `cnr` and `court`; small helpers (`today`, `public`, `source_of`); wording of a few facts-form values; `test_quick_fact_rereads_under_reader` now looks for "Bench: …"; the lost-sight test reads S1 through `_details_out`; the database test asks twice (pending, then disposed); `open_ids` of row 203 kept as merged.

**Left for later**: none. The owner's browser check is in the design note's Verification. Deploy: `docker compose build api web`, bring up with the court-data switch carried; no migration. No outside-team document changed: no new command, setting, screen or process.

## Owner decision: an entered date while a correction stands, and next-date changes in the case history (2026-11-03)

Row 218 point 1 (review advisory of row 203). Today, while an officer's correction of a misread next date stands for the
latest order, Enter Next Date is accepted and audited but has no effect on the shown date, so the officer is told it was
saved when it was not.

**Decisions (owner, 3 Nov 2026)**
1. **Refuse (option A).** While a correction stands for the latest order, Enter Next Date is refused (409) with a plain
   message: a correction of that date stands for this order; if the order says a different date, correct the reading
   again. The newest entry does not replace the correction.
2. **Every change of a case's next hearing date is shown in the case history**, so it can be pinpointed later: the old
   and the new date, where the change came from (the court's record, the reading of an order, a confirmation, a
   correction, an entered date), who made it and when, and the reason where one was given.

**Reason**: the shown date stays tied to the court order wherever one exists, and a later reader can trace each change
of the date to its source and its author.

Not yet designed or built: row 218 carries both decisions to the architect. No code change in this entry.

## Owner direction: a spread case refresh in place of the weekly burst (2026-11-03)

The weekly sweep re-fetches every pending case's dossier each Sunday at 02:00 (about 37,000 court calls in one burst).
On 1-3 Nov 2026 it ran late when the machine came on and held order PDFs back for about 44 hours; of 33,454 pending
cases refreshed, 844 (2.5%) had changed, 623 of them heard in the last 30 days by the court's own record and only 9 of
the rest with a new order.

**Direction (owner, 3 Nov 2026)**: the owner proposed refreshing every claimed case and the cases in that week's cause
lists; on the analysis above it was refined and approved as backlog row 220 `case-refresh-redesign`:
1. Every pending claimed case refreshed once a week, spread a seventh a day.
2. A case heard by the court's own record re-fetched at about 3, 7, 14 and 30 days after the hearing until that hearing's
   order is stored (orders come out days after the hearing, and our stored lists do not hold every hearing).
3. Every other pending case on a slow rolling slice, about once every 8 weeks, below order PDFs.
4. Unchanged: the daily status check of every pending case with a re-fetch on change, first fetches, the monthly disposed
   refresh, the refresh on claim.

**Reason**: no queue build-up when the system is fully live; court calls stay near 6,000 a day, leaving most of the daily
allowance for officers' court searches and urgent requests. To be designed after row 201; no code change in this entry.

## Owner direction: what happened at each new hearing, from Show Business (2026-11-03)

None of the about 467,000 held hearings carries its proceedings text, because the case record gives only each hearing's
date and purpose; NAPIX Show Business (verified live, not yet used) gives the hearing's result and a short order note for a
case and date.

**Direction (owner, 3 Nov 2026)**, backlog row 221 `show-business-new-hearings`, designed with row 220:
1. New hearings only, found from the court's own record (a moved `last_hearing_date` in the daily status check, or a new
   hearing date in a dossier refresh), never from the cause list alone.
2. One call per case and hearing date, the day after the hearing, retried on a short ladder while the answer is empty, then
   recorded as not given; never asked again once text is held. No backfill of past hearings.
3. The text goes into the existing `case_hearings.business_text` and `short_order_text` columns.

**Reason**: an officer sees what happened at a hearing, not only when it was, for at most about 1,000 court calls a working
day. No code change in this entry.

## District Court API stubs filed (2026-11-03)

The owner added the NAPIX gateway stubs of the District Court APIs (26 files: `dc-*` case, order, status, show business,
cause list, advocate-wise cause list, caveat, court complex, court list, district, police station and FIR number APIs,
with `overview` and `state`) and a copy of the High Court stubs. The District Court stubs are filed in
`docs/specs/napix/dc/` beside `docs/specs/napix/hc/` (the High Court copy is identical to the files already held there).
Like the High Court stubs they carry the envelope only (`dept_id`, `request_str`, `request_token`, `version`), no response
fields; the fields are in the e-Committee eCourts specification v1.3 (`docs/specs/pdf/`) and must be confirmed by a live
test before any code uses them. District Court cases are plan Phase 3; nothing is designed or built yet.

## Owner: the District Court APIs have their own hourly allowance (2026-11-03)

The owner states that the District Court (`dc-*`) APIs have their own limit of 1,000 calls an hour, separate from the High
Court APIs' 1,000. So District Court work does not reduce the High Court allowance, and the NAPIX layer's quota window
(row 47 `napix-window`: resets detected from the call log, the worker waiting for the real reset, the request slots)
must be kept per API family, never shared. Owner-stated, not yet seen in a live test: the District Court live test
(backlog row 222) confirms how the reset shows in the call log before the window code relies on it.

## Hotfix: scheduler down after kombu 5.7.0 (2026-11-03)

The backend images built at 14:20 IST for the row 202 deploy installed kombu 5.7.0 (new on PyPI; `celery>=5.4` leaves
kombu open). Its Redis transport imports `packaging` without declaring it, so the scheduler failed at start from about
14:45 to 15:37 IST (60 restarts; the worker and api kept running from their first start). Beat jobs did not run in that
window. CI did not see it because it installs from `backend/constraints-ci.txt` (kombu 5.6.2).

**Fix**: `backend/pyproject.toml` holds `kombu>=5.4,<5.7` (the CI version) and declares `packaging>=24`. Images rebuilt
from `main` with the fix; `api`, `worker` and `scheduler` recreated with the court-data switch on; the scheduler starts
and runs beat. Row 98 `dependency-locks` (a lock file used by both CI and the images) is what removes this class of
failure; this hotfix makes it more urgent.

## Owner: District Court scope, and two live checks run by their own agents (2026-11-03)

1. **District Court scope: civil and criminal cases** (owner, 3 Nov 2026). Criminal cases, where the State is a party to
   nearly every case, are in scope; the District Court design must size cause lists, matching and the allowance for both.
2. **Row 222 `district-court-live-check` and row 223 `caveat-live-check` approved**, each run by its own agent beside the
   build cycle (a live check is not a build cycle; the one-cycle-at-a-time rule is unchanged). Each works in its own
   worktree and branch, calls NAPIX only through `backend/aslms/integration/napix/` with every call logged, and changes no
   schema or application behaviour.

## Row 222 safety check: the quota window would misread District Court calls (2026-11-03)

Before any District Court call, the row 222 agent found that `napix_window.readings` takes `rate_limit_remaining` from every
`napix_call_log` row whatever the API, so a District Court reading from its own allowance would be read as a High Court
reset and remaining count, and the runner and the court-search guard would act on it (details in backlog row 224). No
call was made.

**Owner decisions (3 Nov 2026)**
1. Row 222 runs now with a one-off workaround and no application change: every District Court call is recorded in
   `napix_call_log` and `napix_responses` as usual, but with `rate_limit_remaining` left empty, so the window ignores those
   rows; the real rate headers go into the report and the NAPIX notes. Overview is not called in that run.
2. The proper fix is backlog row 224 `napix-window-per-family`: the window, its readers and the console figures kept per
   API family. It comes before any District Court collection is built.

## Owner: dependency locks moved up (2026-11-03)

After the scheduler outage of 3 Nov 2026 (kombu 5.7.0 installed by the image build, never tested by CI), the owner moved
row 98 `dependency-locks` up: it is the next build after row 201, ahead of the rows approved on 30 Oct 2026. Its design
note is written now, beside the row 201 cycle, for the owner's approval.

## 2026-11-03 — Dependency locks approved (row 98 `dependency-locks`)

- 2026-11-03 — dependency-locks: approved by the owner: one `backend/uv.lock` exported to hash-checked
  `backend/requirements/image.txt` and `dev.txt`, installed by CI and the images alike with `pip check` and an import
  check in the image build; a CI guard and a unit test for a stale lock; one refresh command `backend/tools/deps.py`;
  `constraints-ci.txt` retired; the first deploy moves the running images back to the 27 package versions CI tests;
  built next after row 201 (docs/design/dependency-locks.md).


## 2026-11-04 — Designations: "Hierarchy Order" (owner)
The owner asked that the designation list's Order column be named for what it means. Under Administration →
Designations the column and field now read **Hierarchy Order**, and the Add Designation form's field carries the hint
"Lower numbers are higher in the hierarchy and listed first. Leave empty to add at the end." Only the label changed:
`designations.sort_order` still only sets the order of the list and of every designation dropdown (lowest first, ties
by name); it grants no rank, function or visibility. Frontend text only, no API change, no migration.

## 2026-11-05 — Hotfix: Current Status gets its own 90 s timeout (owner)
**Problem.** The daily status check (`status-daily`, 20:00 IST) ran instead at about 10:00 on 4 and 5 Nov, as the
catch-up after the host had been off at 20:00. In the daytime the gateway took 26–40 s and more to answer a
250-CNR Current Status call (10–26 s in the evening runs of 28 Oct–2 Nov), past the 40 s `NAPIX_TIMEOUT_SECONDS`:
on 5 Nov every one of 103 calls between 10:00 and 12:10 timed out. Each timeout is a `NapixUnavailable`, so after
five in a row the runner's fault pause (safety-fixes, decision 8) stopped every lane for 5 minutes, and the whole
collection fell to about 50 calls an hour. Every other API answered in 1–2 s. Nothing was lost (0 permanent failures).
**Decision (owner, 5 Nov 2026: "just increasing the time limit").** Current Status alone waits longer: new setting
`NAPIX_STATUS_TIMEOUT_SECONDS`, default 90, allowed 40 to 300, applied by the client to
`hc-current-status-api/currentStatus` through `NapixClient(api_timeouts=…)` (built in `from_settings`), so the daily
check, System health's Test now and `aslms napix-check` all use it. Every other API keeps 40 s. The fault pause, the
retry count (3 attempts) and the batch size (250) are unchanged; a real outage still pauses the runner. Worst case one
status item now takes about 5 minutes (3 × 90 s plus back-off), well inside the 30-minute stale-claim limit and the
2-hour worker alert. Tests: the read timeout per API on the fake gateway; the setting's default and bounds. No
migration. The court's slower evening answers (10 s on 1 Nov, 25 s on 2 Nov) are worth watching on System health.


## List search follow-ups: rescore fingerprint, counsel-code search check, unmapped reload (2026-11-05)

Row 201 `list-search-followups` (design `docs/design/list-search-followups.md`), the three advisories of the row 175
review. No migration, no new command, setting or screen.

**Built**
1. **Rescore dirty test by a fingerprint of the rules** (`services/matching.py`: `rules_fingerprint`, `rules_dirty`,
   used by `claim_rescore`). One md5 over the rule tables (`RULE_TABLES`): per table the row count and an md5 of each
   `id@updated_at` in id order. `rescore_all` reads it just before `RuleSet.load` and stores it in the run's
   `job_runs.counters.rules_fingerprint`. A run is dirty when the current fingerprint differs from the last succeeded
   run's. A save whose transaction began before a rescore claimed its run but committed after the rules were loaded is
   now picked up (one dispatched follow-up run) instead of waiting for an unrelated change. Worst case is one extra
   rescore, never a missed one. A last run with no stored fingerprint (before this change) falls back to the old
   timestamp test, so the first run after deploy writes it.
2. **`GET /admin/counsel-codes` checks `q`**: 2 to 100 characters after trimming, else 400 `bad_q` (decision 6 of the
   list-search design); a blank `q` is no search and `total_all` stays null. The 400 is in the OpenAPI entry.
3. **Deactivating a counsel code reloads Recommended From Cause Lists**: `saved()` in `CounselCodes.tsx` now
   invalidates the unmapped-codes query after a Deactivate (Reactivate and office moves make no extra request; mapping a
   code still drops it from the panel without a request).

**Deviation from the design**: the fingerprint's per-row text is `id::text || '@' || extract(epoch FROM updated_at)::text`
in place of `updated_at::text`, so it does not depend on the session's `TimeZone` or `DateStyle` (api and worker could
otherwise hash the same rows differently and start a needless rescore). An empty table contributes its count and an
empty hash.

**Tests**: `tests/db/test_rescore_on_save.py` (fingerprint cases), `tests/db/test_api_matching.py` (bad_q, blank q),
`mapping.test.tsx` (deactivate reloads the unmapped page).

**Left for later**: nothing new. The owner's browser check (Department Mapping, deactivate a code that appears in cause
lists; it shows at once) is in the design's Verification. Deploy: `docker compose build api web`, bring up carrying the
court-data switch. No outside-team document changed: no new command, setting, screen or process.

## 2026-11-05 — District Court allowance: ASLMS is its only user (owner)
Answering open question 2 of the District Court live check (row 222, report `docs/reports/2026-11-03-district-court-live-check.md`):
nothing outside ASLMS uses the NAPIX subscription, for District Court or High Court calls. The 1,000 District Court
calls an hour are ASLMS's alone, and the design of row 224 (`napix-window-per-family`) and of the District Court
collection need keep no reserve for an outside user. The first District Court call of 3 Nov read 998, not 999. The
caveat check that ran just before used High Court APIs (`hc-caveat-*`, High Court readings 98 to 91), so it does not
explain the missing call. The cause is open (an attempt of our own that left no call-log row, or the gateway's own
counting) and matters only by one call; row 224's live reading of the District Court reset will show it.
Also: backlog rows 221 and 225 had unescaped `|` in their text, which split the table; escaped, no wording changed.

## Dependency locks: one Python lock for CI and the images (2026-11-09)
Backlog row 98, design `docs/design/dependency-locks.md` (approved by the owner 3 Nov 2026), branch
`feature/dependency-locks`, after the scheduler outage of 3 Nov (kombu 5.7.0 in an image CI never tested).

**What was built.** No migration, no table, no API, no screen.
- `backend/uv.lock`: one universal lock (Linux and Windows) of the versions CI tests, with every sha256. It is exported,
  never edited, to `backend/requirements/image.txt` (runtime, the `redis` extra and the `build` group) and
  `backend/requirements/dev.txt` (the same plus the `dev` extra), each line `name==version` with every hash.
- `backend/tools/deps.py` with `lock`, `check` and `sync`: `lock` refreshes the lock and both exports (a failed `uv lock`
  writes no export); `check` fails when the committed files differ from `pyproject.toml`; `sync` brings the `.venv` to
  `dev.txt` (`sync --check` reports only).
- `backend/Dockerfile` installs `image.txt` hash-checked and wheels only before the code, then the project with
  `--no-deps --no-build-isolation`, then `pip check` and an import smoke of what each service starts from.
- CI installs `dev.txt` the same way on Python 3.12.15, runs a "Lock up to date" step (`deps.py check`), and the frontend
  job's Node is pinned to 22.23.3, the image's version. `backend/constraints-ci.txt` is retired and the `kombu` cap
  lifted (the lock holds 5.6.2); `packaging` stays declared.
- `aslms ops migrate`'s source check (`source_check.py`) also compares `requirements/image.txt` with `./backend`: a
  different lock, or an image built before the lock existed, adds "dependency lock differs" to the exit-5 message.
- Runbook `docs/operations.md` sections 6, 8, 16 and 19 corrected and new section 23 "Dependencies and the lock".
  Hosting guide regenerated as 1.3 with a revision row.
- Tests: `test_dependency_lock.py`, `test_deps_tool.py`, and updates to `test_ci_workflow.py` and
  `test_migrate_source_check.py`.

**Decisions and reasons.** One lock used by both CI and the images, so CI tests exactly the versions that run in
production (`image.txt` is a tested subset of `dev.txt`); hashes and wheels only so a release cannot move by itself; the
import smoke catches an undeclared import such as the one in kombu 5.7.0. The frontend was already locked
(`package-lock.json`, `npm ci`); only the Node version in CI was aligned.

**Deviations from the design (all recorded in the design note's Deviations).** `deps.py` writes its own first line in
the exports instead of uv's header; uv 0.13.7 and setuptools 84.2.1 are the pinned versions; the lock also holds
`async-timeout` (needed by redis only below Python 3.11.3, installed nowhere); measured against the current image the
lock moves 28 package versions back to the tested set and adds `setuptools` and `six`; `sync --check` notes but does not
fail on a half-removed `~name` folder; two tests beyond the design.

**Left for later.** `docs/hosting-guide/toc.json` (contents page numbers) was not refreshed because no PDF renderer is
installed here: backlog row 226. After merge the images must be rebuilt (`docker compose build`) to run the locked
versions; no migration. The Software Documentation and the process workflows do not describe dependency installation,
so they are unchanged.


## User Picker: Enter retries only while Try Again is shown (2026-11-09)

**What was built.** Row 186, frontend only: in `frontend/src/components/ui/UserPicker.tsx` the Enter key refetches the
search only when the Try Again control is on screen. One condition, `retryShown = errorNote !== null && canRetry`, now
drives both the Try Again button and Enter. Test added in `frontend/src/components/ui/userPicker.test.tsx`. No API,
table or migration change.

**Decisions and reasons.** Closes the advisory of the row 185 review: Enter used to refetch whenever the last settled
search had failed, even when the error note was not shown (for example a 4xx, or an option list still visible), costing
one wasted request. Sharing one condition keeps the button and the key from drifting apart.

**Deviations.** None from the design note `docs/design/user-picker-enter-retry.md`.

**Left for later.** Nothing. Documents read outside the team (Process Workflows, operations, the two Word guides) do
not describe this key handling, so none changed. `docs/schema/schema.md` unchanged (no data change).

## 2026-11-10 — Portal colours: navy and cream with orange (owner)

**Decision.** The owner chose a new palette after reviewing sample screens (Dashboard, Case Claim, Sign In): about 90%
navy and cream, about 10% orange for what must stand out. Colours only; every position, size, spacing and layout of the
portal stays as it is. Built as row 229 after row 228 (More About My Work fixes) and the review of row 230.

**The palette of the approved sample.** Navy 900 `#0F1E3D` (side menu, sign-in panel), Navy 700 `#22386A` (ordinary
buttons, headings), Navy 500 `#3C5A94` (links, icons), ink `#13213F` (text), grey text `#4A5570` and `#5B6580`; cream
page `#F7F1E3`, card `#FFFBF2`, shade `#EFE6D2` (table header, hover), line `#E2D6BE`, field border `#CDBFA6`; orange
`#F28C28` (fills, always with navy text: white on it is 2.45:1), deep orange `#B4470C` (orange words on cream, 4.85:1),
soft orange `#FDE9D1`. Status colours keep their meanings and stay apart from orange: urgent red `#B42318` (white text
6.57:1), due soon moves from amber to ochre `#7A5A00` on `#F5ECCB`, done green `#0B6B3A` on `#E2F0E5`.

**Where orange goes.** The one main button of a page, the selected menu item's dot and the open tab's underline, counts
that need action, the keyboard focus ring and the single most important headline tile. Never body text, large
backgrounds, a status meaning, white text on orange, or more than one orange button on a page; row buttons stay navy.

**Motion.** The sample's transitions (0.15-0.4 s, easing to a stop, no bounce; entrance rise, sliding tab underline and
view switch, hover lift, confirmation toast, pulsing unread dot) follow the portal's existing motion tokens and its
reduced-motion fallback. The design of row 229 says which of them the portal adopts.

**Also decided.** The owner asked that the kind of defects found in More About My Work be checked on every screen: row
230 reviews the portal and reports findings for approval before fixes.

## 2026-11-10 — Portal UI review approved; rows 228 and 229 approved (owner)

**Decision.** The owner approved the review of row 230 (`docs/reviews/2026-11-10-portal-ui-review.md`, 59 findings) with
the recommended answers: every High and Medium finding is fixed, Low ones where they sit in the same files; server labels
are put in Title Case by the portal when shown (option (a): no data change, no migration); the Audit Log shows action
names to the Auditor, with the code kept on the entry page (a change to row 41's design). The designs of rows 228
(`dashboard-my-work-polish`) and 229 (`portal-navy-cream`) are approved with their recommended answers, and the owner
wants the sample's motion: it becomes row 235 `portal-motion` after row 229, because row 229 moves no box.

**Build order.** Row 204, then 231 `portal-ui-kit-fixes`, 228, 232 `portal-names-and-labels`, 233
`portal-screen-fixes-work`, 234 `portal-screen-fixes-oversight`, 229 (with the colour-meaning findings K7, A1 and C4),
235; then rows 187 and 191 and the rest of the earlier order. Design notes of 231 to 234 are written while row 204 builds.

## 2026-11-10 — Rows 231 to 234 approved (owner)

**Decision.** The owner approved the designs of rows 231 `portal-ui-kit-fixes`, 232 `portal-names-and-labels`, 233
`portal-screen-fixes-work` and 234 `portal-screen-fixes-oversight` with the recommended answers to every open question:
L3 fixed in row 231 and only verified in row 234; the rest of A2 (alert titles repeating the case number) in row 233
through row 228's `summary` field on `GET /alerts`; no-wrap dates may make some tables switch to cards sooner; titles on
the main empty list of each page and case tab; "View All →" in card heads; inactive offices in `GET /reference/offices`;
the plain labels for the undocumented NAPIX fields as listed in row 232's note; a follow-up row 236 so new alerts carry
office names; plain-bold case numbers in the Case Inbox (the row opens the side panel); Movement Record newest first (a
change to design portal-workflow decision 8); case tabs folding into More at every width only if the live check shows
overflow; four due states in the inbox; Search keeps the case number as a link. Build order unchanged: 231, 228, 232,
233, 234, 229, 235.

## Data Collection follow-ups: Collect These honest, real timeout test, live role checks (2026-11-10)

**What was built.** Row 204, backend and tests only, from the advisories of the row 173 review. No table, endpoint,
command or migration change; `schema.md` unchanged.
- `fetch_details` in `backend/aslms/services/data_load.py` (Collect These): every case it queues is now re-queued
  (`requeue=True`), so a case without details whose dossier row was `done` (the earlier fetch gave none) waits again. A
  case is reported `queued` only when its row is pending after the call or running (being fetched); the audit row of
  the request gains `already_running`, the count of queued cases whose row was already running.
- Tests: `test_fetch_details_requeues_a_done_row_of_a_case_without_details` and
  `test_fetch_details_reports_a_running_row` (`test_api_data_load.py`); `test_gaps_cancelled_query_raises_search_timeout`
  (`test_data_collection_gaps.py`) drives the real statement timeout through `gaps` and `_timed`, not a patched `gaps`.
- The design note `data-collection-redesign-tabs.md` gains "Live role checks, round 2": the Central Operator check
  (Retry, Check the Court Connection, no System Health entry, `/system` not allowed) and the Super Administrator check
  (`/system#calls`), with empty Result lines.

**Decisions and reasons.** Decision 45 of the parent design says every listed case not being fetched is sent: the old
call left a `done` row done yet reported it queued, so the screen promised work that never happened. The timeout test now
covers the real `QUERY_CANCELED` path. The live role checks need a person and a signed-in browser, so the owner (or the
integrator with the owner's go-ahead) runs them after deploy.

**Deviations.** `test_fetch_details_reports_a_running_row` checks that a running row keeps its status, lane, person and
attempts, not its priority: `queue.enqueue` already lowers a running row's priority with `LEAST` for every caller, and
changing it is outside this row (recorded in the design note's Deviations).

**Left for later.** The two live role checks are not yet run; their Result lines in the design note are empty and are
filled after deploy. Documents read outside the team (Process Workflows, operations, the two Word guides) do not
describe this behaviour, so none changed.

## 2026-11-10 — Rolling nightly case refresh in place of the Sunday sweep (owner)

**Decision.** The owner approved the approach of row 238 `rolling-case-refresh`: the weekly sweep becomes a rolling
nightly refresh of the pending cases whose last full refresh is older than 7 days, a case refreshed in the last 7 days for
any reason is skipped, and new order PDFs of pending cases go ahead of the routine refresh. Every pending case is still
fully refreshed at least once every 7 days. The design is to be approved; it builds after row 235.

**Why.** Measured on the dev stack (9-10 Nov 2026): the daily status check found 200 to 1,700 changed cases a day (under
two hours of full refreshes), while the Sunday sweep queued about 38,000 (about 42 hours at the hourly allowance) in one
block, repeated about 15% of cases refreshed in the previous week, and held newly found order PDFs behind it. Running
the host around the clock would remove the late start seen this week (the host was off on Sunday, so the sweep began on
Monday at 09:00) but not the block, the repeats or its growth with the number of pending cases.

**Documentation.** The owner explains the court refresh to others: the row rewrites `docs/ASLMS_Process_Workflows.md`
sections 2.2, 2.4 and 2.6 and the Software Documentation to match.

## Portal UI kit fixes (2026-11-10)

**What was built.** Row 231 `portal-ui-kit-fixes`, frontend only (design `docs/design/portal-ui-kit-fixes.md`, row A of
the portal UI review, row 230). No table, endpoint, command or migration; `schema.md`, `openapi.json` and `schema.d.ts`
unchanged.
- Kit: table captions inset like the cells (K1, and the Cause List caption squeeze L3); dates never break inside
  themselves (K5, no-break spaces, `lib/format.ts`); phone and stacked cards with a fixed label column, one value
  column and no empty rows (K6); title before badge (K11, Y1, the alert and note headers); one empty-state rule (K8,
  titles on the main lists and case tabs, compact untitled states in cards); one "View All" link form with the target
  named for screen readers (K9); `plural()` and Indian digit grouping in the new leaf module `lib/digits.ts` (K10);
  words and numbers break only between themselves (DC1, `break-word` with `[data-free-text]` for machine text).
- Automatic checks: four geometry kinds in `frontend/e2e/checks.ts` (`caption-inset`, `date-wrap`, `broken-word`,
  `card-row`) with passing and failing self-tests in `uicheck-self.spec.ts`; vitest guards for K8 (`emptyState.guard.test.ts`),
  K10 (`messages.plural.test.ts`) and K11.
- Review fix: the dashboard Pending Actions card follows the overdue list (shown only when the server sends `items`).

**Decisions and reasons.** All five open questions answered with the recommended answers (owner, 10 Nov 2026): L3 fixed
here; the alert-title case-number repeat (A2) goes to row 233 with a small additive `summary` on `GET /alerts`; tables
may become cards sooner because dates no longer wrap; Title Case titles on main empty lists; visible "View All →".

**Deviations.** `plural` lives in `lib/digits.ts` because `messages.ts` cannot import `format.ts` (import cycle);
`T.case.allOrders` was in use and became a `HeadLink`; the two attachment messages keep whole phrases for the wording
guard; Copy to Note and list search fold the no-break spaces back; a kit column option `actions` runs two button
columns the card's full width; more `[data-free-text]` marks on System Health. The Pending Actions card deviates from
decision 19 as stated above. Details are in the design note's Deviations.

**Left for later.** The integrator runs uicheck on a private network against temporary images (runbook section 16) and
compares the listed screenshots; the owner looks at 375 and 1280 px. No follow-up row added. Documents read outside the
team (Process Workflows, operations, the two Word guides) do not describe this behaviour, so none changed.

## More About My Work, polished (2026-11-10)

**Built (row 228 `dashboard-my-work-polish`, design `docs/design/dashboard-my-work-polish.md`).** The dashboard's "More About My Work" section: My Cases, Cases with Me and My Alerts as three cards on one heading style, each with a "View All" link (Case Inbox, Alerts); titles aligned with the columns; My Alerts a `DataTable` with aligned columns (type, what happened, date raised), the case number shown once, newest raised first; badge colours with fixed meanings (hearing alerts on the hearing-date bands, recommendations navy, strong solid and possible outlined); My Cases shows the department name in place of the mono code; Cases with Me has one Due column (date, Overdue by N Days, or No Due Date). Kit: Badge `look` (solid, outline) and a `HearingDate` label. No migration, no new endpoint. Additive API fields on `GET /dashboard/me`: `pending_action_label` and `department_name` on the held and membership items, and on each alert `summary` (title without its case number, from `alert_rules.title_without_case`), `notified_at`, `hearing_date` and `band` (from `dashboard.alert_extras`, no extra query). Tests: `test_dashboard.py`, `test_api_dashboard.py`, `test_alert_rules.py`, `dashboard.test.tsx`, `hearingDate.test.tsx`, `ui.test.tsx`, `tokens.test.ts`, and a uicheck state for the section.

**Decisions and reasons.** The owner approved the design on 10 Nov 2026 with the recommended answers. Fixed meaning for colour so a badge says the same thing wherever it appears; the server strips the case number from the title so the client does not parse text; the row 231 `HeadLink` and `T.viewAll` reused for View All.

**Deviations.** No `dash.viewAll` key (row 231 already delivered the wording); "Recommendation" badge text added as `dash.alertRecommendationBadge`; `dash.overdueByBadge` has 12 samples in `LABEL_FUNCTIONS` and "Overdue by 1 Day" is checked by a vitest; `hearing_date` is read from `data.hearing_date` as an ISO string or a date, else null; the old `.alerts` list style was removed. Details are in the design note's build deviations.

**Left for later.** The integrator runs uicheck; the owner looks at 375 and 1280 px. Row 229 (navy and cream) follows. No follow-up row added. Process Workflows, operations and the two Word guides do not describe this screen, so none changed.


## Portal names and labels (2026-11-11)

**Built (row 232 `portal-names-and-labels`, design `docs/design/portal-names-and-labels.md`).** Office and department names in place of codes: a read-only `GET /reference/offices` and the kit `OfficeName` (with `useOfficeNames`), used in the pickers, case lists, timeline, custody and Send Case dialogs, Users list and reports. Server labels shown in Title Case by the portal (owner's option (a)): `serverLabel` applied once in the label hooks (`useLabels`, `useWorkflowCodes`, `useDocumentTypes`) and at each site that shows a `*_label` field. One label helper and an enum-label registry (`enumLabels.ts`, `enumCodes.json` exported by `backend/tools/export_enum_codes.py`, snapshot test). The case Details tab shows named fields (`lib/caseFields.ts`, additive fields on case detail). Audit action names from the `AUDIT_ACTIONS` registry (`backend/aslms/domain/audit_actions.py`) for the Auditor, with the code kept on the entry page (changes row 41's decision 5). Title Case report texts with screen-only columns; one statement of state per Needs Your Attention row (D1); small wording fixes. Guards: a TypeScript-parser source scan (`src/test/sourceScan.ts`) for shown values, and an audit-action listener in `tests/db/conftest.py`. No table, no column, no migration.

**Decisions and reasons.** The owner approved the design on 10 Nov 2026 with the recommended answers. No data change: stored labels stay as written and the portal capitalises on display, so nothing in the database or history moves. Names come from one endpoint so every screen shows the same name.

**Deviations.** "as" is not a small word in the shared Title Case rule, so "Recorded As Disposed" stands and the rule is unchanged (it is pinned in both suites). User type names are kept as stored (administrators edit them) and Title-Cased where shown. Report label "Median Duration in Milliseconds" instead of "(Ms)". `useOfficeNames` does not retry after a 403, so a login without the functions sees codes. `SELECT DISTINCT action FROM audit_log` on the dev database (11 Nov 2026, read only) gave 44 codes, all in the registry, none retired. Full list in the design note's Deviations.

**Left for later.** Alert titles and e-mails are stored when raised and still name offices by code; new alerts will carry names (row 236, to be designed). The integrator runs uicheck; the owner looks at 375 and 1280 px. No new follow-up row. Process Workflows, operations and the two Word guides do not describe these screens, so none changed.

## Portal screen fixes, work screens (2026-11-11)

**Built (row 233 `portal-screen-fixes-work`, design `docs/design/portal-screen-fixes-work.md`).** The screen-specific findings of the portal review on the work screens: Case Inbox (I1 to I5: Filter Layout B with a "Search" button and one count at the head of the summary strip on all four tabs, `unfiltered` figure on With Me), Case page (P1, P2, P5 to P8, P10 to P13: moved tabs carry their count in the More menu, the notes correction dates, the Custody and stage tab, the Next Date From Orders card as a plain line), Alerts (A4 and the rest of A2: the case number shown once), Case Claim (C1, C2: the pool's best score as a band badge) and Dashboard (D2, D3). Kit: `menuPlacement` keeps a menu wholly in the viewport. No table, column, reference code or index; **no migration**; `docs/schema/schema.md` unchanged. Three read-only additive API fields, no rule, audit row or visibility change: `best_band` (`"high"`, `"medium"` or null) on each `GET /inbox/pool` item, from `matching.band_of` on the current thresholds; `created_at` on `NoteRefOut` (`supersedes` and `superseded_by` of `GET /cases/{ref}/notes`), given for the superseded note only when the caller may read it; `summary` on every alert item (`GET /alerts`, `/alerts/{id}`, `/cases/{ref}/alerts`), the title without its case number from `alert_rules.title_without_case`, which the dashboard's `alert_extras` now reads from the item. Tests: `test_api_inbox.py`, `test_notes.py`, `test_api_alerts.py`, `test_openapi_snapshot.py`, the inbox, workflow, nextdates, causelist, dashboard, `ui` and label vitest suites, and the uicheck states in `frontend/e2e`.

**Decisions and reasons.** All open questions answered with the recommended answers (owner, 10 Nov 2026). The band comes from the server so the portal computes nothing and follows the super admin's thresholds; a superseded note's date is withheld when the caller cannot read that note, so nothing hidden leaks and nothing given before is withdrawn.

**Deviations.** P6 (tab overflow) was built without the step 0 measurement because the developer has no login on the live stack: with `overflow="more"` nothing moves while every tab fits, so the result is the same; the owner takes the six measurements (Verification step 6) and records them in the design note. `T.inbox.fromTo`, `T.inbox.requested` and `T.case.corrects` stay (still used); "Will Stay as Watcher" lives under a sentence path because "as" is not a small word of the Title Case rule. The developer's screen check on a private network found seven failures, fixed on the branch (score line in a table cell, the More menu spec and its clipping at 375 px through `menuPlacement`, the Next Date card spec); the rerun passed with 575 passed, 7 skipped and 0 findings. Full list in the design note's Deviations (14 items).

**Left for later.** The owner measures P6 and looks at 375 and 1280 px; the integrator runs uicheck as in runbook section 16. Row 234 (oversight screens), then 229 and 235 follow. No follow-up row added. Process Workflows, operations and the two Word guides do not describe these screens beyond what they already say, so none changed.

## Portal screen fixes, oversight and administration (2026-11-11)

**Built (row 234 `portal-screen-fixes-oversight`, design `docs/design/portal-screen-fixes-oversight.md`).** The screen-specific findings of the portal review on the oversight and administration screens: Search (S1, S2: summary strip count and the result rows), Cause List (L3, verified only), Reports (R3: form and view), Audit Log (U2: the entry page and Before/After), Data Collection (DC2: Problems and Fixes), System Health (Y2) and Administration (AD1 to AD4: Users, Tickets, Department Mapping lists and the Office Picker). Frontend changes in the matching components, kit controls and their vitest suites, with new uicheck fixtures. No table, column, reference code or index; **no migration**; `docs/schema/schema.md` unchanged. One read-only additive API field, no rule, audit row or visibility change: `example_case_no` on each item of the unmapped counsel codes list (`UnmappedCodeOut`), the example case's printed number from `Case.case_no_text` read in the same query as the reference (null when none), so the mapping screen shows the number a person knows. Tests: `test_api_matching.py`, `test_unmapped_page.py`, `test_openapi_snapshot.py`, and the admin, mapping, audit, data, reports, search, system, `officePicker` and `ui` vitest suites.

**Decisions and reasons.** The owner approved the design on 10 Nov 2026 with the recommended answers. The case number is court-public, so it is given with the example reference and the client computes nothing. Row 231's kit fixes and row 232's names were used, not rebuilt.

**Deviations.** None recorded beyond the design note.

**Left for later.** The integrator runs uicheck as in runbook section 16; the owner looks at 375 and 1280 px. Row 229 (navy and cream) and 235 follow. No follow-up row added. Process Workflows, operations and the two Word guides do not describe these screens, so none changed.

## Portal navy and cream (2026-11-11)

**Built (row 229 `portal-navy-cream`, design `docs/design/portal-navy-cream.md`).** The portal's colours become navy and cream with orange for what must stand out. Colours only: the tokens in `frontend/src/app/globals.css` and every stray colour code in the component styles (some 90 frontend files), with orange fills carrying navy text and due soon moved to ochre. Alongside: the kit's `Notice` tones (`info` the default, `success`, `warning`; K7), `alertTone` giving the alert badge its colour by meaning (hearing alerts by date band, recommendations navy; A1, colour only), one recommendation tone on every screen (`ScoreBadge` solid navy for high, outlined for medium; C4), the one orange headline tile (the Files With Me `Kpi`, orange only while above 0), white fields on cream, and thin orange marks on cream in deep orange `#B4470C`. Proof: the layout signature test and its snapshot (`layout-signature.json`, taken from `main`'s CSS in the branch's first commit), extended contrast pairs in `tokens.test.ts`, `navyCream.test.tsx`, and a uicheck boxes mode with `npm run boxdiff` comparing every box of every route, state and width between `main` and the branch. The approved samples are kept as the visual reference in `docs/design/ui/navy-cream/`. Frontend and docs only; no API change, no migration.

**Decisions and reasons.** The owner approved the design on 10 Nov 2026 with the recommended answers: the phone drawer stays cream; Files With Me is the one orange headline tile; thin marks on cream use `#B4470C` to meet WCAG 3:1; no solid navy row button variant in this row. Nothing may move: new colour rules use paint-only longhands so the layout signature stays unchanged and the box comparison must show no moved, missing or extra box. The row also carries the colour-meaning findings of the portal review (K7, A1, C4), approved by the owner.

**Deviations.** Eight, listed in the design note's Deviations: the info notice tone uses `--action-soft` with a `--border` line and no new token; A1 changes colour only, not words or layout; fields take the white `--field`; `.secondary` and the menu path get their own colour rules; the layout signature normalises multi-colour backgrounds to one value and can regenerate with `UPDATE_LAYOUT_SIGNATURE=1` for a later row that changes layout on purpose; boxes mode pins the fixtures' clock (`UICHECK_CLOCK`) as well as the page's; `boxdiff.ts` runs on Node's type stripping; the complete reference file set was copied unchanged.

**Left for later.** The integrator runs the box comparison on a private network (design note, Verification; runbook section 16) and hands the owner the before and after screenshots; the owner's browser check follows the deploy. Motion (toast, sliding switch, menu hover slide) is row 235 `portal-motion`. A solid navy row button variant is not scheduled. The review's other A1 suggestions (counts by kind, other filters) are left unless the owner asks. No follow-up row added.

## Design approval: portal-motion (2026-11-11)

- 2026-11-11 — portal-motion: approved by the owner as written (docs/design/portal-motion.md): the toast for confirmations (6 s, pauses on hover or focus), the sliding switch thumb in the kit, the 4 px side-menu hover slide by transform; no layout change.

## Portal motion (2026-11-11)

**Built (row 235 `portal-motion`, design `docs/design/portal-motion.md`).** Three transitions of the approved navy-and-cream sample, frontend only. (1) A kit confirmation toast (`ToastProvider`, `useToast()` in `components/ui/feedback.tsx`; `PortalShell` hosts it): confirmations of actions just done on shell pages call `toast(...)` in place of an inline success notice, with the words unchanged; text-only toasts close after 6 seconds and pause on hover or focus; a toast with a link (Case Claim's Open Case Page) stays until closed; Close Message button, Escape, one toast at a time, a polite hidden live region, no focus taken; it sits above dialogs and, on phones, above the bottom bar and any Save bar. The flash (`lib/flash.ts`) is now shown as a toast on the next page and `FlashNotice` is removed. (2) The kit `SegmentedSwitch` slides one thumb under the chosen option, through the shared `useSlidingMark` hook that `Tabs` now also uses. (3) The side-menu hover slide. All within the motion tokens and the reduced-motion fallback (appear and disappear in place; reading time unchanged). Tests: `toast.test.tsx`, `toastGuard.test.ts` (allow-list of inline notices), `motionRules.test.ts`, `motion.test.tsx`, `ui.test.tsx`, shell and dashboard tests; three uicheck toast and switch states and a box comparison that skips motion layers.

**Decisions and reasons.** The owner approved the design on 11 Nov 2026 as written. 6 s in place of the sample's 3.2 s so a sentence naming a case number can be read, with a pause for WCAG 2.2.1. Errors, warnings and information notices stay inline because they describe the page. Amends portal-navy-cream decision 12 (toast, pill and menu slide were left out there) and portal-workflow decision 6 (where the flash is shown, not what it says). No animation library and no bounce.

**Deviations.** Nine, in the design note's Deviations. Chiefly: Start Collecting's message stays inline because its dialog stays open, so 25 call sites became toasts, not 26, and it is the fourth allow-list entry; the claim notice's rule was in `inbox/inbox.module.css`; the toast returns focus to where it came from when closed with focus inside; `renderWithClient` now wraps in `ToastProvider` and tests read toasts with `toastStatus()`.

**Left for later.** The integrator runs uicheck as in runbook section 16 and the owner looks at the toast, the switch and the menu at 375 and 1280 px after deploy. The sample's other motion (staggered entrance, tile lift, claimed pop, pulsing badge) is not built; each would be its own row. No follow-up row added. No migration, so `docs/schema/schema.md` is unchanged. Process Workflows, operations, `.env.example`, team README and the two Word guides do not describe confirmation notices or motion, so none changed.

## Design approval: control-spacing-sweep (2026-11-12)

- 2026-11-12 — control-spacing-sweep: approved by the owner as written (docs/design/control-spacing-sweep.md), with backlog rows 246 `toast-link-persists` and 247 `toast-repeat-announce` folded in (owner, 12 Nov 2026; both parked): the owner's three screenshots and the 44 items of the 11 Nov sweep fixed in the kit (fields never wider than their space, 200 px filter columns, the button group and segmented switch across two columns), the case rail one button per line (amends portal-screen-fixes-work decision 17), the Audit log quick periods as chips (amends portal-ui-polish-2 decision 23), every focus-trapping overlay closing the toast (amends portal-motion decision 4), every toast announced, four uicheck kinds (overlap, text-overrun, tight-gap, split-group) and a 1024 px width.

## Control spacing and overlap sweep (2026-11-12)

**Built (row 245 `control-spacing-sweep`, rows 246 and 247 folded in; design `docs/design/control-spacing-sweep.md`).** Frontend only: no migration, no API change, no schema change. (1) Kit fixes for the owner's three screenshots of 11 Nov 2026: kit fields and the Office Picker fit their grid cell; Filter Layout B's grid is a size container whose data-wide items (the actions cell, the segmented field) span two tracks; the segmented switch hugs its options; the CheckField hint on Reports (List the Cases) sits under its own field; the select's title names its whole choice. (2) Screen fixes from the 44-item sweep: Data Collection's order form wraps, the case rail's button groups stack full width, the Audit log's quick periods are chips, Enter Date is an actions column, the calendar's month navigator is one group, the claim modal footer stacks on phones. (3) Row 246: the Case Claim toast closes when a case modal opens. Row 247: every toast is announced, including a repeat of the same text. (4) Four new uicheck kinds in `frontend/e2e/checks.ts` (`overlap`, `text-overrun`, `tight-gap`, `split-group`), each with a self-test, a 1024 x 768 width in the config and a fourth column on the contact sheet, and the state "toast closed by the case modal". The run on temporary images (runbook section 16): 177 routes and states, 569 screenshots, 0 findings; Playwright 841 passed, 11 skipped.

**Decisions and reasons.** The owner approved the design on 12 Nov 2026 as written, with rows 246 and 247 folded in. The cause was one: Filter Layout B's 180 px tracks with `min-width: 0` that three controls could not shrink into, so fixing the kit fields once cures every screen using them. The detectors of the 11 Nov survey became permanent uicheck kinds so the fault cannot return unseen. 1024 px was added because the owner's faults show in full there and only mildly at 1280 px.

**Deviations.** Seven, in the design note's Deviations. Chiefly: the tracks stay 180 px (measured right zone about 382 px at 1024 px, so 200 px tracks would have dropped to one column) with the container rule at 372 px; the kit `Modal` scrolls as a whole below 820 px (the stacked footer made Claim unreachable on a 375 x 812 phone); the 1024 px width found three more faults fixed here (user-type filter row group, the cause list's card layout up to 1099 px, `DataTable` re-fitting when its table grows later); the kit `Chip` and `Badge` carry `data-ui` markers; the layout signature was regenerated.

**Left for later.** `docs/team/definition-of-done.md` still names the widths as 375, 768 and 1280 px; 1024 px is to be added when the integrator next edits it. The integrator runs the Compose-free uicheck as in runbook section 16 and the owner looks at Case Inbox With Me and Reports at 1024 px after deploy. No follow-up rows.

## Designation codes renamed (12 Nov 2026)
- Owner, 12 Nov 2026: seven seeded designation codes renamed, names unchanged: `ACS` → `ADDL_CS`, `PS` → `PR_SECY`,
  `CS_SEC` → `COMM_SECY`, `SEC` → `SECY`, `DS` → `DY_SECY`, `JS` → `JT_SECY`, `US` → `U_SECY`. `DESIGNATIONS` in
  `services/seed.py` carries the new codes, so `seed` never re-adds an old one and a fresh database starts with them.
- The dev database was changed once by a single SQL transaction (code only, by id, refusing a taken code), with one
  `designation.update` audit row per designation, `before` / `after` holding the code. The code stays immutable in the
  application (offices-admin); this was a one-off owner request, not a new Edit Code function. Memberships and audit
  rows point at the designation by id or keep the name as text, so nothing else changed. The note above that `CS_SEC`
  is seeded is superseded by `COMM_SECY`.
- Correction, 12 Nov 2026 at 12:40: the deploy's `init` seed ran with the new list before the rename and added seven duplicate designation rows. They were unreferenced and, with the owner's approval, deleted (a one-off exception to "deactivated, never deleted" for seed artefacts that no record pointed at); the rename then ran as planned. For any later rename of a seeded code: rename the rows before the deploy whose `init` carries the new list.

## Design approval: signin-gold-emblem (2026-11-12)

- 2026-11-12 — signin-gold-emblem: approved by the owner as written (docs/design/signin-gold-emblem.md), from the owner's mock `docs/design/ui/aslms-login-emblem-mock-v2.html`: the gold Lion Capital turning on the navy panel with the Assamese line and the motto, a Pause / Play button (WCAG 2.2.2), the form-side brand row removed, self-hosted Noto Serif Bengali and Devanagari on the public pages only, gold tokens; pausing shows the still front face and is remembered in the browser. Amends portal-ui-redesign decisions 21 and 26. Built before row 238.

## Design approval: rolling-case-refresh (2026-11-12)

- 2026-11-12 — rolling-case-refresh: approved by the owner (docs/design/rolling-case-refresh.md) after one revision the same day: case details always first, then order PDFs (the draft's priority 52 for new order PDFs declined; the 24 Oct 2026 order stands). Row 220 folded in (hearing follow-ups at 3, 7, 14 and 30 days, the revived-priority fix; its 8-week slice dropped). Every pending case fully refreshed at least weekly from a 22:00 IST nightly job, claimed cases first, then unclaimed; a levelled quota refreshes a few cases early while the Sunday clump evens out (decision 4, approved); the Sunday sweep keeps only first fetches and missing orders; a second worker slot `worker2` for every court kind except Current Status; `ROLLING_REFRESH_DAILY_MAX` default 12,000. No migration.

## Case research plan (owner, 12 Nov 2026)

- **Aim.** Every case's details and orders available to an AI for case research: find similar cases, answer questions across all orders, keep a summary of each case, write precedent notes.
- **Where.** Local first, inside ASLMS on the Government's own servers; when SourceTrace's API arrives (row 36), the same material goes there through the existing connector (`integration/sourcetrace/connector.py`, `services/sourcetrace_ingest.py`), and row 36's design decides whether the parsed sections and case sheets go too.
- **Allowance extended.** The owner's rule of 27 Oct 2026 (the local model for Case Assistant questions only) now also covers embeddings, case summaries and precedent notes: still local only (Ollama, never inside the backend; `no_local_model` fatal), court information only (orders, permitted court filings, NAPIX case details), never notes, file remarks, internal documents or drafts. This amends the "Not covered" list of `docs/design/assistant-ollama.md` (summaries, embeddings, vector search) and, with row 251's design, the schema's "not carried over" line for pgvector and chunk tables.
- **Summaries.** Claimed cases first, refreshed on a new order; any other case on first open or request.
- **Order pattern (12 Nov 2026, 5 orders read, 3,000 measured).** Orders follow the court's template: page markers, CNR, court header, case number, cause title with addresses, advocates with counsel codes, optional linked case, coram, heading and date, numbered body, sign-off and the trailer `Comparing Assistant`. Interim orders are 97% of orders with a median 68% header and about 600 chars of body; judgments a median 26,900 chars with 8% header; about 7% off-template. Hence: parse into sections first and index only the body; parties, advocates and coram stay as the structured NAPIX data.
- **Rows and order.** 250 `order-sections` (rule parser, no AI), 251 `research-index` (Ollama embeddings, pgvector, hybrid search), 252 `similar-and-summaries`, 253 `precedent-notes`, built one at a time after row 189, each with its own design for approval.
- **Chunking by structure, not token size (owner, 12 Nov 2026).** Interim order bodies stay whole; judgments split into their parts by whole paragraphs; a context line from the held data on every chunk; match at paragraph level and give the model the surrounding part; outcome, directions, acts and cited judgments extracted by rules as filters; identical routine bodies indexed once; token size only the embedding model's input cap; AI-written chunk context for judgments only if row 251's test shows it helps. The Orders tab's "What the Order Says" shows the parsed body and, for judgments and final orders, the extracted facts and part links (row 250), and later an AI summary (row 252).
- **Traceability and no wrong citations (owner, 12 Nov 2026).** Every derived row keeps its chain back to the order, the stored PDF (by SHA-256), the verbatim NAPIX answer and the case, with page and character offsets and the parser and model versions; a changed PDF re-parses and replaces, never deletes. Answers, summaries and precedent notes are checked on the server sentence by sentence: exact quotes, a citation on every factual sentence, and the dates, numbers, case numbers, names and outcomes found in the cited text; failing sentences are removed with a note and an answer whose main point fails is withheld; citations open the PDF at the page with the passage highlighted. A summary knows its sources and shows itself out of date when they change. A wrong reading of correctly quoted text cannot be caught by rules, so AI text stays labelled and its sources are always shown. No NAPIX call is made by any research row: they read only stored data.
- **Documented with a worked example (owner, 12 Nov 2026).** Each research row (250 to 253) adds its part to the Software Documentation: a section in chapter 6 "Case research: how orders and case details are used" and "Annexure E. Worked example: one order from text to answer", using one real order with party names and addresses masked, shown parsed, chunked, indexed, searched and cited; plus the owner's plain-words explanation in `docs/ASLMS_Process_Workflows.md`. The scribe treats it as part of each row's definition of done.

## Owner checks (12 Nov 2026)

- Passed in the owner's browser: row 229 (navy and cream colours), row 235 (toast, sliding switch, menu hover), row 245 (Audit Log filters, Reports Pending Actions, With Me switch), the designation code rename (Administration → Designations and the audit rows), and the older checklists of rows 53, 124, 141, 195 and 128 (closed as done).
- Filter boxes: the owner finds the row 245 result fine; the further tightening (From and To side by side, shorter hints with an info icon) is not wanted.
- Row 233 P6 (case tabs into More): the owner checked the three cases with the most hearings at full and narrower widths, 12 Nov 2026: More appeared and works. Closed; the case page keeps `overflow="more"`.

## The gold Lion Capital on the sign-in frame (2026-11-12)

Row 249 `signin-gold-emblem`, design `docs/design/signin-gold-emblem.md` (approved by the owner 12 Nov 2026). Frontend only: no table, API, job or migration, so `docs/schema/schema.md` is unchanged.

**What was built**
- `AuthFrame` (sign-in, code, reset and first-sign-in pages) shows the Lion Capital in gold at the top of the navy panel: a new `GoldEmblem` component, the cut-out `frontend/public/brand/assam-emblem-capital-mask.png` served by the portal, drawn by a CSS mask and a gold gradient, turning about every 10 s as a two-sided coin, with a halo and a floor shadow. "অসম চৰকাৰ" above and "सत्यमेव जयते" below, in gold and not turning (texts in `messages.ts`); "Government of Assam" and the portal's full name to the right behind a thin gold divider.
- A Pause / Play button (icon only on phones) stops the turn, the sheen, the floor shadow and the gold sweep of the text lines (WCAG 2.2.2, GIGW). The choice is remembered in the browser. Under `prefers-reduced-motion` the emblem is still and there is no button.
- The brand row above the form is removed so the emblem appears once; headings stay. Phones (under 820 px): a small emblem beside the title, the Assamese and Hindi lines hidden.
- Gold, glow, wash and emblem-shadow values are tokens in `globals.css`; Noto Serif Bengali and Noto Serif Devanagari are self-hosted (`@fontsource` packages, `font-src 'self'` kept) and loaded only on the public pages.
- Tests: `frame.test.tsx`, `frame.css.test.ts`, the layout signature (`layout-signature.json`), `motionRules.test.ts`, `proxy.test.ts`, and uicheck states for the emblem's motion and fonts.

**Decisions and deviations**
- Pausing shows the still front face (the same as reduced motion), not a freeze in place as in the mock, which could stop on an unreadable edge-on sliver; the owner approved this with the note.
- Three more colour tokens (`--gold-wash`, `--gold-glow`, `--shadow-emblem`) and spacing from the scale, because the colour and spacing guards allow no literals; `.lockupImage` removed from `shell.module.css` as dead code; uicheck gained a `public` state flag and a "/ (no sign-in fonts)" check at 1280 px; the Noto fonts are required only from 820 px up (design note, Deviations 1 to 5).

**Left for later**: the owner's browser check of the sign-in pages at 375, 768, 1024 and 1280 px; the full Compose uicheck run is the integrator's.

## Design approval: assistant-ollama-work (2026-11-13)

- 2026-11-13 — assistant-ollama-work (row 189): approved by the owner as written (docs/design/assistant-ollama-work.md), with the eight owner checks as proposed: the case page Assistant for one case (This Case only, an Open the Assistant link); the sidebar Assistant with My Work, My Cases and All Court Orders tabs in the address; twelve fixed work questions (the nine of assistant-ollama decision 20 re-mapped, plus claimed_by_me, department_claimed, awaiting_claim) each run through its screen's service with the asker's rights and guard; ASLMS writes the answer from fixed templates (count first, at most 25 rows), the model only chooses the question with a keyword fallback and never a 503; Ask in My Work offered, never automatic; My Work unavailable in sourcetrace mode; one migration adds `my_work` to `assistant_scope`; `ASSISTANT_WORK_ROWS`. Amends assistant-ollama decisions 4, 14, 18 and 20 to 23. Built after row 238.
- 13 Nov 2026 (fix): Alpine 3.23 replaced `postgresql16-client 16.15-r0` with the patch release `16.16-r0` and withdrew the old version, so a fresh build of the PgBouncer image failed in CI (local builds still used the cache). `infra/pgbouncer/Dockerfile` now pins `postgresql16-client=16.16-r0` (checked with `apk policy` on `alpine:3.23.3`; `pgbouncer=1.25.1-r0` unchanged). The client still matches the server's major version (the server image stays `postgres:16.15`).

## rolling-case-refresh: nightly 7-day refresh, hearing follow-ups and a second worker slot (2026-11-13)

Backlog row 238 (row 220 points 2 and the revived-priority fix folded in). Design: `docs/design/rolling-case-refresh.md`, approved by the owner 12 Nov 2026 as revised the same day. No table, column or migration; `docs/schema/schema.md` records the new `fetch_queue` priorities and `job_runs.job` values.

**What was built**
- The 22:00 IST job `nightly-refresh` (`schedules`, `tracking`; `aslms daily-cycle nightly`, with `--dry-run`): first the hearing follow-ups, then every fetched case not disposed whose last full record is 7 or more IST dates old, oldest first, claimed cases (an active primary ownership) before unclaimed ones. Priorities: 50 follow-ups (with the status-change re-fetch and the Sunday first fetches), 56 claimed and 57 unclaimed due cases, 58 and 59 the same refreshed early. Order PDFs of pending cases stay at 60 (disposed at 80): case details first, then order PDFs (owner, 12 Nov 2026).
- Hearing follow-ups (`tracking.followup_condition`, one function so row 221 can reuse it): a case whose court `last_hearing_date` H is 3 to 37 days back and has no stored order dated on or after H is re-fetched at steps 3, 7, 14 and 30 days, any full record on or after a step's day satisfying it.
- A levelled night quota `max over k of ceil(N_k/(k+1))` and a safety cap `ROLLING_REFRESH_DAILY_MAX` (default 12,000; 0 switches the job off, follow-ups included). A routine row is ended with no court call when the case was refreshed after the row was queued (`fresh_since_queued`). A case whose `dossier` row failed in the last 7 days is left out.
- The four system refresh callers (status-change re-fetch, follow-up, routine refresh, Sunday first fetches) revive a finished row `as_new`, so the revived-priority quirk (44/45) is gone for them. The Sunday 02:00 job now queues only never-fetched cases and the missing-order retry (at 60, only the retried orders).
- A second worker slot: Compose service `worker2` (`aslms queue-worker --slot second`, every NAPIX kind except `status_batch`), with its own `job_runs` passes `queue-run-second` and its own repair set. `BUDGET_WORKER = 2` (6 + 2 + 1 + 3 + 4 = 16 of 20); gauge `aslms_worker_slot_alive_timestamp{slot}` and alert `WorkerSlotStalled` (promtool-tested); System Health's Queue worker check names both slots.
- Automatic Collection shows the 22:00 row with its facts sentence (`pending`, `not_refreshed_7d`, `heard_waiting`) and the Sunday row's new wording. `ROLLING_REFRESH_DAILY_MAX` in the example environment file; runbook `docs/operations.md` (services table, every stop list, `WorkerSlotStalled`, `pool-check --holders 9`).
- Tests: `backend/tests/db/test_rolling_refresh.py`, `backend/tests/unit/test_rolling_refresh_unit.py`, additions to the ops-metrics, service-check, tracking, preflight, Compose and plain-schedule suites, `infra/prometheus/rules.test.yml`, and the frontend collection test.

**Decisions and reasons**
- The 7 days count IST dates, so a case refreshed at any hour on Monday is due the next Monday night and never waits 8 days.
- The one marked deviation: a few cases of age 4 to 6 are refreshed a day or two early when a clump is coming (the Sunday sweep left the dev cases on three dates, which would put about 19,000 on one night every week). In a steady state nothing is early; the 7-day guarantee is untouched.
- New order PDFs were drafted at 52 (ahead of the routine refresh); the owner declined, so they stay at 60 and are fetched once the night's rows are done (about 05:00). `worker2` still moves them while `worker` waits on Current Status.
- The slot is a second Compose service, not two loops in one process or `--scale` (the call recorder and the job names are per process).

**Deviations recorded by the developer** (design note, Deviations 1 to 8): the Sunday retry raises only the orders it turned back to pending; cap 0 switches off follow-ups too; two test names follow decision 11; the nightly counters carry `due` and a dry run returns `dry_run: true`; with `NAPIX_ENABLED=false` a slot claims cause-list days only; a slot with no sign shows "never"; `pool-check` default holders are slots + 3; follow-ups are queued oldest hearing first.

**Documents changed**: `docs/ASLMS_Process_Workflows.md` (sections 2.2, 2.4, 2.6, 4.1, 6 and the header), the Software Documentation (version 1.7) and the Hosting Guide (version 1.4), both regenerated.

**Left for later**: the contents page numbers of the two regenerated guides were not re-checked on a rendered copy (row 255); the owner's live checks after deploy (design note, Verification 3 to 9); row 221 reuses `followup_condition`.


## Departments follow the Assam State Portal (owner, 13 Nov 2026)

- **The list.** The portal's departments follow https://assam.gov.in/departments-list: 56 departments and about 160 offices under them (compared with the portal's offices on 13 Nov 2026). There is no "Secondary Education" department on that list, so the existing `SEC-EDU` "Department of School Education" is corrected to the School Education naming (proposed `SCH-EDU`). Office codes are immutable, so row 257's design checks the impact and proposes a one-time audited fix.
- **Office types approved.** Board / Corporation, Statutory Authority / Commission, Society / Mission / Project, Institution, Local Body and Autonomous Council are added; Directorate is widened to Directorate / Commissionerate; Unit stays.
- **Bulk creation from a workbook.** The owner fills a workbook with dropdowns (departments, offices, codes, office types, department heads, first department administrators and optional office heads). It is kept outside git because it holds officers' personal details. Claude checks every row and lists the problems, then creates the offices and logins in one audited run through `aslms offices import` (row 257), not one by one in the portal. Passwords are never collected; a new login gets the set-password e-mail. The owner adds and changes the codes.

## State Insights (owner, 13 Nov 2026)

- **Place.** A new Insights page under Oversight (Insights, Reports, Audit Log). Today's Dashboard stays the home page for each person's and department's work; Insights answers "what is the state of our litigation and where are the problems".
- **Shape.** Agreed on the mock built from the dev data: cross-filtering on every chart with no tabs; no writ / criminal / civil chart (kind of case covers it); a Pending / Disposed / All switch; next-hearing and From / To date filters; a case list at the bottom with status, who has the case ("Not Claimed by Any Department" when nobody does) and the next hearing in the row 190 colours; accountability charts (action status, compliance, offices holding overdue files, department scorecard).
- **Export.** The filtered list as Excel or PDF with selectable fields, the owner taking the proposed default fields; audited, only cases the viewer may see, never notes or internal documents; PDF capped at about 2,000 rows.
- **Eight decisions, the owner's defaults.** State-party cases by default with a switch for all; interlocutory applications inside their main case; three department bands (Claimed, Likely, Named or by counsel code) never added together; posts, departments and original writs read from order text by rules with row 250, no AI; subject groups drafted for the owner's review and editable by the Super Administrator; Recharts as the one chart library; two grantable functions View State Insights and View Department Insights (State Oversight; Department Head and Department Administrator), scoped on the server; "named in the cause title" as a new recommendation signal that never assigns a case.
- **Order.** Row 258 `state-insights`, after rows 250 and 257.

## Owner check of the sign-in page (13 Nov 2026)

- Row 249 (the gold Lion Capital on the sign-in frame) passed in the owner's browser on 13 Nov 2026.

## Build order (owner, 13 Nov 2026)

- After row 238: 257 `offices-import` (waits for the owner's workbook; its design can be approved before), 189 `assistant-ollama-work`, 250 `order-sections`, 258 `state-insights`, then 251 to 253, then the rest of the order as before, ending with 192 `scale-out-load-test`.

## Design approvals (14 Nov 2026)

- 2026-11-14 — offices-import (row 257): approved by the owner (docs/design/offices-import.md) with the three recommendations: a department with no head yet only through the import, shown with a No Head Yet badge (a deviation from the owner's answer of 26 Oct 2026, now approved); SEC-EDU keeps its code and is renamed "School Education" (option A; the owner puts SEC-EDU in that workbook row's Code cell); head and admin of one department must be different people (the workbook's Read Me is wrong on this). The build needs no filled workbook; the trial run and the apply wait for it.
- 2026-11-14 — state-insights (row 258): approved by the owner (docs/design/state-insights.md) with the nine recommendations: split into three rows (258 backend, 259 `state-insights-portal`, 260 `cause-title-signal`), built after row 250; the 15 subject groups of docs/design/state-insights-subject-groups.md with the three service groups kept apart; the State-case bases officer, title and writ added; interlocutory applications out of the figures with "Applications Pending: n"; NJDG age bands as in the Pending Cases report; Due Soon = the dashboard's 2-day setting; export limits PDF 2,000 and Excel 100,000 rows; signal weight 0.600 inside the possible band; groupings edited by the Super Administrator only, cause-title names mapped by department admins. Row 250's design exposes the cause-title span, the linked-case entries and the layout flag.


## Offices import and the six new office types (2026-11-14)

Row 257 `offices-import`, design `docs/design/offices-import.md` (approved by the owner 14 Nov 2026), branch `feature/offices-import`, migration 0036. Built and reviewed; the owner's filled workbook is needed only to run the import, so the trial run and the apply have not been done.

**What was built**
- **Six office types** in `ref_office_kind` by reference-data migration 0036 and the seed: `board_corporation`, `statutory_authority`, `society_mission`, `institution`, `local_body`, `autonomous_council` (sort 41 to 46, each with a description). `directorate` is relabelled "Directorate / Commissionerate" only while it still reads "Directorate". No table, column or grant change. The downgrade refuses while an office uses one of the six.
- **Placement and tier.** Each new type sits under a department only; a Unit may sit inside any of them. They are delegable (a department administrator may create them in their own department), sit at the directorate tier and are not Department-tier, so visibility, claims and matching are unchanged.
- **Server-driven kinds.** `GET /reference/labels` `office_kinds` gains `description` and `parents`; the New Office form offers only the kinds its parent accepts and shows the description; the Watchlist picker takes its kinds from the labels.
- **Office codes are 2 to 17 characters** (`OFFICE_CODE_RE`, `OfficeCreateIn.code max_length=17`), because `ref_no` is `varchar(40)` and a longer code would make the first note, document or transfer from that office fail; `REF_NO_RE` now accepts hyphens and codes up to 20 characters.
- **`aslms offices import FILE|- [--apply --expect FINGERPRINT] [--no-welcome]`** (`services/offices_import.py`): reads the workbook (openpyxl, with defusedxml, both added to the lock; 5 MB cap), dry run by default listing errors (block the file), notices, rows left out or waiting, the plan and a 12-character fingerprint; `--apply` needs the matching fingerprint and writes everything in one transaction, audited as `office_import.applied` with the run's user agent. Existing offices are matched by code (renamed to the workbook's name; a different kind or parent is an error), existing logins are reused and never changed, no password is read. Exit codes 0 to 5.
- **Welcome e-mail** "Your ASLMS Sign-In Is Ready" to each new login after the commit (no password, code or token; audited `user.welcome_sent`); `aslms users welcome --pending|--email`. `--apply` refuses before any write when mail is not ready.
- **No Head Yet**: a department whose five Head cells are all empty is created without a head through `create_office(allow_no_head=True)`, which only the import passes; the office tree and page show a No Head Yet badge. `aslms users create --no-office` and the portal forms are unchanged.
- **Workbook privacy.** `*.xlsx`, `*.xlsm`, `*.xls` in `.gitignore` and rule `spreadsheet` in `repo_policy`; the runbook feeds the file on standard input; the listing masks e-mails and never prints names or mobiles. Runbook `docs/operations.md` section 24.

**Decisions and reasons**
- Owner's three choices: a department with no head only through the import (a deviation from the owner's answer of 26 Oct 2026, now approved); SEC-EDU keeps its code and is renamed "School Education" (option A; the workbook's Code cell is set to `SEC-EDU`); head and admin of one department must be different people, because the one-membership-per-department rule already says so (the workbook's Read Me is wrong on this).
- New types are under a department, not Department-tier, so the plan's three tiers and recommend-and-claim are untouched.
- The import is a command-line tool only; changing an existing department's head or admin stays with Head Change and the swap.

**Deviations from the design note (smallest choice where it was silent)**: problem code `parent_unknown`; a partly filled person is an error only where a needed cell is empty (`head_partial`, `person_incomplete`; mobile optional with a `no_mobile` notice); Include? other than Yes or No makes the row wait; placeholder cells recognised by brackets, four X's or an ellipsis; only seven kinds carry a description; `POST /admin/offices` answers 422 for a code over 17 characters before the service message; `users.send_welcome` takes the acting Super Administrator; the dry run also needs the Super Administrator (exit 5). Full list in the design note's Deviations.

**Left for later**: the owner's filled workbook, then the trial run, the owner's fixes, and the real run (row 257 stays a deployment step: back up, migrate 0036, `init` seed, rebuild). A portal screen for the import is out of scope.

## The Case Assistant split by purpose, and My Work (2026-11-14)

Row 189 `assistant-ollama-work`, design `docs/design/assistant-ollama-work.md` (approved by the owner 13 Nov 2026), branch `feature/assistant-ollama-work`, migration 0037 (`assistant_scope` + `my_work`; not yet applied to the dev database). Round 2 of the local-model Case Assistant.

**What was built**
- **The case tab is about its own case** (`scopesFor("case")` is This Case only): no scope switch, and under the question box "For questions across your cases, about your own work, or across all court orders, open the Assistant." with the link "Open the Assistant". The server is unchanged: `my_cases` and `research` stay valid scopes from any client.
- **The Assistant page has three tabs** in the address (`/assistant?tab=my-work`, `my-cases`, `court-orders`) from `GET /assistant/status` `scopes`; My Work opens first when offered (ollama and preview modes), else My Cases; each tab lists its own conversations; switching tabs asks nothing again. My Cases and All Court Orders conversations started from a case page were always stored without a case and are listed there; nothing is migrated.
- **My Work: twelve fixed questions** (`services/assistant_work.py`, registry `WORK_QUESTIONS`): pending actions, files with me, sent by me, my hearings, listed tomorrow, my due dates, unread alerts, new orders, needs attention, and the owner's three claim questions `claimed_by_me` (the My Cases tab's "Claimed by Me" cases: the department's active primary row claimed by the asker or reached by a transfer the asker accepted), `department_claimed` (Case Inbox → Department, every row for a whole-department reader, "that you can see" otherwise) and `awaiting_claim` (Case Claim → Recommended, with `cases.claim` in that department). Each runs the screen's own service as the asker in a read-only session with a 10 s statement timeout; three services gained one optional period keyword each (`custody.sent(since=)`, `inbox.claimed(claimed_since=)`, new `my_cases.claimed_by_me(since=)` with `my_conditions(claimed_since=)`), unchanged without it.
- **The answer is written by the server**: the count first ("You claimed 14 cases in the last 30 days."), at most one detail sentence, the shown line, then at most `ASSISTANT_WORK_ROWS` (25) rows stored as `work_row` citations holding allow-listed fields only; the text names no case. A row whose case the reader can no longer open names nothing, and the text stays.
- **The model only chooses**: one tools call (`OllamaConnector.choose_work`, twelve functions, `num_ctx` 4096, at most 10 s) after `try_admission` with a 5 s slot wait; no valid choice, or a model loading, busy or down, falls back to the keyword table at once, so My Work never answers `assistant_loading`, `assistant_unavailable` or `assistant_busy`. No wording call. Preview mode uses the keyword table alone, with the same answers.
- **"Ask in My Work"**: a My Cases or All Court Orders answer whose question the keyword table maps to a question the asker may ask is flagged `suggest_work`; the portal offers the button, which asks the same question in a new My Work conversation.
- API: `scope` `my_work` on `POST /assistant/ask` (422 `scope_unavailable` in sourcetrace mode, 422 `scope_mismatch` with a case), `work_questions` on the status, `MessageOut.work` and `suggest_work`, `CitationOut.work`, `AssistantOpenOut.kind` `claim`. Audit: `assistant.answered` adds `work_question`, `work_params`, `chosen_by`, `choice_fallback`, `work_rows`, `work_total`, `departments`. `aslms assistant ask --my-work`; `aslms assistant check` prints six counts (`work_rows_out_of_rule`).

**Decisions and reasons**: the owner's directions of 12 Nov 2026 and the eight owner checks as proposed (approved 13 Nov 2026). Amends `assistant-ollama` decisions 4, 10 (the case tab's switch), 14, 18, 20, 21 (step 4, the wording call, dropped; the fallback widened to loading, busy and unavailable), 22 and 23 (the answer text stays when a row is hidden), as the design names them.

**Deviations** (the design note's "Deviations"): migration 0037; `open` keeps `{kind, href}`; `model_info` also stores `list_label` and `full_list_href`; week ranges Monday to Sunday; keyword phrases added for due dates; count-sentence variants for `all` and bands; `needs_attention` counts the whole attention list; office names read by code; `bench` and some `parties` empty where the service gives none; the software documentation's contents page numbers not checked against a rendered copy.

**Left for later**: the owner's live check with `ASSISTANT_MODE=ollama` (whether `qwen3.5:4b` returns `message.tool_calls`, recorded here then), the owner's browser check, the screen check on a private network, and the `migrate` step for 0037 after the merge.

## Owner check (14 Nov 2026)

- Row 196 `causelist-pdf-access`: View Cause List and the Original PDF per bench passed in the owner's browser on 14 Nov 2026. No browser check is left open with the owner.

## Design approvals (15 Nov 2026)

- 2026-11-15 — offices-import-followups (row 261): approved by the owner (docs/design/offices-import-followups.md): every row read whatever the stored sheet dimension; codes checked on every row including Include? = No and To Decide; a turned-off designation refused with `designation_inactive` when it would be used for a new membership; names over 200 characters refused (`bad_name`, `bad_designation`). Before the real import of the owner's workbook.

- 2026-11-15 — order-sections (row 250): approved by the owner (docs/design/order-sections.md) with its four confirmations: decision 1, the order reading by rules inside ASLMS rather than SourceTrace (a deviation from the plan, following the owner's "local first" of 12 Nov 2026); decision 12, the part named "Respondents' Submissions" in place of "State's submissions"; decision 17, the outcome values `partly_allowed` and `closed` added; decision 25, the wider masking in Annexure E (every personal name including judges', every address, and the CNR and case-number digits). Migration 0038.

## Offices import follow-ups, row 261 (2026-11-15)

Design `docs/design/offices-import-followups.md` (approved by the owner 15 Nov 2026). The four review advisories of
row 257. Only `backend/aslms/services/offices_import.py` changed (the `aslms offices import` command). No table,
column, migration, API or screen change; `schema.md` unchanged. The import has still not been run on the owner's
workbook.

**What was built**
- `read_workbook` calls `ws.reset_dimensions()` on both data sheets, so every row and column is read whatever
  dimension the file stores. Rows below a short stored range and columns such as Website are no longer dropped.
- A first pass, `_Checker.register_codes()`, checks every row's code for duplicates before the sheets are checked,
  including rows with Include? = No, To Decide or blank. When at least one row sharing a code is included, the first
  included row keeps the code and every other row gets `duplicate_code_in_file` (error). Clashes only between rows
  that are all left out are not reported. `check_code` keeps the format checks and no longer keeps `codes_seen`.
- A designation turned off in Administration is still matched (never re-created under a second code) but gives
  `designation_inactive` (error) when the run would create a membership with it (a head, an administrator or an
  office head). An existing, matched membership writes nothing and is not reported. An active match is preferred.
- A Department or Office Name over 200 characters is `bad_name`; a typed designation over 200 characters that matches
  no existing one is the new problem `bad_designation`. The `[:200]` cuts in the plan are removed (also on
  `NewLogin.full_name`), so a second run compares the text that would be stored and plans no rename and no empty
  `office.update` audit row, and no `_2` designation.
- `docs/operations.md` section 24 gains two lines under the dry run; the problem-code list in `offices-import.md`
  gains `designation_inactive` and `bad_designation`.

**Decisions and reasons**
- The duplicate-code error applies to a left-out row too: it costs the owner one cell, and without it an office
  naming its parent by that code can resolve to the wrong row in the same run.
- A turned-off designation is refused, not reactivated or used: no portal picker offers it, and reactivating inside
  a data load would hide an Administration decision.
- Names over 200 characters are refused, not cut: the portal refuses them (`max_length=200`) and a cut name never
  equals the workbook text.
- The fingerprint code is unchanged. A fingerprint printed by an earlier dry run may no longer match and `--apply`
  refuses it with exit 3; no real dry run had been approved, so nothing is lost.

**Deviations from the design (recorded in the design note)**
1. On the Offices sheet the long-name check sits where the empty-name check was, after the Include? skip and the
   parent lookup, so an office waiting with its parent gets no error for a cell of an undecided row; the row is still
   not planned and its code and type are still checked. On Departments it is the first check.
2. Each marked row's `duplicate_code_in_file` is added as that row is checked (`report_clash`), keeping the listing
   in row order and reaching rows that stop early.
3. `designation_inactive` and the one-per-department rule are both reported on one row; nothing is planned if either
   fires.
4. openpyxl 3.1.5 does not pad the tail for an oversized stored dimension (`A1:Z1048576`), so that case was not slow;
   its test stays as a guard (it counts rows yielded). The short stored range was the real fault.
5. `NewLogin.full_name` lost its `[:200]` too (already checked to 2 to 200 characters).

**Tests:** unit tests for stale short and oversized dimensions, code sharing (left-out/included in both orders and
both sheets, waiting, two included, only skipped, malformed reported once), inactive designations (refused for new,
active preferred, ignored for matched), 200-character names and designations; database tests (refused then accepted
after reactivation; a 200-character office name gives no rename on a second run; a 200-character new designation is
matched by the second run).

**Left for later:** the dry run and apply on the owner's filled workbook (row 257's steps); nothing new uncovered.

## Order sections: every court order read into its parts by rules (2026-11-15)
Row 250 `order-sections`, branch `feature/order-sections`, design `docs/design/order-sections.md` (approved by the
owner on 15 Nov 2026 with its four confirmation points). Migration 0038. Tests and review passed on the branch; not
yet merged or deployed.

**What was built**
- **Parser (no AI, no network, no database):** `services/order_parse.py` (the reader) and
  `services/order_parse_rules.py` (the patterns), the same pattern as `next_date_rules.py`. It reads
  `document_text.full_text` of a court order into header (CNR, case number, cause title, advocates, `Linked Case :`
  entries), coram, heading, date and author, numbered paragraphs with pages, and sign-off. Page markers, the stray
  `undefined` and the `Comparing Assistant` trailer are stripped and lines broken across pages rejoined; every span
  keeps its 0-based start and end offset into `full_text` (`src`) and into the cleaned body (`txt`). The parser never
  edits `full_text` and never raises on court text.
- **Table `order_sections`** (derived, one current row per order, migration 0038 with its five enum types: `order_layout`,
  `order_outcome`, `order_section_flag`, `order_section_replace_reason`, and the existing `order_kind` reused):
  cleaned body, paragraphs and parts as jsonb with page and offsets, tags, facts, flags, `body_sha256`, the PDF's
  `pdf_sha256`, the text's `text_sha256` and `parser_version`. Rows never change except to be marked replaced (a
  trigger enforces it); never deleted; no DELETE grant.
- **Service** `services/order_sections.py`: the batch reader, the job, the backfill, the live checks, the status block.
- **Job** `order-sections`, every 5 minutes at minute 3 (`aslms.order_sections_read`, scheduler process), batch
  `ORDER_SECTIONS_BATCH` (default 500, 1 to 5000, in `.env.example`); one `job_runs` row `order_sections`; failures in
  `source_failures` kind `order_parse`. No `fetch_queue` row, no NAPIX, SourceTrace or model call.
- **CLI** `aslms orders parse [--backfill] [--order] [--limit] [--batch] [--pause-ms] [--dry-run]`, `status`, `show`
  (`--text`), `checks`. The backfill is resumable, commits per batch and pauses between batches.
- **API (read-only additions):** `reading` on each order of `GET /cases/{ref}/orders`; new
  `GET /cases/{ref}/orders/{order_id}/sections`; `order_sections` block on `GET /admin/data-health` and
  `GET /admin/data-load/gaps`; `kind=order_checks` (with `check`) on the gaps route.
- **Portal:** "What the Order Says" on the Orders tab (cleaned body without the cause title, Procedural, Registrar
  Order, Judgment, Final Order and Common Order labels, the next-date sentence marked; for a judgment or final order
  the outcome, directions with time limits, acts, judgments cited and links to its parts that open the PDF at the page);
  "Order Reading Checks" under Problems and Fixes, Data Gaps.
- **Tests:** unit (`test_order_parse`, `test_order_parse_rules`, `test_order_sections_wiring`), database
  (`test_order_sections`, `test_migration_0038`, `test_api_order_sections`) and portal tests, over masked fixtures in
  `backend/tests/fixtures/orders/`.

**Decisions and reasons**
- Rules in ASLMS instead of SourceTrace for reading orders (the owner's "local first" of 12 Nov 2026), flagged below.
- Cross-checks (CNR, case number, order date, form against `orders` and `cases`) are computed when read and never
  stored, so they cannot go stale and nothing held is overwritten. Common orders (a PDF shared by several cases; 20,613
  on 15 Nov 2026, up to 64 cases on one) are labelled "Common Order", not errors.
- One current row per order; a changed PDF, a re-extracted text or a new parser version writes a new row and marks
  the old one replaced, so the chain section, order, stored PDF, verbatim NAPIX answer and case stays traceable
  ("I don't want you to cite wrong answers at all", owner, 12 Nov 2026).
- Parties, advocates and coram already held from NAPIX are not stored again, only their spans.
- Identical bodies are recognised by `body_sha256`, and procedural orders are tagged so research (row 251) can rank
  them low while the case history counts them fully.
- No audit row, event or alert: system work on derived data, as the next-date reader.
- For row 258: the cause-title span, the `Linked Case :` entries and the layout flag are stored as it needs.

**Owner's four confirmation points (approved 15 Nov 2026)**
1. Rules in ASLMS in place of SourceTrace (a deviation from plan sections 3.2 and 5.9).
2. The part is named "Respondents' Submissions", not "State's Submissions".
3. Two outcome values added: `partly_allowed` and `closed`.
4. Wider masking in the documentation's worked example: every personal name including judges', every address and the
   digits of the CNR and case number.

**Deviations from the design (recorded in the design note, Deviations 1 to 14)**
- A coram followed within four lines by the date counts as `template` with no heading (98.0% of 3,000 random dev
  orders template, against 87% on the literal rule; the note expected at least 92%).
- More measured layout variants; blank-line, hyphen and part rules; one parse per (document, order date, NAPIX kind).
- `fk_order_sections_replaced_by_id_order_sections` is `DEFERRABLE INITIALLY DEFERRED`.
- API shapes slightly wider than the note (`order_id`, `flags`; `form`, `printed` / `held` on a check row).
- Orders that keep failing come last (review finding): they fill only the room left in a batch, and the backfill ends
  when only failing orders remain, each listed in `source_failures`.
- API tests live under `backend/tests/db/`, as this repository keeps them.
- Measured read-only on 3,000 random dev orders (the dry run needs 0038): 98.0% `template`, 2.0% `whole`, 76% of
  interim orders procedural, no failure, about 3.2 s of parsing per 1,000 orders.

**Documentation written with this row (decision 25)**
- `docs/ASLMS_Process_Workflows.md` section 4.9 gains "How ASLMS reads an order".
- `docs/software-documentation/build.js` (version 1.9): chapter 6 section 6.5 "Case research: how orders and case
  details are used" and "Annexure E. Worked example: one order from text to answer", built on the masked fixture
  `final_directions.txt` (a masked copy of a real final order, run through the real parser; no unmasked name, address,
  CNR or case-number digit). The Annexure A job table gains the new job.
- `docs/operations.md` section 25 (deploy, backfill, checks); `docs/DB_STANDARD.md` section 0 derived list gains
  `order_sections` (no version change).

**Left for later**
- Deploy: `migrate` (0038), then `aslms orders parse --backfill` once (an estimate of one to two hours for about
  259,432 orders; the owner holds the deploy for a late-night window), then the owner's sample of 20 orders compared
  with their PDFs (design Verification 8).
- The Word guides' contents page numbers were not checked on a rendered copy (no PDF renderer on this machine; see row
  255); the new Annexure E page number in `TOC_PAGES` is an estimate.
- Row 251 `research-index` moves the Assistant to the bodies and chunks them; rows 252 and 253 extend the same
  section and annexure. The next-date reader still reads the whole text.

## Owner decisions (16 Nov 2026)

- Row 264 `order-sections-review-advisories` comes before row 258 `state-insights` (owner: "Yes fix it"): the `Linked Case :` spans of a `whole` reading must stop where the linked block ends, not run into the body, before Insights reads them. The fix bumps the parser version, so every order is read again (about 1 to 2 hours, no court call). Row 264 gets its own design note for approval first.
- The office `IT-SEMT-ASSAM` ("SeMT ASSAM") stays as it is in the data (owner). It is an office record the owner made, not text ASLMS writes; the rule that portal text, e-mails and documents written for others never name the agency still holds for everything ASLMS writes itself.
- District Court scope (row 224 onwards) and the production mail service: the owner will decide later.
- Row 225 `caveat-alerts` (caveat register and an alert when a caveat the Government filed turns into a case; the search matches only the caveator's name): build it last, as a feature update once the whole solution is built, and remind the owner then (owner). Row 218's point 1 was already decided on 3 Nov 2026 (option A, refuse Enter Next Date while a correction stands, and every change of the next date shown in the case history); no new decision.

## Design approvals (16 Nov 2026)

- 2026-11-16 — order-sections-review-advisories (row 264): approved by the owner (docs/design/order-sections-review-advisories.md) with its four confirmations: (a) decision 17 changes decision 25 of row 250, so the unmasked source order of Annexure E is never named by CNR or case number in the repository, the masked fixture being the named source; (b) decision 6, a changed text is re-read within a day by the 01:30 IST full check, not within 5 minutes; (c) decision 15, the new Orders tab labels "Text Could Not Be Read" and "Not Read Into Parts"; (d) Verification 2, rows 250 and 264 deployed together with one backfill at parser version 2 when this row is ready in time, otherwise row 250 alone first. No migration.

## Order sections review advisories: version 2 rules, a daily full check, isolated status, reading states (2026-11-17)
Row 264 `order-sections-review-advisories`, branch `feature/order-sections-review-advisories`, design
`docs/design/order-sections-review-advisories.md` (approved by the owner on 16 Nov 2026 with its four confirmations).
These are the eight review advisories of row 250, built before row 258 as the owner decided on 16 Nov 2026. No
migration, no new table, column or index. Tests and review passed on the branch; not yet merged or deployed.

**What was built**
- **Parser version 2** (`order_parse.py`, `order_parse_rules.py`): the last `Linked Case :` block of a reading with no
  coram ends at a heading, a judgment-date line or a coram marker, else at the end of its advocates run, else (past
  `LINKED_BLOCK_MAX_LINES`) is cut to its own line with no title. A page before the first printed marker is counted
  back by the form feeds between it and that marker, never below 1. Template readings keep the same linked spans as
  version 1 (a test on the fixtures). Every order is read again at the deploy; the version 1 rows stay as replaced.
- **The 5-minute job** (`order_sections.py`): each run takes only new orders (set 1) and readings below the parser
  version (set 4, skipped while the previous run's counter `version_clear` equals the version). One full check a day,
  in the first run at or after 01:30 IST, takes changed documents, changed texts, texts gone and the retries of failed
  readings. A changed text is found by the SHA-256 of `document_text.full_text` computed in SQL, in keyset pages of
  20,000 readings, not by timestamps. The gates travel in the `job_runs` counters (`version_clear`, `full_check_on`,
  `full_check`, `full_check_found`, `failures_resolved`). `aslms orders parse --full` runs a full check at once.
  An order that keeps failing logs its traceback once and one warning line a day after; a failure whose text has gone
  is resolved by the full check. `order_sections.src_text` returns a `src` span only when the text's hash still equals
  the reading's `text_sha256`; `aslms orders show` says so on a mismatch.
- **Data health isolated:** the order block is three parts (small indexed reads, `counts`, `checks`), each in a
  savepoint under `SET LOCAL statement_timeout` of `ORDER_SECTIONS_STATUS_TIMEOUT_SECONDS` (new, default 10, 1 to 60,
  in `.env.example`); a part that runs out of time is null and named in `timed_out`, so `GET /admin/data-health` always
  answers 200. `kind=order_checks` computes the checks once. The helper is `reporting_common.isolated`.
- **Reading states:** each `OrderOut` carries `reading_state` (`read`, `not_read_yet`, `scanned`, `text_failed`,
  `reading_failed`, `withheld`, or null with no stored PDF), decided on the server with the document rule first; the
  404 `no_reading` carries it too. The Orders tab shows "Not Read Yet", "Scanned, Not Read", "Text Could Not Be Read",
  "Not Read Into Parts", or the court's next-date sentence alone when withheld. Tests deny the document rule for real
  (one login, two memberships) on the list and the sections route.
- **Measurements** appended to `docs/design/order-sections.md` (citations per reporter over 266,824 orders, 260,177
  `template` and 6,647 `whole`, 5.2 s of parsing per 1,000 orders; linked blocks; pages; hashing 219,018 texts in 0.7 s).

**Decisions and deviations (design "Deviations", 1 to 13)**
- `LINKED_BLOCK_MAX_LINES` is 6,980, not 40: the longest coram-bounded linked block of a template reading has 6,971
  non-blank lines, and a cap of 40 would have cut 9 of the 13 affected `whole` orders for a long cause title.
- The check sub-select is fenced with `OFFSET 0`, not `LATERAL` (SQLAlchemy cannot compile it); same once-per-row cost.
- The gates are read from the latest finished run, so an overlapping run cannot start a second full check; a batch of
  failing orders alone does not keep the full check due.
- `aslms orders parse --full` writes no `job_runs` row, so it does not move the 01:30 check.
- Annexure E's source is the masked fixture `final_directions.txt`; the unmasked order is never named by CNR or case
  number (owner's confirmation (a): a change to decision 25 of row 250).
- A changed text is re-read within a day, not within 5 minutes (owner's confirmation (b)).

**Left for later**
- The table size and the timings of the design's decision 14 need the deployed table (the dev database is at 0037);
  the integrator records them after the backfill and `schema.md` keeps its size estimate until then (row 265).
- Rows 250 and 264 deploy together with one backfill at version 2 if this merges in time, otherwise row 250 alone
  first (owner's confirmation (d)). Contents page numbers of the two Word guides were not checked on a rendered copy
  (no PDF renderer; row 255). Row 258 `state-insights` reads the linked spans and the cause-title span next.

## Deploy (17 Nov 2026): rows 250 and 264 together
- Deployed from `main` at 716b001: 0038 applied with the `migrate` step after the `pre-migrate` backup, portal down 23:00
  to 23:29 IST; one backfill at parser version 2 read 269,999 orders in 23 minutes, none failed, no court call.
- Measured: `order_sections` 672 MB; every part of row 264's decision 14 inside its budget (light runs 0.66 s, the full
  check 8.7 s of 10 s, the status block 3.8 s). `schema.md`'s estimate replaced by the measured size.
- Verification 4: 146 `whole` readings with linked cases, 34 of whose last block reaches the body's last 10%; four read
  by hand end at their advocates line, the body after them being a line or two. A block that takes in an `ORDER Date :`
  line printed before the coram is added to row 266.

## State Insights, round 1: readings, groupings, service, export and API (2026-11-18)

Row 258 `state-insights` (branch `feature/state-insights`, in review), round 1 of the approved design
`docs/design/state-insights.md` (backend only; the page is row 259, the cause-title signal row 260).

**What was built.**
- Migration 0039: five tables, `insight_groups`, `insight_subject_categories`, `insight_case_type_groups`
  (groupings, master), `insight_case_facts` (derived, one row per case, never deleted) and `office_title_names`
  (printed department names mapped to offices). Grants without DELETE; the 20 kinds of case, 15 subject groups, 235
  categories and 57 case-type lines come in as reference data with no audit row. The downgrade refuses after a person's
  edit.
- Rule readers in `services/insights_rules.py` (State cases, department phrases from the cause title, posts, the
  original writ of a contempt case, categories, outcomes, age and hearing bands; `READER_VERSION` 1) and the per-case
  readings in `services/insights_facts.py`, from stored party names, printed counsel codes and the cause-title spans of
  row 250. No AI, no NAPIX, SourceTrace or model call.
- Jobs in the existing scheduler: `insights-refresh` every 10 minutes (batch `INSIGHTS_REFRESH_BATCH`) and
  `insights-rebuild` at 04:45 IST.
- `services/insights_scope.py`, `insights_filters.py`, `insights.py`: State and department scopes ANDed with
  visibility in SQL, cross-filtered counts, filter chips, the case list with who has each case. `insights_export.py`:
  Excel and PDF of the filtered list, audited `insights.exported`.
- Functions `insights.state`, `insights.department` and the reserved `admin.insights_groups`; endpoints `/insights`,
  `/insights/cases`, `/insights/fields`, `/insights/export`, `/admin/insights/*`, `/admin/title-names`; the
  `insights` block on data-health; `aslms insights refresh|status|groups`; five `INSIGHTS_*` settings.

**Decisions and reasons.**
- The department bands (Claimed, Likely, Named in the cause title or by counsel code) are read live from the stored
  arrays, so a mapping change counts at once without re-reading text; they are never added together.
- Cause-title names are mapped under `admin.keywords` like counsel codes; the groupings are editable by the Super
  Administrator alone.
- The dirty rule for attribution is a content fingerprint of `counsel_codes`, `office_title_names` and `offices`.

**Deviations** (full list, 21 items, in the design note's Deviations section). Chief ones: the two department-id
arrays on `insight_case_facts` have no foreign key (PostgreSQL has none on array elements), recorded in
`DB_STANDARD.md` and `schema.md`, with a test checking every stored id against `offices`; the case-type mapping was
written from the types in use on dev because the mock's list is not in the repository; categories are inserted for
every court with `ref_code = 'GHC'`; migration 0039 was regenerated whole before any commit to create the audit keys
inline.

**Left for later.** Row 259 the Insights page, export dialog, Insights Groups screen and Names in Cause Titles list;
row 260 the `named_title` recommendation signal (own migration, engine version 3, dry-run count first). After the
merge: apply 0039 with `migrate`, `init`, `docker compose build`, `aslms insights refresh --all` once, then
`aslms insights status` (runbook section 26).

## Design approvals (18 Nov 2026)
- `state-insights-review-advisories` (row 267) approved by the owner on 18 Nov 2026, as written: the dirty test's
  `built_at` as a watermark before the oldest open application transaction (`INSIGHTS_DIRTY_LOOKBACK_MINUTES`, default
  60); the rebuild re-reading the fingerprint per batch and re-deriving once at the end; `dept` and `band` refused
  outside the State scope (400 `bad_filter`); phrases folded so every listed phrase can be mapped (`READER_VERSION`
  "2"); seeded case-type lines placed by the refresh jobs; group writes answering their real line, `sort_order` 0 to
  10000 (400 `bad_sort_order`); `filed` comparing the year. No migration. Built before row 259.

## State Insights review advisories, row 267 (2026-11-18)

Row 267 `state-insights-review-advisories` (branch `feature/state-insights-review-advisories`, in review), the seven
reviewer advisories of row 258, design `docs/design/state-insights-review-advisories.md` (approved by the owner
18 Nov 2026). Backend only; no migration; built before row 259 `state-insights-portal`.

**What was built.**
- Dirty test: `insight_case_facts.built_at` is now a watermark: the build's start, or 1 microsecond before the start of
  the oldest open transaction of the application role when that is earlier, never more than
  `INSIGHTS_DIRTY_LOOKBACK_MINUTES` (default 60, 0 to 1,440) earlier. The dirty test also compares the case type's line.
- `rebuild` re-reads the attribution fingerprint and the maps for each batch and re-derives at the end when any batch
  used another fingerprint than the final one.
- `dept` and `band` are refused outside the State scope with 400 `bad_filter` (also on `/insights/export`).
- `normalise_phrase` folds characters the phrase check refuses, so every listed phrase can be mapped.
- `place_seed_case_types` in the refresh and rebuild jobs places the seed line of each seeded case type that has none;
  `aslms insights groups check` lists missing lines. Existing lines are never changed by it.
- Group write endpoints answer their real case counts; `sort_order` is 0 to 10,000 else 400 `bad_sort_order`.
- `filed` compares the year; only the chart years plus `earlier` and `unknown` are accepted.
- `READER_VERSION` is "2", so the first build after deploy reads every case again (free if deployed with row 258).

**Decisions and reasons.** The watermark in place of a margin, so a long open transaction is covered exactly and a
bound keeps a stuck session from forcing reads forever. Seed case-type lines are reference data with no audit row.

**Deviations** (12 items in the design note's Deviations section). Chief ones: the rebuild's end step also covers a
mapping changed and changed back during one rebuild; the export stays `GET /insights/export`; the open-transaction
test runs on a scratch database under `SET LOCAL ROLE aslms_app`; `test_phrase_normalised_and_unique` now expects
`FINANCE DROP TABLE` where it expected a refusal; two tests pinned to reader version 1 now expect 2; `openapi.json`
and `schema.d.ts` regenerated for description text only.

**Left for later.** Rows 259 (the Insights page) and 260 (the cause-title signal). Deploy: with row 258's steps, or
after them recreate the app services; no `migrate` step for this row.

## State Insights portal, row 259 (2026-11-19)

Row 259 `state-insights-portal` (round 2 of 3 of `docs/design/state-insights.md`, branch
`feature/state-insights-portal`, in review). Frontend only: no migration, no table or column, so `schema.md` needs no
change; no new `.env` variable or command.

**What was built.**
- `/insights`, first under Oversight before Reports and Audit Log: view switch (Whole State or a department, from
  `GET /insights/scopes`), the Pending / Disposed / All switch, State Cases Only, Include Interlocutory Applications,
  the date bar, filter chips with Clear All, six headline figures, the charts (every bar, figure and table row a
  filter, each with View As Table), the accountability section, the case list 20 a page and the export dialog (33
  fields in four groups, remembered in the browser; PDF at most 2,000 cases). Every choice is kept in the page address.
- Insights Groups (`/admin/insights-groups`, kinds of case and subject placement, Super Administrator only) and Names in
  Cause Titles as a tab of Department Mapping (`/admin/mapping/title-names`, with the unmapped-names panel).
- Kit: `insightCharts` on Recharts 3.10.1 pinned exactly and loaded as one lazy chunk by `/insights` only; `Card`
  gained the optional `wrapHead`; layout signature regenerated; uicheck routes and states for the nine Insights
  screens at 375, 768, 1024 and 1280 px.
- Documents: Process Workflows (page use added), Software Documentation 1.12 (sections 4.12 and 4.13, planned-enhancement
  row), regenerated by the developer. The Hosting Guide, `operations.md` and `.env.example` needed no change (no
  deploy step, setting or command).

**Decisions and reasons** (design note deviations 22 to 33). Wording follows the portal's guards ("Who Is Holding
Cases", "View As Table"); the date bar is its own form because `DateRangeField` has no Date Of; choosing a department
view drops `dept` and `band`, which the server refuses outside the State scope (row 267); the PDF limit sent is the
default 2,000 and the PDF prints the server's true "First N of M"; accessibility by a `role="img"` summary wrapper,
a tick on the selected bar and per-row filter buttons; Recharts kept out of every other route's first load.

**Deviations.** Every existing route's first load grew about 3.4 KB gzipped from the new strings in `messages.ts`
(one catalogue by portal-shell decision 17); the screen check cannot photograph a never-answering request, so the
loading state is covered by the kit's `Loading`; the frontend suite reads a backend fixture. The tester's findings
(split-group on chart heads, 375 px overflow, a state locator) were fixed in 890ac76 with the signature regenerated.

**Left for later.** Row 260 (the cause-title signal, round 3); row 269 (`next` security release after 16.4.3, found by
`npm audit`, not from Recharts); row 270 (owner's browser check and the notes above). Deploy: frontend only; rebuild
`web` from a clean worktree of `main` and recreate the app services with `--no-deps --force-recreate`.

## Deploys (19 to 20 Nov 2026): rows 258, 267 and 259
- Rows 258 and 267 together from `main` at 8d57f8e: 0039 applied with the `migrate` step after the `pre-migrate` backup
  (02:53 to 03:24 IST), seed +3 functions and +27 role grants; `aslms insights refresh --all` built 84,668 cases in
  132.8 s (reader version 2, 4,369 unmapped phrases across 20,375 cases). The web image was built from a clean worktree
  of `main` while the row 259 cycle held the checkout.
- The portal stayed down until 07:43: after the reboot Windows (WinNAT) reserved TCP 2979 to 3078, so port 3000 could
  not be bound. The dev machine's dynamic TCP range starts at 1024 (Windows default 49152); the owner restarted winnat,
  and setting the range back to 49152 is the owner's choice. A Windows desktop matter only; the data-centre host is Linux.
- Row 259 deployed 20 Nov 2026 at 15:36 from `main` at b3d9f01 (frontend only, `web` rebuilt and recreated with the
  court-data switch, the running build ID equal to the image's). Follow-ups: rows 268, 269, 270 and 271.

## The cause-title recommendation signal, row 260 (2026-11-20)
Round 3 of 3 of `docs/design/state-insights.md` (section K and decisions 36 to 40; deviations 34 to 43 recorded there).
Branch `feature/cause-title-signal`, in review.

**What was built.**
- Migration 0040 (`0040_cause_title_signal.py`, hand-completed on 0027's pattern): `scoring_settings.weight_named_in_title`
  numeric(4,3) NULL with CHECKs `ck_scoring_settings_named` and `ck_scoring_settings_named_current`; closes the current
  settings version and inserts the next with 0.600 (the thresholds' midpoint when 0.600 is outside the band), the other
  values copied, one `scoring_settings.update` audit row (actor `migration 0040`) and one `config_changed` event. No new
  table, grant or seed change. Downgrade drops the column and checks, keeps the inserted version, audits itself.
- The matching engine's seventh signal `named_in_title` (`services/matching.py`, engine version 3): a department the
  Insights readings name in the latest order's cause title or among the respondents gets one signal at the cause-title
  weight, with the phrase, its source (`cause_title` or `party`) and a reason. `where` = `insight_case_facts`.
  Never gives a Suggested Unit; never assigns a case; every claim guard unchanged.
- `insights-refresh`, `insights-rebuild` and `aslms insights refresh` rescore the cases whose named departments changed
  (counter `named_changed`, `insights_facts.rescore_changed`, 500 cases a transaction, `rescored` in the result).
- `aslms rescore --all --dry-run` (or `--case REF --dry-run`): read-only count of new rows by band and signal kind,
  `new_only_with_named`, band changes and expiries.
- API: `named_in_title` required in `PUT /admin/scoring-settings` (422 without it; 400 outside the possible band), named
  among the weights on `GET`. Portal: Named in Cause Title as the seventh weight on the Scoring tab, the band rule checked
  before save, a dash in the history for older versions; Case Claim shows the server's reason.
- Documents changed: `docs/operations.md` (section 27), `docs/ASLMS_Process_Workflows.md`, Software Documentation
  (`build.js`, regenerated). The Hosting Guide, `.env.example` and `docs/team/README.md` needed no change (no setting,
  service or deploy-topology change; one new CLI flag documented in the runbook).

**Decisions and reasons.**
- The weight is kept inside the possible band (at or above the possible threshold, below the strong one), so a naming
  alone is always a possible match and the setting cannot switch the signal off (decision 37 of the owner's design).
- The engine reads no order text: it runs `department_phrases` over the party names it already reads; a stored phrase the
  current maps no longer give to the department yields no signal, so a stale row never stands for a deactivated mapping.
- `office_title_names` is not in the rule fingerprint (it would rescore every case on each save and could run before the
  re-derivation); the Insights jobs rescore changed cases instead.
- The new settings version makes the 15-minute `rescore-dirty` job rescore every case, so the owner's dry-run count is
  taken right after `migrate`, with the scheduler and workers still stopped (decision 40).
- Tests inserting a current settings row by SQL carry the new weight (CHECK constraints are reported in name order).

**Deviations.** None from the plan; design deviations 34 to 43 are choices where the note was silent. There is no
separate `cause-title-signal.md`: row 260 points to the Insights note.

**Left for later.** Row 272: the dry run and the owner's go-ahead at deploy, the browser check, the post-rescore checks.
Deploy: late-night window, `pre-migrate` backup, 0040 with the `migrate` step, dry run, then `docker compose build` and
services back with the court-data switch (runbook section 27).

## Design approvals (21 Nov 2026)
- 2026-11-21 — cause-title-signal-review-advisories: approved by the owner (docs/design/cause-title-signal-review-advisories.md); a cause-title-only phrase counts only when the department has no scored respondent evidence (the cautious reading)

## The cause-title signal review advisories, row 273 (2026-11-21)

Design `docs/design/cause-title-signal-review-advisories.md` (approved 21 Nov 2026), branch
`feature/cause-title-signal-review-advisories`, migration 0041. The five reviewer advisories of row 260 fixed before
row 260 is deployed (owner, 21 Nov 2026); rows 260 and 273 deploy together.

**What was built.**
- No double counting (`services/matching.py`): while scoring, the engine records for each department every respondent
  name its keywords or name patterns matched (party rows by position; the respondent summary and a cause-list entry's
  respondent text stand for party row 1), outside the per-rule de-duplication. A cause-title phrase given by a respondent
  row is withheld when every such row is already scored for that department; a phrase no current respondent row gives
  counts only when the department has no scored respondent evidence. Per department, never across departments. The
  reviewer's example stays 0.80 (possible), not 0.92. `score_case(..., stats)` counts `named_withheld`, shown by the dry
  run only.
- The fact row as the engine's only source: `RuleSet.title_maps` and `title_department` removed (and with them the
  import of `insights_facts` in `RuleSet.load`); new column `insight_case_facts.title_phrase_department_pos` (smallint[],
  parallel to `title_phrases`) written by the builder and the re-derivation from the stored, clipped phrases through
  `Maps.phrase_positions`. A change of positions alone (the phrase shown) changes and marks the row.
- The durable rescore mark `insight_case_facts.named_changed_at`, set with `clock_timestamp()` in the same statement as
  the row (a pending mark kept by an unrelated rebuild), cleared by every engine pass with an equality test on the value
  read; the drain `insights_facts.rescore_marked` (500 a transaction, `RESCORE_MARKED_LOCK`, marks up to its start)
  replaces `rescore_changed` and `RunReport.named_changed_ids`, and clears the marks of cases whose scoring failed (in
  `source_failures`). The engine takes the case row lock before it reads the evidence.
- `insights-refresh` drains after every run, even when another refresh held the lock; `rebuild` drains at its end;
  `aslms insights refresh [--all]` drains unless `--no-rescore`. `ATTRIBUTION_VERSION = "2"` in the attribution
  fingerprint makes the first refresh after the deploy derive every row once.
- `GET /admin/data-health` `insights.named_rescore_waiting` (additive, counts only); `aslms insights status` prints it.
  `openapi.json` and `schema.d.ts` regenerated; no screen change.
- Migration 0041 (hand-written): two columns, `ck_insight_case_facts_phrase_pos`, partial index
  `ix_insight_case_facts_named_changed_at`; no data step, no audit row, no grant change.
- Documents: `docs/schema/schema.md`, runbook sections 26 and 27 (the deploy order: build first, backup and 0040 + 0041,
  `insights refresh --no-rescore`, the dry run with `named_withheld`, services back on the go-ahead, checks; downgrade
  0041 before 0040), `docs/ASLMS_Process_Workflows.md` 4.1, `docs/design/state-insights.md` (round 3 deviations 35 to
  37 marked superseded).

**Decisions and reasons.** As the design note (decisions 1 to 15): the cautious reading for a phrase printed only in
the cause title; positions rather than a second array of office ids; a marker column rather than queue rows or score
times; engine version stays 3 (no `3.x` row exists outside tests).

**Deviations.** None from the plan. Design deviations 1 to 8 (the drain's `stop_at` as its cut-off, party row 1 as the
lowest respondent party number, counters, the task's None, the `--no-rescore` line, what `named_withheld` counts, one
shared clear statement, a required API field) are written in the note.

**Left for later.** Row 272 (the weight at deploy, the browser checks). Deploy with row 260 in one night window,
runbook section 27.

## Deploy (21 to 22 Nov 2026): rows 260 and 273, the cause-title signal
- From `main` at 8b6910d: 0040 and 0041 applied with the `migrate` step after the `pre-migrate` backup of 23:15;
  `aslms insights refresh --no-rescore` re-derived 22,217 rows and marked 1,282; the dry run counted 826 new possible
  matches, all only with the cause-title signal, no band change, nothing withheld, nothing failed.
- The owner went ahead on 22 Nov 2026 at 13:42 with the default weight 0.600. The portal was down 23:14 to 13:43 while
  the go-ahead was awaited; for a later deploy with an owner gate, start when the owner can answer within the hour.
- After the rescore: 826 new recommendations, all possible matches; no `case_ownership` row by the engine; every score
  row on engine 3; `named_rescore_waiting` 0. A test that read `/openapi.json` (404 outside dev) failed CI after the
  row 273 merge and was fixed on `main` before the deploy (8b6910d).

## Home page direction (owner, 23 Nov 2026)
- The owner saw two concept screens made with the design-taste-frontend skill (a front page and a Dashboard, private,
  sample data) and chose a home page only: the working screens stay on the portal's own kit.
- Backlog row 274 `home-page`: one public home page replacing the bare sign-in entry, with the sign-in form on the same
  page, built in the portal's own code and look (not the skill's kit), general wording only (no case numbers, live counts
  or department names unless the owner decides so in the design), short transitions to the form, to the code step and
  into the Dashboard with the reduced-motion rule. Built after row 251; frontend only, no migration.

## Design approvals (23 Nov 2026)
- 2026-11-23 — research-index: approved by the owner (docs/design/research-index.md); the model test chose
  `embeddinggemma:300m` (fused recall@10 86.4 against 83.4 for the next); the local index (a recorded deviation from the
  plan's SourceTrace index) and `against_state` by rule confirmed; pgvector 0.8.7 in the project's PostgreSQL image and
  migration 0042; round 2 added as row 275 `research-index-portal`.

## Research index, round 1: meaning search and checked answers (2026-11-23)
Backlog row 251 `research-index`, branch `feature/research-index`, design `docs/design/research-index.md` (approved by the
owner 23 Nov 2026), tested and reviewed. Backend only; the portal side is row 275. Migration 0042. **Not yet deployed.**

**What was built.**
- **Tables (migration 0042, derived and re-buildable):** `research_chunks` (order-body chunks cut from row 250's readings,
  one set per key `body_sha256` + `form` + `parser_version` + `chunker_version`, shared by every order with that body, and
  one case sheet per case) and `research_embeddings` (one `halfvec` per exact input and model key, never deleted, only
  retired). Both are retire-once by trigger and have no DELETE grant for `aslms_app`. The extension `vector` (pgvector
  0.8.7) is created by `migrate` as the cluster superuser. Two partial GIN indexes on `order_sections` (`facts->judgments`,
  `facts->acts`) serve the `cites` and `act` filters. One HNSW partial expression index at 768 dimensions.
- **The server image:** `infra/postgres/Dockerfile` (`postgres:16.15` plus the pinned pgvector); Compose `postgres` builds
  `aslms/postgres:16.15-pgvector0.8.7`; CI installs the same pin in its service container; a guard test compares both.
  `scheduler` gains `extra_hosts` for the host's Ollama. `DB_STANDARD.md` is v1.4 (new section 13, vector data).
- **Embedding:** `OllamaClient.embed` / `embed_sync` (`POST /api/embed`, `truncate: false`, `num_ctx` and `num_batch` both
  at the profile's input limit) in `integration/ollama/`; `services/research_chunks.py` (pure chunker, context line, case
  sheet, `EMBED_PROFILES`), `research_index.py` (sets, orphans, sheets, reconcile, status, rebuild), `research_embed.py`
  (model key, batches, the 5-minute job, backfill, the asking-flag wait). Jobs `research-index` (every 5 minutes, minute 4
  onward) and `research-index-reconcile` (01:45 IST); both skip Ollama when `RESEARCH_INDEX_ENABLED` is false or the model
  is not ready, and neither touches `fetch_queue` or NAPIX.
- **Retrieval:** `services/research_search.py`, hybrid retrieval for All Court Orders, My Cases and the related orders of
  This Case: a words list and a meaning list merged by reciprocal rank fusion (k = 60), weights (procedural x 0.5, final or
  judgment x 1.2), shared bodies as one item with `same_words_in`, at most 2 passages per order, small-to-big reading
  inside one part, orders not yet indexed still found by page word search, a changed text never cited (`stale_dropped`).
  A question's vector is made in the api within 5 s or the answer is words only (`retrieval.kind = words_only`).
- **Answer checks:** `services/answer_checks.py` and `answer_check_rules.py` (pure, no switch): every local-model answer in
  the scopes `case`, `my_cases` and `research` is checked sentence by sentence (quotes character for character, a citation
  on every factual sentence, dates, numbers, case numbers, names and outcomes found in the cited text). A failing sentence
  is removed with one visible line; the answer is withheld when the first sentence, more than half, or every cited
  sentence fails. `PROMPT_VERSION` 3 (rules 9 and 10), `CHECKS_VERSION` 1. My Work and quick facts are not checked.
- **API (read-only additions, no new function):** `filters` on `POST /assistant/ask` (forms, substantive only, outcomes,
  `against_state`, `cites`, `act`, `from`, `to`; 400 `filters_not_allowed`, `bad_filter`, `filters_unavailable`);
  `retrieval` and `checks` on a message; the citation fields (`chunk_id`, `reading_id`, `paragraphs`, `src`, hashes,
  versions, `model_key`, `match`, `quotes`, `text_changed`); `GET /assistant/messages/{id}/sources/{label}/passage`;
  `research` on `GET /assistant/status`; the `research_index` block on data-health; the `research_model` System Health
  check; audit action `research_index.rebuilt`.
- **Commands and settings:** `aslms research-index status | run [--backfill] [--chunks-only] [--limit] [--pause-ms] |
  rebuild (--chunks | --embeddings) --yes | search [--scope] [--explain] [--login]`; nine `RESEARCH_*` settings in
  `.env.example`, `RESEARCH_INDEX_ENABLED` false by default; runbook `docs/operations.md` section 28.

**Decisions and reasons.**
- **Local first, a recorded deviation from the plan** (which holds the research index in SourceTrace): owner's case research
  plan of 12 Nov 2026, confirmed 23 Nov. Local Ollama only, court information only, `no_local_model` stays fatal. When row 36
  arrives its design decides whether chunks and case sheets move there. `docs/design/assistant-ollama.md` is amended.
- **The model is `embeddinggemma:300m`,** chosen by the rule on the model test of 23 Nov 2026 (fused recall@10 86.4 against
  83.4 qwen3-embedding, 77.4 bge-m3, 64.3 nomic-embed-text; 768 dimensions, cap 5,120 characters). The key is name plus the
  first 12 digits of the digest, so a re-pull or a new model makes a new key and old vectors stop being used at once, with the
  words list carrying the search until the new vectors exist. The AI-written judgment context sentence was tested and not
  adopted (no gain).
- **Chunks follow row 250's structure** (an interim body whole; runs of whole paragraphs inside one part for finals and
  judgments; split only above the cap, at a sentence end; no overlap). The embedded context line holds only what every order
  with that body shares, so identical bodies are embedded once; the full line (date, case number, judge, part, pages) is built
  when a chunk is read.
- **`against_state` is read by rule** (allowed or partly allowed with the State a respondent; dismissed with the State a
  petitioner), labelled "Outcome Against the State (Read by Rule)".
- **Rules cannot catch a wrong reading of correctly quoted text:** answers stay labelled as AI and every source stays shown.

**Deviations from the design note** (the note's Deviations 1 to 18 are the record). Those that matter to a reader:
- The pgvector pin is `0.8.7-1.pgdg13+1`, not `+2`: `+2` depends on `postgresql-16 (>> 16.16)` and would have replaced the
  server with 16.16. The Dockerfile and CI both check the server package still equals the base image.
- A chunk set is fixed once cut, so a refused input is retried alone then recorded in `source_failures` (kind
  `research_embed`), never split again or cut short.
- Review fixes: the large-set meaning query orders by distance alone so HNSW is used (a plan test guards it); the 5-minute job
  keeps two cursors (sets, and case sheets on a keyset cursor); an orphan set is retired only once its orders' new sets are
  cut, so a parser-version bump keeps every vector; filters answer 400 `filters_unavailable` when the index will not serve
  the question, so a filtered question is never answered unfiltered.
- The test database needs pgvector: the database suite was run on a private server built from the new image.

**Left for later.**
- Deploy: build the `postgres` image from a clean worktree of `main`, `pre-migrate` backup, recreate `postgres` on the same
  volume, `migrate`, `docker compose build`, `ollama pull embeddinggemma:300m`, then `aslms research-index run --chunks-only
  --backfill` with the switch off, then the switch on and the backfill. Record counts, sizes, GPU rate and the 20-question
  search check (design Verification 3 to 6, 8).
- Row 275 `research-index-portal` (round 2). Row 276 `research-index-docs` (new): the Word guides and the Annexure E worked
  example (Verification 7).

## Data Collection redesign advisories, row 191 `data-collection-redesign-advisories` (2026-11-23)
Built on `feature/data-collection-redesign-advisories` from the design note `docs/design/data-collection-redesign-advisories.md`
(approved 30 Oct 2026; the owner asked on 23 Nov 2026 for it to be built beside row 251). No migration; `schema.md` unchanged.

**Built.**
- Advisory 2: `data_load.overview()` and `progress()` run their reads inside `_timed`, and `get_overview` and
  `get_progress` catch `HANDLED`, so a cancelled statement answers 503 `search_timeout` and no longer 500. The portal's
  `search_timeout` words are now "That took too long. Try again in a moment, or ask for a shorter period."
- Advisory 3: `GET /admin/data-load` gains `collection` (`running`, `paused`, `finished`, `not_started`) from
  `collection_state`; one `CollectionStateBadge` gives Load Control and the Overview status line the same words and tones.
- Advisory 4: `useCountUp` counts from the value on screen to the new value (up or down, mid-count included), counting
  from 0 only on first mount; every Overview figure and every `Kpi` gets the fix.
- Advisory 5: `measure_all` subtracts the Show Cause List calls of finished `causelist_recheck` rows from the
  cause-list day family (clamped at 0); `recheck_calls` added to `BasisAll` and `EstimateAllBasisOut`; "How This Is
  Worked Out" says so in one sentence.
- Leftovers: unused `T.data` keys removed; `DataFrame.tsx` comment corrected.
- Tests: `backend/tests/db/test_data_collection_overview.py` (503 on cancel for both reads, matching collection state,
  recheck calls left out, estimate dates not delayed), `motion.test.tsx`, `collection.test.tsx`.

**Decisions.** Advisory 1 closed with no code: row 173 already repointed the Problems links to `/data/problems#...`.
A handler for `OperationalError` across routers rejected (it would hide other database errors); the data-load module's
existing pattern kept. Load Control reads `collection` from its own answer rather than polling the Overview. Known
limit kept: a token renewal inside a recheck and the calls of a failed, retried recheck stay in the family's count.

**Deviations from the note** (written in it): the uicheck fixtures needed no edit (answers are synthesised from
`openapi.json`); `DataLoadOut.collection` placed in `lib/enumLabels.ts` for the enum-label guard; the `T.data`
leftovers removed as listed; `npm run build` in the worktree ran as `next build --webpack` (Turbopack refuses the
junction).

**Left for later.** The browser checks of the note's Verification step 3 after deploy (no migration, `docker compose
build`, `up` carrying the court-data switch).
- 2026-11-23 — next-security-upgrade-2: approved by the owner (docs/design/next-security-upgrade-2.md); `next` and `eslint-config-next` pinned at 16.4.6; built beside row 251 at the owner's request to save time

## Next.js security release 16.4.6 (2026-11-23)
Row 269 `next-security-upgrade-2` (design `docs/design/next-security-upgrade-2.md`, approved by the owner 23 Nov 2026).

What was built: `next` and `eslint-config-next` pinned exactly at 16.4.6 in `frontend/package.json` (no caret); the lock
file changes only those two, `@next/env`, `@next/eslint-plugin-next` and the `@next/swc-*` binaries. Frontend only; no
migration, no backend change, no source change.

Decisions and reasons: the same pattern as row 205 (exact pins, no other bump) so the advisory fix is one reviewable
lock change.

Deviation: the design's context names two advisories; on 23 Nov 2026 `npm audit --omit=dev` on 16.4.3 listed seven
(GHSA-mfr8-8qww-v76h, GHSA-vc7v-qv4w-wrv8, GHSA-7qx7-33qx-rqx2, GHSA-f3mh-rxg3-f5g2, GHSA-pc58-hwjq-p385,
GHSA-rhh4-g77r-r9qj, GHSA-vvgp-ww4w-46vf), all fixed by 16.4.6; after the pin the audit reports 0 vulnerabilities.

Verification (from the design note): lint and type check clean; vitest 112 files and 2823 tests passed; `next build`
succeeded; uicheck on a private network, 195 routes and states, 0 findings; backend `pytest -q` 3871 passed, 3 skipped
(Windows-only or sample-only), no database test skipped.

Left for later: the deploy is a `web` rebuild from `main` with the build ID checked (integrator). No follow-up rows.

## Data collection gutter live check, step 1 (2026-11-24)
- Backlog row 187 `data-collection-gutter-live-check` (design `docs/design/data-collection-gutter-live-check.md`, approved by
  the owner, built beside row 251 to save time). The row has three steps (decision 4); only step 1 is built.
- Built (frontend/e2e only; no backend change, no migration, no `schema.md` change): `global-setup.ts` writes
  `layout-probe.js` into each screen-check run folder, generated from the same `pageChecks` the check uses, so the
  snippet the owner pastes into a signed-in browser finds what the check finds and there is no second copy to drift
  (decision 1). The snippet writes nothing and names no network or storage API. `uicheck-self.spec.ts` has the self-tests
  that the snippet finds what `pageChecks` finds on the existing gutter self pages (now shared constants `GUTTER_BAD` and
  `GUTTER_KEPT`) and that the run folder's file equals `layoutProbe()`.
- Checks: `npm run lint`, `npm run typecheck` and `npm test` pass in `frontend/` (112 files, 2,823 tests); locally the
  self spec passed 160 of 160. Screen check on a private network (runbook section 16, temporary images, shared stack
  untouched): run `20261124-0223`, 195 routes and states, 638 screenshots, 0 findings; `layout-probe.js` was written.
- Deviations: the two gutter self pages became shared constants; two small checks beyond the design's Tests section (the
  snippet's text is scanned for network and storage names; the file equals `layoutProbe()`). The snippet is not committed,
  because a copy in the repository would be the second copy decision 1 rules out.
- Left for later: step 2, the owner's signed-in browser check on `/data/overview`, `/data/collect` and `/data/automatic`
  at 375, 768 and 1280 px with the snippet; step 3, the developer's work on whatever step 2 finds. Design defect D1 stays
  open until then.

## Deploy of rows 251, 191, 269 and 187 step 1 (2026-11-24)

The owner asked for the deploy "tonight at 10, or now if everything is ready"; the four merges were in `main` by 14:32,
so it ran in the afternoon from `main` at 9281c5c.
- 14:34 the app services and PgBouncer stopped; `postgres` recreated on `aslms/postgres:16.15-pgvector0.8.7` on the same
  volume (PostgreSQL 16.15, `vector` 0.8.7 available, 84,933 cases present).
- The `migrate` step: preflight passed (dev warnings only), backup `20261124-1434-pre-migrate` written and listed by
  `pg_restore`, 0041 → 0042, seed unchanged, audit row `system.migrated` (15:14).
- Checks: `extversion` 0.8.7; `ix_research_embeddings_hnsw_768` present; `aslms_app` has INSERT and no DELETE on
  `research_chunks` and `research_embeddings`.
- 15:16 PgBouncer, then `api worker worker2 scheduler web` recreated with `--no-deps --force-recreate` and the court-data
  switch on; `NAPIX_ENABLED=true` in api, worker and worker2; `RESEARCH_INDEX_ENABLED=true` (added by the owner to
  `.env`; nobody else opens it); health 200, `/` 307; the running web build ID equals the image's; Next.js 16.4.6; both
  workers started with NAPIX on. Portal down 42 minutes.
- The chunk cut ran beside the scheduler, not with it stopped as runbook section 28 step 3 suggests: the partial unique
  index `ix_research_chunks_set_current` refuses a duplicate set and `research_index` handles the refusal, so the
  5-minute job and the CLI cannot write a set twice, and the daily court jobs kept running.
- `research-index run --chunks-only --backfill` (15:15 to 15:28): 2,758 judgment sets (40,587 chunks), 21,431 final
  (79,846), 65,456 substantive interim (66,780), 167,496 procedural (167,500), 84,398 case sheets; 0 failed;
  `research_chunks` 962 MB.
- `research-index run --backfill` started 15:28 on the GPU (RTX 4070 Laptop GPU, about 55% busy): batches of 16 in
  about 0.4 s with the 200 ms pause, about 27 chunks a second, so the whole index in about 4 to 5 hours instead of the
  29 h CPU estimate of the model test.
- Court collection caught up after the stop, reached the hourly budget with the live reserve of 100 kept, and waited
  for the reset at 15:53 as designed.
- A throwaway test container `aslms-research-testpg` left by row 251's build (port 7445, no volume) and the image
  `aslms-postgres-test:251` were removed.

- The embedding backfill ended at 20:51 (5 h 23 min): 351,907 vectors written, 0 reused, 58 failed. `research-index
  status`: `readiness` ready, model key `embeddinggemma:300m@85462619ee72`, 446,349 current chunks (361,451 order
  passages, 84,898 case sheets; the 5-minute job had added the newer readings meanwhile), 446,291 live vectors,
  coverage 0.9999, 58 waiting.
- Sizes (`pg_total_relation_size`): `research_chunks` 931 MB (heap 505 MB, GIN on `search_vector` 82 MB, other
  indexes about 170 MB); `research_embeddings` 1,822 MB (heap 856 MB, HNSW `ix_research_embeddings_hnsw_768` 856 MB,
  other indexes about 110 MB). About 2.7 GB in all, inside the design's 2 to 4 GB.
- The 58 failures are all `research_embed`, family `too_long` (Ollama 400 past `num_ctx`), each tried once: 50 interim
  order bodies, 4 judgment and 1 final order "facts" parts and 3 judgment "petitioner_submissions" parts, 3,751 to
  5,117 characters, nearly all split chunks. They are the cause titles of mass petitions (for example "and 143 ORS"),
  where names, initials, PINs and numbered addresses run at fewer than 2.5 characters a token, so the cap of deviation 1
  is too high for them. Word search still finds them; the 01:45 reconcile will refuse them again, since a fixed set is
  never split again. Recorded as point (20) of row 277.
- Data-health `research_index` reports the same figures, with `research_embed` open 58 among the source failures;
  System Health shows Research Index Model "Working, Loaded and ready". A live `research-index search "regularisation
  of contractual teachers" --scope research` answered `hybrid` in 2.6 s (15 word hits, 100 meaning hits, 110 fused,
  6 passages).

## Design approvals (24 Nov 2026)

- 2026-11-24 — home-page: approved by the owner as recommended: no figure on the page and no help contact (open questions 1(a) and 2(a)) (docs/design/home-page.md)
- 2026-11-24 — research-index-portal: approved by the owner as recommended, with the two read-only API additions (decision 1), filters dropped on a tab change (decision 8) and the Research Index section for data-health readers only (decision 18) (docs/design/research-index-portal.md)

## Research index portal, round 2 of row 251 (2026-11-24)

Row 275 `research-index-portal` (branch `feature/research-index-portal`, in review; design `docs/design/research-index-portal.md`, approved by the owner on 24 Nov 2026 with its three flagged choices). No migration, so `docs/schema/schema.md` is unchanged.

**What was built**
- API, two read-only additions (a recorded deviation from the row's "frontend only"): each question message of `GET` conversations carries the `filters` it was asked with, and `GET /assistant/filter-choices` (`kind` act or cites, `q`, `limit` default 20, maximum 50) lists the acts and cited judgments from current `order_sections` readings, cached 6 hours, one build at a time, 15 s statement limit, answering `ready: false` while building or after a timeout (`services/research_search.py`).
- Portal: the filters panel on All Court Orders and My Cases (order forms, substantive only, outcomes, Outcome Against the State (Read by Rule), cites a judgment, act, from and to dates), the chips "Asked with These Filters", the passage view of a cited order with the exact passage highlighted, the "Text Has Changed" note on an old citation, the removed-sentence notes, and the Research Index section on Data Collection (coverage bar, model state, waiting and failed chunks, space of both tables, own Refresh button).
- Tests: `backend/tests/db/test_research_portal.py`, `frontend/src/components/assistant/research.test.tsx`, and nine uicheck states at 375, 768, 1024 and 1280 px with per-state fixture answers (`frontend/e2e/fixtures/research.ts`).

**Decisions the owner approved**
- The two read-only API additions, because the filters a question used and the act and cited-judgment pickers cannot be built from held data.
- Filters are dropped when the tab changes, so a filter never silently applies to another scope.
- The Research Index section shows only to readers of data health.

**Deviations recorded by the developer** (none changes a business rule or an API field; the full list of 13 is in the design note): the passage card sits after the facts grid; the layout signature regenerated; uicheck states choose answers by a `variant`; the choice field reuses the kit picker styles; label-registry entries for the new enums; "From must be on or before To" on the To field; the Model badge reads "Not Loaded" for `held`; Space shows "Not Known Right Now" when sizes time out; the coverage bar turns "done" from 99%; the hidden-filters notice also shows after a `filters_unavailable` refusal. Measured early, read-only on the dev database: the act statement 0.73 s over 1,991 act keys, the citation statement 0.33 s over 6,587 citations.

**Left for later:** the owner's signed-in browser check and the integrator's `EXPLAIN (ANALYZE, BUFFERS)` (row 279); the Word guides (row 276, after Verification 7); the review advisories of row 251 (row 277).

## Home page with the sign-in form, row 274 `home-page` (2026-11-24)

Built 24 to 25 Nov 2026 on `feature/home-page`, in review. Frontend only: no migration, no table, no API, no
command, no setting. Design: `docs/design/home-page.md` (approved by the owner on 24 Nov 2026 as recommended).

**What was built**
- `/login` is now one public home page (`components/home/HomePage.tsx`): top bar, a navy hero with the gold emblem and
  the sign-in card, a static sample picture of the Case Inbox and a cited Case Assistant answer (`HomePreview.tsx`,
  plainly labelled as a sample), the what-it-does strip, a closing band and a footer. General words only: no case
  numbers, no counts, no department names (texts in `T.home`).
- The route moved from `(public)` to the group `(home)`; `/login?next=`, `?reason=`, `?expired=1` and `?reset=done`
  work as before. `/login/code` stays only as an old address: a client redirect to `/login?step=code` keeping `next`.
- The sign-in card (`SignInCard.tsx`) reads its step from the address (`?step=code`), changes step with `pushState`
  (no remount, Back returns to the password step, a reload keeps the step) and cross-fades with the outgoing step
  inert and focus moved after each change.
- Transitions: both Sign In links scroll to the card over `--med` and focus its first field (`jumpToSignIn.ts`);
  after the code the Dashboard fades in once (`shell/arrive.ts`, a flag set by `CodeForm` and taken by `PortalShell`).
  Every change is instant under reduced motion.
- The Noto fonts are imported by `GoldEmblem`, so the page and the other public pages share them.
- Tests: the page, the card, the jump, the CSS, the arrival fade, the layout signature regenerated; new uicheck states
  `/login?step=code`, `/login (first view)` and the Sign In jump with motion on and with reduced motion.

**Decisions and reasons**
- No figure on the page and no help contact (owner's answers to open questions 1 and 2): the page says only that the
  department's administrator gives a login.
- Signed-in visitors still see the home page at `/login`: only the API can tell a stale refresh cookie.
- Step changes by `pushState`, not a router search-param navigation, because the App Router would remount the page
  and it could not cross-fade.

**Deviations from the design note** (also in its Deviations section): closing band heading "Sign in to ASLMS" (the
Title Case guard keeps the joining word lower case); the bands' painted layer is a `::before` exactly the page's
width, not a box-shadow with clip-path (uicheck's `clipped` kind refused `overflow-x: clip`); the Sign In links are the
small client component `SignInLink`; the arrival fade is set by a ref callback; the card's heading is styled in
`home.module.css`; `home.preview.party` is a sentence exception for "v."; uicheck's jump state is two states.

**Left for later**: the integrator's checks (lint, typecheck, tests, build, `gen:api` no diff, `portal_smoke.py`, the
Compose-free uicheck of runbook section 16) and the owner's browser check at 375, 768, 1024 and 1280 px (design note,
Verification). Deploy is a `web` rebuild from `main` with the build ID checked.

## Deploy of rows 275 and 274 (2026-11-25)

- Row 275 `research-index-portal` merged as 526a834 (report b4cd0e0) after a second gate run: the first stopped at the
  screen check with 4 alignment findings on the Research filters grid, fixed with the two review advisories (the
  debounced address write in Cites a Judgment or Act; no Cited Passage card for another order's passage). pytest 3960
  passed, 3 skipped; uicheck 204 routes and states, 0 findings.
- Row 274 `home-page` built on the second track, its review advisory fixed (the password step left busy after Back
  during the fade), main merged into the branch, then squash-merged as 8092c94 (report afb798e); vitest 2941 passed;
  uicheck 208 routes and states, 0 findings; follow-up row 280 for the owner's browser check.
- Deployed together at 09:18 from `main` at afb798e with no migration: `docker compose build`, then `api worker worker2
  scheduler web` recreated with `--no-deps --force-recreate` and the court-data switch on. `NAPIX_ENABLED` and
  `RESEARCH_INDEX_ENABLED` true in api, worker and worker2; web build ID equal to the image's; health 200, `/` 307,
  `/login` and `/login/code` 200; `GET /assistant/filter-choices` in the served OpenAPI. Portal down about 18 s.
- CI: the backend job was cancelled at its 45-minute limit on both merges (b4cd0e0 and afb798e), reaching only 50%,
  about 2.7 times slower from the first test than the 31-minute run of 24 Nov; the backend change between them is
  row 275's (469 lines) and explains no uniform slowdown, and the same tree passed 3,960 locally. The failed job was
  rerun; if it times out again, the limit or a split of the job is a follow-up.
- CI follow-up (25 Nov 2026, 13:00): the rerun of the backend job for afb798e passed in 29 minutes (03:47 to 04:16 UTC)
  and the run for 7f53cb8 passed, so the two timeouts were slow runners, not the code; the 45-minute limit stays.

## Home page refinements, row 281 (2026-11-25)

- The owner's first look at the live home page (row 274) asked for three changes, which are the approval of
  docs/design/home-page-refinements.md: the hero with the sign-in card fills the whole first screen and the rest
  scrolls; the top bar's Sign In link and the closing band are removed, so the card is the only sign-in (the Sign In
  jump of row 274 decision 11 goes); the sample pictures become the real Case Inbox and Case Assistant answer drawn
  with the portal's kit and sample data. The owner allowed dummy data; it is kept from looking like a held record
  (masked case numbers such as `WP(C)/XXXX/2026`, no CNR, no department, officer or judge named, a "Sample Data"
  label), so the identifier rule holds.
- 25 Nov 2026, later: the owner refined the design on a local mock (no top bar at all; the hero scaled to the screen
  height with a "See What You Work With" line; the two sample pictures side by side at the same height; the Assistant
  picture playing a four-message conversation in a loop until paused; the gold emblem turning as live) and said "build
  it". The mock is kept at docs/design/mocks/home-page-refinements.html; the build starts after the owner's restart.

## Home page refinements, built (2026-11-26)

- Built on `feature/home-page-refinements` (row 281, design docs/design/home-page-refinements.md); frontend only, no
  migration, no API change. `/login` keeps the sign-in card, the code step in place and the gold emblem with Pause /
  Play; the changes are the owner's three of 25 Nov 2026 and the refinements of the approved mock.
- What was built: the hero is the whole first screen (`min-height: 100svh` with a `100vh` fallback), scaled to the
  screen height, with the "See What You Work With" link to `#samples`; the top bar and the closing band are gone, so
  the card is the only sign-in; `HomePreview.tsx` is replaced by `HomeSamples.tsx` (the real Case Inbox With Me
  picture and the Case Assistant picture drawn from the portal's kit, inert, one `role="img"` each, a "Sample Data"
  label, masked case numbers, no CNR); the Assistant picture plays a four-message conversation in a loop
  (`homeChat.ts`) that starts when a third in view, holds out of view, has its own Pause / Play and shows the finished
  conversation at once under reduced motion; sample rows and messages in `sampleData.ts`; the Sign In jump
  (`jumpToSignIn.ts` and `jump.test.ts`) removed; tests `home.test.tsx`, `home.css.test.ts` and `homeChat.test.tsx`
  updated or added; uicheck extended with the first-screen and level-pictures checks; layout signature regenerated.
- Decisions and deviations (the design note's Deviations 1 to 7): the With Me sender column is From, not Sent By; the
  second answer cites the order and the Case Details source because the live Assistant has no cause-list source kind;
  the picture's side menu narrows to icons below 720 px of picture width; the hero's spacing is four grid rows so the
  spacing guard holds, with four optional emblem custom properties in `auth.module.css` unset elsewhere; sample data
  lives in `sampleData.ts` while every drawn label is the portal's own message, dates counted from a fixed sample day
  through `HearingDate`; Pause holds the frame on show; `main` is up to 1,520 px wide, the sections below 1,360 px.
- Left for later: the owner's browser check at 375, 768, 1024 and 1280 px stays row 280 (now covering this row); the
  deploy is a `web` rebuild from `main` with the build ID checked.

## Row 281 deployed; case research designs filed; API reference approved (2026-11-26)

- Row 281 `home-page-refinements` deployed 26 Nov 2026 from `main` at 2826f93: no migration, `docker compose build web`,
  `web` recreated with `--no-deps --force-recreate` and the court-data switch on (`NAPIX_ENABLED` and
  `RESEARCH_INDEX_ENABLED` true in api, worker and worker2), web build ID equal to the image's, `/` 307, `/login` 200.
  The owner's browser check stays row 280; the review advisories are row 282.
- Rows 252 `similar-and-summaries` and 253 `precedent-notes`: designs approved by the owner on 26 Nov 2026 ("approve
  both as recommended": questions 1 (a), 2 (a) and 3 (a) of each, built locally ahead of SourceTrace as recorded
  deviations from the plan, each in two rounds), merged into `main` from their design branches. Their portal rounds
  are rows 284 `similar-and-summaries-portal` and 285 `precedent-notes-portal`.
- Row 283 `api-reference` (owner, 26 Nov 2026): an OpenAPI reference for ASLMS's own APIs only; the NAPIX APIs are
  the e-Committee's and stay documented by `docs/specs/` and `docs/napix_integration_notes.md`. The owner chose the
  recommended reference plus a Word copy, `/docs` staying development-only in production, and the build next, before
  row 252. Design docs/design/api-reference.md (approved).
- Build order now: 283, 252, 253, 284, 285, then the queue as before.

## ASLMS API reference (2026-11-30)

- Built (row 283 `api-reference`, branch `feature/api-reference`, in review, design `docs/design/api-reference.md`):
  a reference for ASLMS's own API, 275 operations, in three copies of one document: `docs/api/openapi.json` (the
  same as `frontend/openapi.json`), the self-contained `docs/api/ASLMS_API_Reference.html` (ReDoc 2.5.4 inlined, no
  request to any server) and the Word copy `docs/ASLMS_API_Reference.docx` (owner's choice). Generators and lock
  file in `docs/api/` (`build-html.js`, `build-docx.js`, `README.md`). No migration, no table, no endpoint, no
  behaviour change; the NAPIX APIs stay documented by `docs/specs/` and `docs/napix_integration_notes.md`.
- What each operation now carries: a written summary and plain description, `x-aslms-access` (functions,
  `signed-in` or `public`), `x-aslms-court-call` where it can reach the court, its error answers with their `code`
  values, and examples with masked sample data; the 26 tags have descriptions in a reader's order, and the
  conventions section (sign-in, tokens, visibility, paging, filters, IST, append-only) is `info.description`.
- Decisions (the design note's Deviations 1 to 9): the words live in `backend/aslms/api/apidocs/`, one module per
  group keyed by `"METHOD /path"`, laid over the generated document by `apidocs.install(app)` in `create_app`, so
  the 25 routers are untouched and no route can change by accident; router-wide error lists are cut to the statuses
  each operation can give; plain-sentence `detail` answers are marked `x-aslms-plain-message` rather than given codes
  they do not send, and the error schema is `ErrorAnswer` (`{detail: ErrorOut | string}`); tag names in words are
  `x-displayName` with `x-tagGroups`; ReDoc inlined by `build-html.js` rather than `@redocly/cli`, `redoc` and
  `docx` pinned exactly; function names in the text are the portal's labels; `/docs` stays development-only.
- Generated types: request, parameter and success-answer types in `schema.d.ts` are unchanged (compared with
  `main` once descriptions, examples, marks and errors are set aside); the error-answer types now name
  `ErrorAnswer`; no portal code refers to them, typecheck, lint and tests pass with no code change.
- Tests: `test_openapi_docs.py` (every operation has an entry and no entry is stale, tags in reading order, each
  operation reads as documentation with no design or row references, guarded routes name their functions, court-call
  marks match the routes reaching the NAPIX layer, every listed error has its codes, function labels, conventions,
  sample data only, main operations carry examples, the published copy equals the snapshot) and
  `test_api_reference_outputs.py` (HTML makes no external request and carries the current document, generators
  pinned, Word build runs; skipped where Node.js or the packages are missing, as in CI's backend job).
- Maintenance: a new or changed endpoint needs its entry in `apidocs/`; `backend/tools/export_openapi.py` rewrites
  all three outputs when `docs/api/node_modules` is installed (`npm ci` in `docs/api`).
- Left for later: the owner opens the HTML and Word copies and reads a few groups (design Verification 2). The
  deploy needs no migration (the reference files are documents; the API image carries the `apidocs` modules).

## Filter loading, row 286 (2026-11-27)

- Built (frontend only, no migration, no API change, backend untouched so no backend test run): one kit "updating"
  state, `components/ui/updating.tsx` and `updating.module.css` (`Updating`, `useUpdating`, `isUpdating`,
  `keepPreviousWithin`, `UPDATING_DELAY_MS` 150, `UPDATING_MIN_MS` 300, message `T.updating`). A moving bar on the
  area, the earlier content dimmed and not clickable, `aria-busy`, a polite "Updating…" announced once; it shows only
  after about 150 ms and stays at least about 300 ms; still (no sweep) under reduced motion. It follows React Query's
  fetching state, never a timer of its own, and ends on success and on error.
- Every filtered screen now keeps its content on a filter, tab, sort, search, date or page change and shows the state;
  the `Loading` skeleton is for the first load only. Insights covers its debounce (the state starts at the click).
  The full list of screens, and those left on the skeleton with reasons (Insights Groups, the Assistant's
  conversation lists, once-only dialogs, the pickers), is in the design note's Deviations 9 and 10.
- Insights headline: five figures, no State Cases tile (the owner's choice: it always equalled Cases while the State
  Cases Only switch, on by default, was on). Cases reads "Cases (State Cases Only)" or "Cases (All Cases)" by the
  switch; `state_cases` left `HEADLINE_ORDER` and `HEADLINE_FILTERS`, the API field stays and the exports are
  unchanged; the hint explains that a selected figure shows the same number as Cases.
- Decisions and reasons: earlier data is kept only within the same subject (one case, name, report, request or court
  API) so another case's rows are never shown as this one's; nothing acts on earlier rows (Search opens an answer only
  from the answer on screen, downloads wait for the report asked for); figures that are themselves filters (Insights
  figures and bars, My Calendar's month grid) are dimmed but stay clickable; paging sits with the rows and is
  disabled during the update. Deviations from the design note: the piece lives in `updating.tsx`, not `feedback.tsx`
  (file size); the status text is added while the state shows, not an always-present live region (existing
  `getByRole("status")` checks); the layout signature was regenerated.
- Guard: `updatingGuard.test.ts` fails when a component using `keepPreviousData` or `keepPreviousWithin(` does not
  render `<Updating active=…>`, or reads `isUpdating(` without keeping earlier data. Screen tests added for the Case
  Inbox, Search, Insights and the Alerts list.
- Left for later: the owner's browser check (click filters on Insights, the Case Inbox, Search and the Alerts list);
  deploy is a `web` rebuild after the merge, which follows row 283.

## Rows 283 and 286 deployed; general requests design filed (2026-12-01)
- Row 283 `api-reference` merged 30 Nov 2026 (65c77b5, report `docs/reports/2026-11-30-api-reference.md`); its
  follow-up row was numbered 286 at merge and renumbered 289 `api-reference-followups`, since 286 to 288 were already
  given to filter-loading and general requests.
- Row 286 `filter-loading` merged 1 Dec 2026 (d4e36d1, report `docs/reports/2026-12-01-filter-loading.md`).
- Both deployed 1 Dec 2026 from `main` at d4e36d1: no migration, `docker compose build` of the app images, then
  `api worker worker2 scheduler web` recreated with `--no-deps --force-recreate` and the court-data switch on
  (`NAPIX_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api, worker and worker2), web build ID equal to the image's,
  `/` 307, `/login` 200, health 200, 275 operations in the API document.
- The general requests design (`docs/design/general-requests.md`, approved by the owner on 27 Nov 2026 with the
  30-day alert to the head of the department, decision 27) is filed with rows 287 `general-requests` (backend) and
  288 `general-requests-portal`. Build order (owner, 27 Nov 2026): 287, 288, then 252, 253, 284, 285, 282, 289 and the
  earlier queue.
- Still to come: the owner reads a few groups of `docs/api/ASLMS_API_Reference.html` and
  `docs/ASLMS_API_Reference.docx`, and clicks filters on Insights, the Case Inbox, Search and the Alerts list.

## General requests, row 287 round 1 (2026-12-01)
Design `docs/design/general-requests.md` (approved by the owner on 27 Nov 2026, all six questions as recommended, plus
the 30-day alert to the Head of Department, decision 27). Branch `feature/general-requests`, backend only, in review.

**Built.**
- Migration 0043: `ref_general_request_kind` (New User, Change to My Access, Correct Case Data, Problem With the Portal,
  Other), `general_requests`, and the append-only `general_request_steps` (the track), `general_request_head_alerts` and
  `general_request_documents`. `GRQ` record type (`ASLMS/<department code>/GRQ/<yyyy>/<nnnnnn>`, `GOA` with no
  department), alert kind `general_request` (case-less, so `ck_alerts_case` now names both `admin_ticket` and
  `general_request`), document type `request_attachment`. Details in `docs/schema/schema.md`.
- Services `services/general_requests.py` and `services/admin_files.py` (upload helpers shared with tickets),
  `domain/general_requests.py`, alert rules and e-mail texts, twelve audit actions.
- API `api/routers/general_requests.py`: `GET /requests/kinds`, `/requests/routing`, `/requests/mine`,
  `/requests/mine/counts`, `/requests/{ref}`, the actions (remarks, forward, send-back, take, resolve, reopen, close,
  withdraw), attachment download, and `GET /admin/requests` with `/counts`. API reference entries, schema and the
  portal registries updated.
- Functions `requests.handle` (Department Administrator by default) and the reserved `admin.requests` (Super
  Administrator), by the seed only. CLI `aslms general-requests close-resolved | head-alerts | list`. Job
  `general-requests-daily` at 05:20 IST (auto-close after the reopen window, then the 30-day head alerts).
  Settings `GENERAL_REQUEST_REOPEN_DAYS` (14) and `GENERAL_REQUEST_HEAD_ALERT_DAYS` (30).

**Decisions and reasons.**
- Tables of their own beside `admin_tickets`: a ticket is an exact proposal the system applies, with no levels,
  send-back or track; general requests are never applied by the system and are always seen by their requester.
- Anyone signed in raises (no function), so a No Office Yet login can; the Super Administrator cannot (409
  `no_higher_level`); at most 20 open per login.
- Routing is fixed at raise: department handlers, or the Super Administrator directly for a Department Administrator,
  a holder of `requests.handle`, a State-level officer, a No Office Yet login or a department without an active handler
  (with a system `routed` step). Nothing else moves a request without a person's step.
- Each action carries `expected_seq` (409 `request_changed` on a stale view); `head_alerted` steps are ignored in the
  comparison. Server-side visibility on every read; the alerted Head of Department sees the request read-only.
- The 30-day alert moves nothing and reminds nobody else.

**Deviations (full list in the design note's Deviations).** Migration 0043 instead of 0045 (next free number);
reference rows without a `migration_audit` row (precedent 0016, 0035, 0039); additive response fields for the portal
(`head_view`, `reopen_count`, step `note`, `case.case_no_text`, `links_case`, `request_ref` on alerts); a No Office Yet
login's files are numbered on `GOA`; nobody is alerted of their own step; queue tab `done` lists resolved, closed and
withdrawn requests.

**Left for later.** The portal screens (row 288); the guides and portal walk-throughs once they exist (row 290).
Deploy: migrate 0043, `init` for the seed, recreate the app services.

## Hotfix: Data Collection dialogs boxed into their card (2026-12-03)

The owner reported the Already in the Database dialog on Data Collection → Collect Now cut off at the bottom. Cause:
the cards' entrance animation `dc-in` moves them with `transform` and was held with `both`, and in Chrome an element
holding a transform is the containing block of a `position: fixed` descendant, so the kit `Dialog` (not portalled)
was boxed into the One Case card under the next card. Fix: `backwards` in place of `both` (the stagger stays, nothing
is held afterwards), proven in Chromium; a guard test `animationFillGuard.test.ts` refuses a held transform outside an
allowed list of elements that never hold a dialog. Frontend only, no migration; deployed 3 Dec 2026 as a `web`
rebuild with the build ID checked. Portalling the kit `Dialog` itself is left for a later polish row.

## General requests, portal screens, row 288 (2026-12-03)

Round 2 of row 287 (design `docs/design/general-requests.md`, decisions 25 and 27). Frontend only: no migration, no
API change, no new table.

**What was built.**
- My Requests (`/requests`) with Raise a Request (a dialog with the kinds, the New User fields, an optional linked case
  and attachments pre-checked by the upload rules), the request page (`/requests/[ref]`) with the full track and only
  the actions the server offers (Mark Resolved, Forward, Send Back, Take to State Level, Add Remark, Close, Reopen,
  Withdraw), and Administration, General Requests (`/admin/requests`) with the queue tabs, search, counts and ageing.
- The sidebar entry and count, the dashboard line, the alert links to the request, and the Head of Department's
  read-only view of a request opened from the 30-day alert (`head_view`).
- Open New User Form on a New User request, filling `/admin/users/new` from the request and returning to it.
- Kit: `SettingsLayout` items take an optional `count` (a pill, and "(n)" in the phone select); layout signature
  regenerated with additions only. Administration shows only when one of its tabs shows.
- Screen check: fixtures and states for the new screens at 375, 768, 1024 and 1280 px; component and library tests
  (`requests.test.tsx`, `requests.test.ts`) including the send back, take, reopen and withdraw dialogs.

**Decisions and reasons.**
- The server alone decides what may be done: the portal shows the actions the API offers and sends `expected_seq`; a
  409 `request_changed` or `bad_transition` re-reads the request.
- The queue shows to `admin.requests`, or to `requests.handle` in a department membership; a State-wide `requests.handle`
  membership has no queue (the API answers 403), so none is shown.
- One primary action per page; the queue keeps the API's order (oldest waiting first); My Requests newest first.
- Upload pre-check uses the written upload rules, not `GET /documents/types`, which a No Office Yet login cannot read;
  the server checks content, size and scan again.

**Deviations (design note, Deviations 16 to 25).** The label guard writes "with" in lower case, so the tab reads
"Waiting with Me"; the dashboard line is its own small block; the Super Administrator opening `/requests` sees that
there is no higher level and a link to the queue; the forms check their own fields (`aria-required`).

**Left for later.** The owner's browser check (design note, Verification); the guides and portal walk-throughs, row 290.
Deploy with row 287: migration 0043 with the `migrate` step, then `init`, then a rebuild of `api` and `web`.

## Open New User Form carries only the request's reference (2026-12-05)

Row 292, point 2, fixed before rows 287 and 288 are deployed. Open New User Form on a New User request put the
person's e-mail, mobile number and name in the address of `/admin/users/new`; the proxy's access log and the browser
history keep addresses, against the design's rule that request text stays behind sign-in (decisions 18 and 19). The
link is now `/admin/users/new?from_request=<ref>`, and the page reads the details from `GET /requests/{ref}` under the
handler's own sign-in (`components/requests/NewUserFromRequest.tsx`); the old `from=request&email=…` form is no
longer read. Tests cover the address (only the reference) and the filled form, which also closes part of point 4.
Frontend only, no API change, no migration; deploys with rows 287 and 288. Points 1, 3 and 4 of row 292 stay open.

## Rows 287 and 288 deployed (2026-12-05)

General requests (row 287, backend) and their screens (row 288), with the Open New User Form fix (row 292, point 2),
deployed in the daytime at the owner's go-ahead from `main` at 0d9498f, while row 252 was being built in the main
checkout. Images built from a clean worktree of `main`; the `migrate` step run with a one-off override mounting that
worktree's `backend` at `/src`, so the source check compared the right tree ("migrations up to 0043"). Backup
`20261205-1237-pre-migrate` written and listed; 0042 → 0043 applied, the seed added `requests.handle` and
`admin.requests` (20 rows); `init` reports the database at head (0043). App services recreated with `--no-deps
--force-recreate` and the court-data switch on (`NAPIX_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api, worker and
worker2), web build ID equal to the image's, `/login` 200, `/requests` and `/admin/requests` served behind sign-in,
court calls resumed. Portal down 12:37 to 13:36.

Lesson: a plain `docker compose up` in the main checkout reads that checkout's Compose file, which on a feature branch
may name a service main does not have (row 252's `ai-writer`): the `up` stopped at the missing image before starting
`pgbouncer` and `init`, and the scheduler logged database errors for a minute. During a cycle, start only named services
with `--no-deps` (pgbouncer, then init, then the app services), as done here.

## Manual case entry for every court: design approved (2026-12-05)

**A change of plan by the owner.** The plan (`docs/Legal_Case_Monitoring_Portal_Plan.docx`) tracks only the Gauhati
High Court, with the District Court APIs as a later Phase 3, and has no manual entry. On 5 Dec 2026 the owner asked for
cases entered by hand for every court: the Gauhati High Court (all four seats looked up in NAPIX), the Assam district
courts (looked up through the NAPIX District Court APIs), the Supreme Court of India and tribunals (manual only). An
entered case found in NAPIX is shown beside what was typed and claimed on the officer's confirmation; one not found is
kept as a Manual Entry with the full workflow and looked for again daily for 30 days, then weekly. The 22 decisions are
part A of `docs/design/manual-case-entry.md`, approved as written the same day.

**Points confirmed with the approval.**
- `cases.enter` carries the claim of the case entered: saving an entry, or confirming a match, is the officer's own
  claim, audited with the officer as claimant. The engine still never writes ownership; the bands are unchanged.
- A typed CNR is never stored as `cases.cnr`; manual cases are never adopted or merged automatically; a court row with
  an open link candidate is held back from the pool and the engine until the holder decides.
- An order uploaded with the Court Order type is a court order and an uploaded court filing, so the Case Assistant, the
  research index and later SourceTrace may read it, labelled "Uploaded by <office>"; notes and internal documents stay
  excluded.
- The Excel sheet for bulk entry is an upload outside the permitted types: virus-scanned, read once, never stored.
- District courts are numbered on their `est_code` (`ASLMS/ASKM01/CASE/...`), the Supreme Court on `SCI`, each forum on
  the code the Super Administrator gives it; DB_STANDARD v1.6 amends §0 rule 2 for courts with no NAPIX family.
- The live check (round 1) makes about 10 District Court calls, including the case-type master and one Current Status
  batch; `cases.enter_bulk` is for Department Administrators by default.

**Build order.** After row 252 and before row 253: row 224 `napix-window-per-family` (round 0), then rows 293
`dc-client-live-check`, 294 `courts-and-forums` (migration 0045), 295 `manual-case-entry` (0046), 296
`manual-case-recheck`, 297 `manual-case-entry-portal`, 298 `case-entry-import` (0047), and the guides row 299.
Migration numbers are the next free at build time. CLAUDE.md's build order is updated when row 252 merges.

## Row 224 napix-window-per-family: design approved (2026-12-05)

The owner approved `docs/design/napix-window-per-family.md` as written. The architect found from the call log a defect
that is live today: since the afternoon of 3 Nov 2026 the Overview API no longer takes one from the High Court
allowance (in the last 24 hours Overview read 996 to 999 while the High Court count ran 96 to 999), yet the runner's
window probe is Overview, so its readings were read as High Court resets: 51 false precise resets, and in 43 the
worker slept about an hour past the real reset. The fix keeps one window per court family by the API path (`hc-` High
Court, `dc-` District Court, Overview in neither until settled), makes the probe one High Court call
(`hc-bench-master-api/bench`, changing `napix-window` decision 4), adds `NAPIX_DC_SEARCH_FLOOR` (50) and per-family
figures, additive, on the health, data-health, system-health and data-load reads and screens; no migration. The
owner allowed an 11th call in manual-case-entry round 1's live check (one Overview call between two District Court
calls) and placed the runner's District Court branch in manual-case-entry round 2. Build order unchanged: row 224
right after row 252.
## Similar cases and case summaries, row 252, round 1 backend (2026-12-05)

Built on `feature/similar-and-summaries` from `docs/design/similar-and-summaries.md` (approved 26 Nov 2026, three owner
questions answered "as recommended"); backend only, the portal is row 284. Tested and reviewed; not yet deployed.

**What was built.** Migration 0044 (not 0043: row 287 took it first) with three tables: `research_case_vectors`
(derived: a case's vector from its case sheet and its substantive-order vectors, plain SQL arithmetic, no model call),
`case_summaries` (versioned AI output, never deleted, every sentence cited to an order and page) and `ai_requests` (the
queue of people's requests); enum types `summary_subject`, `summary_outcome`, `summary_trigger`, `ai_request_kind`,
`ai_request_state`; `job_runs.job` gains `ai_writer`, `source_failures.kind` gains `ai_summary`, four audit actions
(`summary.requested`, `summary.written`, `summary.rewrite_requested`, `assistant.similar_searched`). Services
`model_gate`, `cited_writing` (the shared writing contract and sentence checks, reused by row 253), `summary_sources`,
`summaries`, `summary_queue`, `ai_writer`, `case_vectors`, `similar_cases`; the `ai-writer` Compose service (one process,
Redis lock, 2-minute stop grace); routes under the `cases` tag (case summary, order summary, versions, passage, Similar
Cases, Find Cases Like This); CLI `aslms similar`, `aslms summaries status|write|rewrite`, `aslms ai-writer run`;
`SUMMARIES_ENABLED` and the other `SUMMARY_*` / `SIMILAR_CASES_TOP` settings; a preflight warning and the data-health
block; the API reference entries.

**Decisions and deviations** (all 16 in the design note's Deviations). The writer works only when court work and the
Assistant are idle and never ahead of a person's question. A request left `running` by a stopped writer is put back to
`waiting` by the next process to take the lock, and the interruption counts as an attempt (review finding). A subject
whose order text has changed and is not yet read again answers `waiting` and is put aside in memory so the writer never
spins on it. **An order summary that answers `not_summarised` (its order no longer has a current judgment or
final-order reading) has its `source_failures` row resolved and is left out of the queue's order and rewrite steps, so
decision 29's "every current summary" excludes such order summaries; their stored versions stay.** This closed the
blocking finding of review round 3 (commits 61d2976, e4795b8, 3e6d653); the first fix put the subject aside in memory,
and the re-review advisory showed that could hold back a person's later request for the order for an hour, so the queue
now excludes it instead. Details-only changes make a summary out of date when it is next opened, not through the
queue. Without Redis the writer goes ahead.

**Left for later.** The portal (row 284); the guides and the sample-case summary in Annexure E (written after the
deploy); Verification 2 and 3 on the dev database (case vectors built after the deploy, the judged recipe check on 20
cases) for the integrator; the review's seven advisories, row 300; deploy needs `migrate` (0044), `init`, a rebuild and
the `ai-writer` service up with the court-data switch carried on `up`.


## The NAPIX quota window per court family, row 224 (2026-12-06)

Built on `feature/napix-window-per-family` from `docs/design/napix-window-per-family.md` (approved by the owner on
5 Dec 2026 as written). No migration, no new table or column.

**What was built.** `integration/napix/families.py` (`FAMILIES`, `napix_family`, the `hc-` / `dc-` prefixes): any
other path, Overview included, is in neither window. The client's `RateLimiter` keeps its header state per family
(Overview in a slot of its own; the per-minute pacing stays one per client); `NapixRecorder.remaining_of(family)` /
`set_remaining` beside `last_remaining`. `services/napix_window.py`: `family_condition`, and a required keyword
`family` on `readings`, `current`, `calls_since` and `by_user`, so every caller names its family; `probes_since` counts
Bench Master or Overview rows with lane NULL inside a `queue-run` / `queue-run-second` pass. The runner reads the High
Court window only (`FAMILY = "hc"`) and probes it with the High Court Bench Master; `aslms napix-probe-rate` uses the
same call. `court_search.guard(..., family=)` with `NAPIX_DC_SEARCH_FLOOR` (default 50, 0 to 500) for `dc`; the
per-person limit is one count. `data_load.hourly_limit(..., family=)`; the load estimate's lane counts are High Court
calls only. Additive API fields: `dc_window` on `/admin/napix/health`, `/admin/data-health` (its napix block) and
`/admin/system-health`, `today.by_court` and `by_user.dc_window`, `allowance.dc` on `/admin/data-load`, `dc_window`
on `/admin/data-load/pulse`, `family` on every window model. The metric `aslms_napix_window_remaining{family}` (the
Grafana panel reads `hc`). The portal: "High Court Calls Left", "High Court Window Resets", the District Court
Allowance card on System Health, the High Court Allowance with its District Court line on Automatic Collection, the
calls bar relabelled for the High Court. CLI window lines for both families.

**Decisions.** Overview belongs to neither window (deviation from the row's suggestion "High Court = every path not
starting `dc-`": the call log shows Overview off the High Court count since 3 Nov 2026, and 51 probes since then were
read as false precise resets). **This changes napix-window decision 4**: the probe is the High Court Bench Master, not
Overview. Which allowance Overview counts against is settled by manual-case-entry round 1's live check (one extra
call, owner 5 Dec 2026). The runner's District Court branch belongs to manual-case-entry round 2. Deviations of the
build are in the design note.

## Rows 252 and 224 deployed (2026-12-06)

Deployed together from `main` at 6dff309 on the owner's go (owner present, daytime). `docker compose build` and
`docker compose --profile ops build migrate`; `api worker worker2 scheduler web pgbouncer` stopped at 08:30;
`migrate` wrote and listed the backup `20261206-0830-pre-migrate` and applied 0043 → 0044 (seed: nothing to insert;
audit row `system.migrated`); then `up` with the court-data switch and the app services and the new `ai-writer`
recreated with `--no-deps --force-recreate`. Checks: `NAPIX_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api,
worker and worker2; web build ID `hn60ndAkoePUJodqfBZxB` equal to the image's; `/` 307, `/login` 200, API health 200;
`ai-writer` healthy and idle, because the owner left `SUMMARIES_ENABLED` off until the summary screens (row 284).
Portal down 08:30 to 09:05. Court calls resumed at 09:04: the window probe is now one High Court Bench Master call
(`hc-bench-master-api/bench`), and System Health shows the High Court window and an unknown District Court window
separately. Not caused by the deploy: Backups "no restore check in the last 8 days" and the research model not yet
loaded. Row 224's CI backend job was cancelled at its 45-minute limit (slow runners; the full suite passed locally,
5,134 tests) and was rerun.

## District Court client and live check, manual-case-entry round 1 (2026-12-06)

Row 293 `dc-client-live-check`, branch `feature/dc-client-live-check`, in review. No migration, no table, and no
application path calls the District Court yet. Design: `docs/design/manual-case-entry.md` (deviations section);
report `docs/reports/2026-12-06-dc-search-live-check.md`.

**Built.** `integration/napix/dc.py` (`NapixDistrictCourt` on the shared `NapixClient`: state, district, court
complex, court list and case-type masters, case by CNR, Current Status for at most 300 CNRs, business, order, search
by case number and by filing number); in `client.py`, an HTTP 400 carrying an encrypted `{"status": ...}` is decoded
before raising (600 and 628 not found; 603-608, 619, 620, 623 input errors; any other status a protocol error); the
token-mismatch warning names the family and the call keeps the answer; `NAPIX_STATUS` gains 619, 620, 623. Settings
`NAPIX_DC_STATE_CODE` (18) and `NAPIX_DC_STATUS_BATCH` (250), in `.env.example`, read by nothing before round 4. The
probe `backend/tools/dc_probe.py` (plan `round1`, one call at a time, each attempt logged at once) and
`aslms napix-fields --dc`. The DC coverage addendum is section F of `docs/schema/napix_coverage.md`, with the field
inventory `docs/specs/napix_dc_field_inventory.md` and samples in `docs/specs/samples/dc/`; notes section 10 added.

**Live check (6 Dec 2026, 11 calls, `NAPIX_ENABLED` on for that one-off container only).** Case Number and Filing
Number searches work and both expected CNRs came back from each; "no record" is HTTP 400 with an encrypted 628 (case
type 0 also answers 628, so no input-error form was seen live and that mapping rests on the specification and unit
tests); case-type codes are per establishment (`ASKM01` 93 types, `ASJR06` 79, 11 of the 60 shared codes name
different types), so a District Court case type is stored and looked up by court and code; Current Status takes a
batch (3 CNRs tried, in the order sent, `case_type_id` null); `ASJR06` answers normally; `response_token` never
matched on District Court answers (answers kept with `token_verified = false`).

**Decisions and deviations.** The batch default is 250, not 1, because only 3 were tried and the ceiling is the
gateway's query-string limit (about 300). 600, 607 and 608 are mapped beyond the 628 and 603-606, 619, 620, 623
named in the design. Overview counted against the District Court allowance (998, 997, 996); the change to
`families.py` was not made here (outside this row's scope, touches row 224), see follow-up row 302. The DC coverage
test checks paths only, because its columns arrive with migration 0045.

**Left for later.** Overview into the `dc` family (row 302); the owner's approval of coverage addendum section F
before migration 0045; round 2 (row 294) builds the courts tables and the runner's District Court branch.

## District Court coverage addendum approved; Overview into the `dc` family with row 294 (2026-12-06)

The owner approved section F of `docs/schema/napix_coverage.md` (the District Court coverage addendum, finalised by
row 293) as written on 6 Dec 2026; migration 0045 of row 294 `courts-and-forums` is written from it and from the
design's "Migration 0045" paragraphs. The owner also placed row 302 inside row 294: `overview/overview` moves into the
`dc` family in `integration/napix/families.py` (row 293's live check showed Overview counted against the District
Court allowance: 998, 997, 996), with the windows, the Connection test guard and their tests updated in that cycle.

## Courts and forums, round 2 of manual case entry (2026-12-06)

Row 294 `courts-and-forums` (branch `feature/courts-and-forums`, tests and review passed, in review). Row 302 (Overview
into the `dc` family) is done inside it. Design: `docs/design/manual-case-entry.md` (round 2 deviations listed there);
as-built schema in `docs/schema/schema.md` ("Courts and forums") and DB_STANDARD v1.6.

**Built.** Migration 0045: one `courts` list for every court and forum (`est_code` nullable, `court_level` gains `sc`,
`tribunal`, `other`, new `napix_family` hc / dc / none, the District Court columns of coverage addendum section F),
forum case types in `case_types`, and `case_processes`. `SCI` (Supreme Court) in the seed. Services: `courts_admin.py`
(the Courts and Forums admin API, function `admin.courts`, audit actions `court.*` and `case_type.*`), the masters sync in
`masters.py` (`sync_dc_masters`, `dc_plan`, `sync_hc_case_types`), and the District Court dossier, Current Status and
Show Business apply in `cases.py`. API: `/admin/courts*`, `/admin/case-types*`, `/reference/courts`, `court_levels` on
`/reference/labels`. Commands: `aslms masters sync [--dc [--dry-run]] [--hc-case-types CODES]`, `aslms courts list`. Job:
`masters-dc-weekly`, Sunday 04:45 IST. Runner: a `dc_*` masters row is claimed only while the District Court window
allows; new queue priority `masters_dc` (65). Overview moves into the `dc` family (`families.EXTRA_PATHS`).

**Decisions and deviations.**
- `ck_courts_dc_napix` is written `court_level <> 'dc' OR napix_family IS NOT NULL`: the design's `= 'dc'` form lets a
  NULL family pass a CHECK (found by `test_courts_family_checks`).
- The design's `master_sync.py` and `dossier.py` are the existing `masters.py` and `cases.py`.
- No separate District Court probe: the High Court Bench Master stays the window probe (row 224).
- An establishment listed under two districts stays under the first and is reported `also_listed`; one whose code
  collides with an office code or another court is skipped and reported.
- Review finding (7 Dec): every master call row is committed apart (a failed call's row survives); a failed District
  Court call is counted, named and skipped as the runner does, nothing held changed; authentication errors stop the
  run; CLI exit 1 (skipped calls), 2 (stopped).
- Insights case-type lists show High Court seats and forums only, not per-establishment District Court types.

**Left for later.** The live run of the masters sync (row 304); manual case entry rows 295 to 299 (entry service,
recheck, portal, import, guides); row 253 after them.

## Manual case entry, round 3 of manual case entry (2026-12-07)

Row 295 `manual-case-entry` (branch `feature/manual-case-entry`, built 7 Dec 2026, tests and review passed, in review;
backend only, no screen). Design: `docs/design/manual-case-entry.md` (round 3 deviations listed there); as-built
schema in `docs/schema/schema.md` ("Manual case entry"), migration 0046.

**Built.** Migration 0046: `case_entries` (one row per case entered by hand, linked to its case and court), the
append-only `case_entry_versions`, `case_entry_lookups` (the looks at ASLMS and the court before a save), the link
candidates (used from round 4), `case_chain_links`, `orders.source` (an uploaded court order is an `orders` row of
source `upload`) and the Insights entry group. Services: `case_entry.py` (lookup, save-and-claim with `via_entry` and the
officer as claimant, Edit Entry with history, Update After Hearing, the duplicate stop, Ask the Holding Department,
uploaded court orders), `case_chain.py`, `domain/entries.py`; next-hearing projection in `next_dates.py`
(`project_entry_date`). API: `/case-entries/*` under the function `cases.enter` (`cases.enter_bulk` for round 6);
the API reference regenerated. Settings: `ENTRY_LOOKUP_TTL_MINUTES`, `ENTRY_RECHECK_DAILY_DAYS`,
`ENTRY_RECHECK_WEEKLY_DAYS`. Lookup runs ASLMS first, then NAPIX by court family; Insights reader version 3 reads the
entry group.

**Decisions and deviations** (the full list is in the design note's Deviations, round 3).
- The migration was autogenerated against a scratch database at 0045 and reviewed; actor foreign keys written with
  their tables; the lookups CHECK accepts a found lookup with candidates and no `found_case_id`.
- `uploaded_order` is not among the general upload types; only the court-order form of a manual case offers it
  (round 5). A file already uploaded as an order of the case is refused as `duplicate`.
- Confirming one of several candidates claims the chosen court record; the dossier is fetched by the queued court
  refresh every claim already starts, so the lookup stays the only inline court call.
- A case entered by hand with no court CNR is left out of the Sunday first-fetch sweep, Data Gaps and the load report's
  provisional count (reported apart as `cases.entered_by_hand`).
- An uploaded court order is in the Case Assistant's court-order corpus (never twice as a filing), cited with
  `uploaded_by`; a manual case's typed details go only to those who may open the case.
- An uploaded order waits as `pending` for a CNR like every court filing; one on a forum case, which never gets a CNR,
  therefore stays `pending`. Open owner question: send such orders with no CNR once the real connector's case key
  is known (row 36)?
- District Court lookups are held (`case_entry.DC_LOOKUPS_LIVE` is `False`): a lookup there makes no court call,
  answers `unavailable` with reason `napix_off`, and the save starts the re-check ladder. Round 4 sets it `True`.
- The reports' Court and Forum filter (decision 47's last point) is deferred to round 5.
- **Extra review fix round (9 Dec 2026), at the owner's request.** After review round 3 the three blocking findings
  and one regression found when they were re-reviewed were fixed outside the loop (6c47ff5, 5982e26, 357037c).
  Edit Entry projects the next hearing again only when the date or the status changes, so a correction of other
  fields no longer reopens a manual date that a later uploaded-order reading closed, and a disposal closes the open
  manual dates. `POST /case-entries/ask-holder` takes the asker's own unexpired `held_elsewhere` lookup in place of a
  case id; every other case gets one answer, 409 `lookup_expired`, so the route is no oracle. A reviewer checked the
  first two fixes; the third was checked against the reviewer's scenario.
- The eight remaining advisories are one follow-up row, 306.

**Owner decisions recorded 7 Dec 2026.**
- (a) Rows 268 and 271 are built together as one small cycle after row 299 and before row 253. In row 271 a shared
  Insights link to a view the viewer may not see opens the viewer's own view with a short note and a Clear Filters
  button. Point 5 of row 271 is done by row 269 and point 3 is gone with row 286 (to be confirmed in that cycle).
- (b) Rows 293, 294 and 295 are deployed together as soon as row 295 merges, without waiting for night, followed by
  the District Court masters sync (`aslms masters sync --dc`) and the High Court case types for GAHC02 to GAHC04
  (`aslms masters sync --hc-case-types`); the owner approved both court steps (row 304).
- (c) A documentation cycle straight after that deploy, before row 296, brings the Software Documentation and the
  Hosting Guide fully up to date (rows 276 and 290 folded in, plus rows 224, 252, 274, 281, 283, 286, 287, 288, 293,
  294, 295 and the backup service check): row 307.
- (d) The backup service had been stopped since 25 Oct 2026 and was restarted on the deployed code; the 12:30 backup
  and a restore check (revision 0044, 0 mismatches) passed. After every deploy check that `aslms-backup-1` is up
  (runbook section 6, step 5).

**Left for later.** Row 296 (re-check ladder job, link candidates), 297 (portal), 298 (Excel import), 299 (guides),
306 (advisories), 307 (guides catch-up); row 253 after them. The two Word guides and the Process Workflows document
are not changed here: nothing is deployed and no screen exists yet, and row 307 brings the guides up to date after
the deploy.

## Manual case re-check (2026-12-09)

Row 296 `manual-case-recheck` (round 4 of 6 of manual case entry; branch `feature/manual-case-recheck`, built 8 to 9 Dec
2026, tests and review passed, an extra fix round on 11 Dec 2026, in review; no migration). Design:
`docs/design/manual-case-entry.md` ("Round 4" deviations); runbook `docs/operations.md` section 30.

**Built.** `services/entry_recheck.py` (the re-check ladder, link candidates, This Is Our Case adopt or reverse
merge, `on_dossier_applied`), `services/hearing_reminders.py` (the 07:30 IST Enter What Happened reminder), the
`entry-recheck` job (05:40 IST) and `hearing-update-reminders` (07:30 IST), the hold-back of a court row that may be a
manual case (`visibility.held_back`, `in_pool`), `case_dedupe.merge_court_row`, District Court routing of dossier,
order and status work and a District Court branch of the 22:00 refresh, `aslms case-entries status|recheck`.
`DC_LOOKUPS_LIVE` is now `True`. New settings `ENTRY_RECHECK_DAILY_MAX_HC` (200), `ENTRY_RECHECK_DAILY_MAX_DC` (500)
and `ROLLING_REFRESH_DAILY_MAX_DC` (300). New enum-code and audit-action names; the API reference regenerated.

**Decisions and deviations** (the full list is in the design note, Round 4).
- The ladder also pauses while a link candidate is open; a Closed case's re-check makes no call.
- A re-check looks in the database first (candidate `found_by` `pipeline`, outcome `found_held`, no court call); only
  otherwise is the one court search made. Outcomes `found`, `found_held`, `not_found`, `input_error`.
- No link without This Is Our Case (review fix): `on_dossier_applied` links only the CNR the holder confirmed; a
  manual case's Fetch From Court answers 409 `manual_entry` unless that confirmation gave it a CNR.
- A superseded candidate is no decision and may be proposed again (the unique `(entry_id, cnr)` of 0046 keeps one
  row, reopened); Not Our Case bars a CNR for good. A confirmation ending `held_elsewhere` is status `confirmed`.
- Fetch From Court runs by the case's court family (`court_search.fetch_family`); a forum or a District Court case
  with no CNR answers 400 `bad_input`; a missing District Court client is 503 `napix_off`, never sent to the High Court.
- A claim of a held-back court row answers 409 `held_back`; the engine expires its open engine recommendations and
  writes none until the decision.
- Row 306 points folded in where this round touches the same code (Edit Entry restarts the ladder only for a field
  the re-check searches by; `_same_search` reads the configured `NAPIX_EST_CODE`).
- **Extra fix round (11 Dec 2026), at the owner's standing choice of one.** Review round 3 left two blocking findings
  and a re-review found a third point; all were fixed outside the loop and an independent re-review confirmed each
  with no regression; the full suite passed (5355 passed, 3 skipped).
  1. 4d9e861 The ladder by IST day: a rung keeps the exact time but the 05:40 job queues every entry due before
     00:00 IST tomorrow (`entry_recheck.due_before`); a strict `rung <= now` had made the daily ladder run every other
     day and the weekly one every 8 days.
  2. 89b9246 Status batches per court family: District Court refs `dc:<date>:<n>` no longer break data-health's High
     Court `status_batches`; an additive `status_batches_dc` block and two report columns (District Court Status
     Batches Done and Failed); one helper `reporting_common.batch_day_of`. The portal does not show the block yet.
  3. d5851a2 Claim offered only from the pool: the case page, Search, the cause list and the State dashboard read
     `visibility.in_pool`, so a held-back court row is not offered a Claim that answers 409 `held_back`.
- The ten remaining advisories (six from review rounds 1 to 3, four from the re-review) are one follow-up row, 309.

**CI time limit (owner, 10 Dec 2026).** The owner approved raising the CI backend job's time limit from 45 to 90
minutes (commit 5252f21): the suite of about 5,300 tests no longer fit in 45 minutes and was cut off on 7 Dec and
twice on 9 to 10 Dec. The first complete run then found one real failure, the summary writer's job name `ai_writer`
in no start-up repair set (left by row 252), fixed on main by 3bc7e0e (`AI_WRITER_JOBS`). CI on main has been green
since (run of 10 Dec, 59 minutes). Splitting the backend suite into parallel parts is a later step (row 310).

**Deploy.** A rebuild and restart only, no migration: recreate `api worker worker2 scheduler` with `--no-deps
--force-recreate` and the court-data switch on; check that `aslms-backup-1` is up.

**Left for later.** Row 297 (the portal for manual case entry, including the re-check screens and the
`status_batches_dc` block), 298 (Excel import), 299 (guides), 309 (advisories), 310 (CI split); row 253 after them.
The two Word guides and the Process Workflows document are not changed here: no screen exists yet and the guides
catch up in row 299 (the runbook, section 30, is written).

## 2026-12-11 — pgvector build from PGDG's archive

CI on main failed at the image build on 11 Dec 2026 (run 48833309946): PGDG withdrew the pinned pgvector build
`0.8.7-1.pgdg13+1` from its live repository. The live repository now offers only `0.8.7-1.pgdg13+2`,
`0.8.7-2.pgdg13+1` and `1.0.0-1.pgdg13+1`, and every one of them depends on `postgresql-16 (>> 16.16)`, so taking
any would replace the 16.15 server (the reason for the `+1` pin, research-index Deviations 14). The pin is kept: the
Dockerfile and the CI step add PGDG's signed archive (`https://apt-archive.postgresql.org/pub/repos/apt
trixie-pgdg-archive main`, the same PGDG key the image carries) and install the same build from there. The archive
answers on https only, so `ca-certificates` is installed for the download and purged after; the image gains no
package but pgvector, the server stays 16.15, and the `vector.so` built today is byte-identical to the deployed one.
The guard test `test_pgvector_pin_same_in_dockerfile_and_ci` checks the archive line in both. No redeploy is needed:
the running `postgres` image already holds this build. A move to PostgreSQL 16.16 (and a newer pgvector) is a
separate owner decision, with a restart of `postgres`.

## Manual case entry portal, round 5 of manual case entry (2026-12-11)

Backlog row 297 `manual-case-entry-portal`, branch `feature/manual-case-entry-portal`, in review. No migration. The
design is `docs/design/manual-case-entry.md` ("Round 5"); this entry keeps the decisions and deviations.

**What was built.**
- Screens (frontend): Enter a Case (`/case-entries/new`, the Action dialog's stepper laid on a page so Search or a chain
  suggestion can pre-fill it through the address), the match comparison with Confirm and Claim, the Manual Entry badge
  and the Entered by Hand rail card, the Entry Record on Details, Edit Entry, Update After Hearing, the Case Chain panel
  leading Linked Cases (Link Another Stage, This Is Our Case, Not Our Case, End Link), Administration Courts and Forums
  with their case types (`/admin/courts`, `/admin/courts/{id}`) and Missing Case Type? Ask for It through the General
  Request dialog.
- Read-only server additions (owner, 12 Dec 2026): `GET /dashboard/me` gains the attention kinds `hearing_update_due`
  (Enter What Happened) and `manual_no_next_date` (No Next Date), sharing the 07:30 reminder's rule
  (`hearing_reminders.due_stmt`, `without_date_stmt`); `GET /case-entries/subject-groups` behind `cases.enter` answers the
  active Insights subject groups (id and label only) so any officer who may enter a case can choose the group. The
  Case Assistant's My Work names the new kinds alike. API reference entries and `docs/api/openapi.json` regenerated.
- Screen check: 21 new states and three routes; run `20261212-0834` on a private network, 1,124 tests at 375, 768,
  1024 and 1280 px, 0 findings.

**Decisions and reasons.**
- Enter a Case is a page, not a dialog, so an address can carry what Search or a chain suggestion already knows.
- The department is chosen in step 1 for a login entering for several departments: the lookup's band and the holder
  rule depend on it.
- Holder actions show by function and the holder rule as the page can see it; the API keeps the exact rule and its 403
  `not_holder` is put in words. Nothing is hidden by the frontend alone.
- Update After Hearing asks for decision 44's tick "This is the court's order as issued" and saves nothing until it is
  ticked (a review fix: the first build sent `true` without the tick). No deviation from decision 44 remains.
- Confirm and Claim is the whole button label, with "For: <department>" printed above, because a department's full name
  made the button wider than a phone; the band badge reads "Strong Match for Your Department" / "Possible Match for Your
  Department".
- The Entry Record still does not print the Insights group (names readable only with `admin.insights_groups`).
- A date in a server detail stays whole (`keepDatesWhole`, no-break spaces) after the screen check found "Entered by
  hand on <date>" breaking at 1280 px.
- The District Court Allowance screen-check locator now takes the innermost section (row 224's card sits inside Court
  Connections); no screen changed.

**Deviations from the design note.** The Dashboard's two attention items and the Insights group choice for officers were
not in the round 5 design; the build stopped on them on 11 Dec and the owner settled them on 12 Dec: add as read-only
server additions in this round. The reports' Court and Forum filter (decision 47's last point) moves to row 311.

**Infrastructure note.** On 11 Dec 2026 PGDG withdrew the pinned pgvector build (`0.8.7-1.pgdg13+1`) from its live
repository; `main` (bac55a2) installs the same build from PGDG's signed archive and logged it there. It is kept as it
is when this branch merges; nothing in this round touches `infra/postgres`.

**Left for later.** Row 311 (reports' Court and Forum filter, todo); row 298 (Enter From a Sheet with `cases.enter_bulk`
and the sheet screens); row 299 (guides: the Word guides and Process Workflows are not changed here and catch up with
the chapter on entering cases); rows 306 and 309 (advisories); the owner's browser check per the design note's
Verification; the deploy is a rebuild of `api` and `web` with the court-data switch on. Rows 268 and 271 follow row 299,
then row 253.

## Case entry import, round 6 of manual case entry (2026-12-12)

**What was built (row 298 `case-entry-import`, migration 0047).** A department's case register entered from an Excel
sheet, in three audited steps. Check (the sheet is scanned by ClamAV, read in memory and never stored; only its SHA-256,
name, size and parsed rows are kept; no court call), Check the Court Records (one queued `entry_lookup` per row, lane
`request`, priority 40, spread over the hours at the caps) and Apply with a 12-character fingerprint (each saved row is
the applying officer's own claim; a row held by another department is never claimed). Tables `case_entry_imports` and
`case_entry_import_rows`, the foreign key `case_entries.import_row_id`, `fetch_kind` `entry_lookup`, function
`cases.enter_bulk` (Department Administrators by default); `services/case_import.py`, `GET/POST /case-entries/imports*`
and the template download; the 03:50 IST job `case-imports-abandon` (7-day close); `aslms case-entries import`; settings
`CASE_IMPORT_MAX_ROWS` 500, `CASE_IMPORT_MAX_BYTES` 5,242,880, `CASE_IMPORT_LOOKUPS_PER_HOUR_HC` 150 and `_DC` 400;
the screens Enter From a Sheet (`/case-entries/imports`) and the sheet page (`/case-entries/imports/[id]`); six new
screen-check states (run `20261212-1541`, 1,156 tests, 0 findings). Runbook section 31; schema.md section "Bulk entry
from a sheet"; design note "Round 6".

**Decisions and reasons.**
- Hourly caps are kept by `not_before` on the queued lookups, so the queue's lanes, priorities and the family windows of
  row 224 apply as to any work and a sheet never starves the daily cycle.
- With the court-data switch off nothing is queued: rows become `unavailable` (`napix_off`), are saved as manual entries
  and are re-checked by round 4's ladder, so a sheet is never stuck.
- Bulk lookups are not a person's searches: the audit row says `via: "import"` and they are left out of the officer's
  hourly search limit.
- Apply uses the row's own lookup (`case_entry.save(lookup_row=...)`), since a sheet's lookup may be days old; a row
  decided from ASLMS's records gets a fresh local lookup, no call. Every save is `origin = import`.
- Found-and-ticked rows are claimed with the court's record; found-not-ticked and found-with-several-records are
  `skipped` (not an exact match, never tickable in bulk); not found, unavailable and not covered are entered by hand and
  claimed; held, already yours and repeats keep their state. A failing row is skipped inside its own savepoint.
- Several unclaimed ASLMS records with the same court, type, number and year are never named by the lookup: it is
  `found` with `candidates` (also on Enter a Case). A row's own single-record lookup decides the row at every refresh,
  so Apply no longer answers `lookups_pending` forever.
- Check the Court Records may run again on a `ready` sheet while a row waits again, re-queuing with `requeue` and
  `as_new`; Apply's `lookups_pending` and `fingerprint_changed` commit the refreshed rows.
- No Assign Now in bulk; the department assigns afterwards as for any claim.
- Two CHECKs beyond the design (`ck_case_entry_imports_abandoned`, `ck_case_entry_import_rows_applied`) and two audit
  actions beyond it (`case_import.refused`, `case_import.abandoned`).

**Deviations from the design note.** The two extra CHECKs and audit actions above; the 7-day close as its own job; the
review fixes of 12 Dec 2026 (reused searches, several court records, re-queue) are recorded in the design note.

**Left for later.** Row 299 (guides: the Word guides and Process Workflows catch up with the chapter on entering
cases, so they are not changed here); the owner's browser check per the design note's Verification. Deploy: the
`pre-migrate` backup, the `migrate` step (0047), `init` (the seed gives `cases.enter_bulk`), rebuild and recreate
`api worker worker2 scheduler web` with the court-data switch on.


## Manual case entry guides (2026-12-13)

**What was built.** Documents only (backlog row 299, last round of the design `manual-case-entry`); no application
code, table, endpoint or migration. Software Documentation 1.16: section 4.18 "Entering cases for every court"
rewritten in place as the walk-through of the screens (so the numbers of sections 5 to 13 stay as cited), a new
Annexure F on the court list, sections 5.2, 5.4, 5.6, 9.4, 13.2 and Annexures A, B, C brought up to date. Hosting
Guide 1.9: section 9.10 for the operator (runbook sections 30 and 31, the three jobs, migration 0047). Process
workflows section 4.11 rewritten as the walk-through. Both guides regenerated from their `build.js`.

**Decisions and reasons.**
- Annexure F gives the District Court establishments and case types in general words and points to the Courts and
  Forums screen, because the counts change with the court's lists; the dated figures stay only in section 13.1.
- The Hosting Guide's sheet command reads the sheet from standard input (`import -` with `docker compose exec -T`),
  which the CLI supports, so the operator never copies a sheet into a container.
- `docs/software-documentation/ref.json` was re-read from the seed (63 functions, 10 user types; it had 62) and a unit
  test (`test_guides_ref_snapshot.py`) now fails when the snapshot and the seeded codes differ.

**Deviations.** The design names the chapter and Annexure without placing them; placement is recorded in the design
note's guides section.

**Left for later.** The owner's reading of the guides and browser check of manual case entry; rows 268 and 271 as one
small cycle, then row 253. Schema: no change.


## State Insights follow-ups (2026-12-13)

**What was built.** Backlog row 315 `state-insights-followups`, rows 268 and 271 folded in (owner, 7 Dec 2026; design
approved 13 Dec 2026). No migration, no new endpoint, field or error code, no schema change.
- **The case-type save race (row 268).** `insights_groups.set_case_types` reads each line `SELECT … FOR UPDATE`, inserts
  a missing one with `ON CONFLICT (case_type_id) DO NOTHING RETURNING id` and, when another transaction placed or saved
  it meanwhile, reads it again and updates it: a save made while the 10-minute refresh holds an uncommitted seed line
  waits for it and answers 200 with the person's choice (before: 500 and the choice lost), the audit `before` naming the
  group actually replaced. The refresh places the seed lines in a short committed transaction of its own before the
  build (`insights_facts.run_refresh`, used by the `insights_refresh` task and `aslms insights refresh`; `refresh()`
  places none and records `case_type_lines` passed to it). Writers take the lines' locks in case-type id order
  (`place_seed_case_types` inserts in that order; `set_case_types` writes in it and answers in the request's order);
  `set_categories` locks its whole batch in id order first, the order the rebuild's `discover_categories` updates in.
- **The Insights page (row 271).** A Compliance cell in the State scope sets the department, Claimed and the compliance
  filter, keeping a department and Claimed already selected; its second click removes the compliance filter only
  (`complianceToggled`, `complianceSelected`). A shared link to a view the viewer may not see (`scope=state` without the
  State view, another department for a viewer who is not State-wide) or with filters of the other kind of view (`dept`
  and `band` in a department view, `unit` in the State view) is fitted from `GET /insights/scopes` before any count is
  asked (`fittedToViewer`): the viewer's own view, the address replaced, a note with Clear Filters; when scopes is out
  of date and the overview still answers 403, one fallback to the default view. The chart grid is one column below the
  shell's 820 px phone layout and two at 1,024 and 1,280 px. Point 3 (State Cases) was already done by row 286 and is
  held by its tests; point 5 by row 269 (`next` 16.4.6; `npm audit --omit=dev` 0 vulnerabilities on 13 Dec 2026).

**Decisions and reasons.**
- Both fixes of row 268 are kept: the locked read and conflict-tolerant insert remove the 500 (also for two Super
  Administrators saving one new line), and the short placement transaction keeps a save from waiting on a build of up
  to 5,000 cases. `ON CONFLICT DO UPDATE` was not used, because it cannot tell an insert from an update for the audit
  `before` or an unchanged choice.
- The page decides the fit from the scopes answer and never sends the unfitted request; the server's refusals are
  unchanged, so the API, the export and other readers still answer exactly what is asked.

**Deviations from the design note.** Eleven small ones, all in the note's Deviations: the pressed-rule helper, the
batch checked before writing, fresh reads after the category lock, the overview waiting for fitted debounced filters,
no banner flash during the one refit, `page` and `sort` kept by the fit, the note's layout, the regenerated layout
signature, the screen-check plumbing, the shared test helpers and the guides left unchanged.

**Left for later.** The owner's browser checks of the design note's Verification (points 4 to 6). Deploy: together with
row 298 in one downtime after this row merges (the `pre-migrate` backup, the `migrate` step for 0047, `init`,
`docker compose build`, the app services recreated with `--no-deps --force-recreate` and the court-data switch on).

## Precedent notes, round 1 backend (2026-12-14)

Row 253 `precedent-notes` (design `docs/design/precedent-notes.md`, approved by the owner on 26 Nov 2026; branch
`feature/precedent-notes`, in review; the screens are row 285).

**What was built.**
- Tables by migration 0048: `precedent_notes` (an officer's private note: the issue, the filters, the cap),
  `precedent_note_versions` (one per request and per Write Again, with state, retrieval counts, candidates, stop reason)
  and `precedent_note_entries` (append-only, one per court order read: its sources, the checked holding, reasoning and
  directions, the PDF and text fingerprints, the quotes). Enum types `precedent_version_state` and
  `precedent_entry_state`; triggers `aslms_precedent_note_touch` and `aslms_precedent_version_freeze` (a finished version
  never changes; no delete).
- Services `precedent_notes.py` (request, limits, prompt and checks, the note view), `precedent_sources.py` (the text
  given for each order, matched passages first), `precedent_render.py` (grouping by year and outcome, left-out list,
  citations, copy text), `precedent_runner.py` (the runner) and `research_search.py`; the search is row 251's hybrid
  search with `substantive_only` always set.
- Endpoints under `assistant.use`, each serving only the caller's own notes: `POST/GET /assistant/precedent-notes`,
  `GET /assistant/precedent-notes/{id}`, `POST .../versions` (Write Again) and the citation passage route; the court-record
  view accepts `precedent_version`; `GET /assistant/status` gains `precedent`; data-health gains the `precedent_notes`
  block. Audit actions `precedent_note.requested` and `precedent_note.written`, counts only.
- `aslms precedent-notes status | search | check`; eight settings `PRECEDENT_NOTES_ENABLED` (false) and
  `PRECEDENT_NOTE_CASES`, `_SECONDS`, `PRECEDENT_CALL_SECONDS`, `_ENTRY_TOKENS`, `_ORDER_CHARS`, `PRECEDENT_NOTES_PER_DAY`,
  `PRECEDENT_QUEUE_MAX` in `.env.example`; preflight checks; runbook section 32. The API reference and the frontend
  schema snapshot were regenerated.

**Decisions and reasons.**
- One local-model call per order, written from that order's current reading only, so every point is cited to one order
  and page and each sentence can be checked against its source; the model writes no opening passage across cases
  (open question 3 (a): a generalising sentence can pass every word check and still be wrong).
- Judgments and substantive final orders by default, interim only when ticked (question 1 (a)); allowed by
  `assistant.use` with per-officer and queue limits (question 2 (a)).
- Built locally ahead of SourceTrace, a recorded deviation from plan 3.2 and 5.9 (decision 1, confirmed by the owner).
- Court information only; notes, remarks, internal documents and drafts never enter; visibility as the Assistant's.
  The note is private to the officer and carries no `ref_no`.

**Deviations from the design note** (twelve, all in its Deviations section): migration number 0048; the writing contract
of row 252 reused with three small additions; the runner lives in the api process because row 252's `ai-writer` needs a
case and waits for idle court work, and row 252's background writing now yields to a note being written; sources in
their own module; case sheets not searched; quote shape; the court-record parameter is `precedent_version`; Title Case
label; no second index; failed-entry families; tests start the runner themselves; data-health `timed_out` parts.

**Left for later.** Row 317: the owner's live checks (Verification points 2 to 5 and 7) and the guides (Software
Documentation 6.5, Annexure E worked note, Process Workflows), which need the real model; the guides are unchanged in
this cycle and `docs/ASLMS_Process_Workflows.md` is not changed because nothing a user can do changes while the switch
is off and there is no screen. The portal is row 285. Deploy: `pre-migrate` backup, the `migrate` step (0048), build,
recreate the app services with the court-data switch on, `PRECEDENT_NOTES_ENABLED` left false until the live check.

## Rows 298, 315 and 253 deployed (2026-12-15)

Deployed together from `main` at f8cee31 on the owner's go (owner present, daytime), while row 284 builds on its branch.
Images built from a clean detached worktree of `main` (`docker build` of `backend`, tagged for api, worker, worker2,
scheduler, init, migrate, ai-writer and backup; `docker build` of `frontend`); `api worker worker2 scheduler web
ai-writer pgbouncer backup` stopped at 13:48; `migrate` run with an override mounting the worktree's `backend` at `/src`
("the image matches ./backend (migrations up to 0048)"), wrote and listed the backup `20261215-1349-pre-migrate`
(about 52 minutes) and applied 0046 → 0047 → 0048 (seed: `ref_permission` +1, `role_permissions` +9; audit row
`system.migrated`); `init` found nothing to insert; then pgbouncer and the app services started with the court-data
switch and `--no-deps --force-recreate`, and `backup` with `--profile backup`. Checks: `NAPIX_ENABLED` true in api,
worker and worker2; web build ID `X0QQngdbRK8QxLqD8nQkd` equal to the image's; `/` 307, `/login` 200, API health 200;
`/case-entries/imports` and `/assistant/precedent-notes` answer 401 (routes present); `alembic_version` 0048; System
Health: every ASLMS service Working, both models loaded, Backups Working. Portal down 13:48 to 14:42. The first
`migrate` attempt stopped at once on `docker compose run --no-build` (no such flag) and touched nothing.
`PRECEDENT_NOTES_ENABLED` stays false until the owner's live check (row 317) and `SUMMARIES_ENABLED` off until row 284.
Not caused by the deploy: Case status "Unsteady" (61 % in 24 h, median 36 s), the court's own slowness.

## Similar cases and AI summaries in the portal, round 2 of row 252 (2026-12-15)
**Built (row 284, branch `feature/similar-and-summaries-portal`, in review).** Frontend only: no table, endpoint, field,
setting, job, function or migration. Design `docs/design/similar-and-summaries-portal.md` (approved by the owner on
15 Dec 2026 as written, with its five recommendations).
- **AI Summary tab** (`/cases/[ref]/summary`), second after Overview, shown when `showsAssistant(me)` holds. The AI label
  strip, facts line, parts under the server's headings with citation buttons, orders not read, the removal block, the
  Versions history (`?version=`), every state in words. Opening it is the "first open": the portal sends
  `POST /cases/{ref}/summary/request` once per visit when the state asks for one; it polls every 15 s while writing or
  refreshing, only while the page is visible.
- **Similar Cases tab**: matching passages with the court's page text highlighted, Court Record Only for a case the asker
  may not open, Ask About Similar Cases.
- **Order summary block** under What the Order Says, for judgments and final orders only.
- **Find Cases Like This** and the chosen-cases chip (up to 10, the `cases` filter) on All Court Orders; the AI Summaries
  section on Data Collection (and Cases Ready for Similar Cases on the Research Index section).
- uicheck gained seventeen states at four widths; `lib/summaries.ts`, `lib/chosenCases.ts` and the `summaries` and
  `similar` component folders hold the screens.

**Decisions and reasons.**
- The tab is named "AI Summary", not "Summary", so it does not read like the header region "Case Summary" and says at once
  the text is written by AI. No `/assistant/status` call on the case page, since a read can start the model loading.
- The summary request is asked only by the current view; an older `?version=` sends none.
- Find Cases Like This shows the server's excerpt and opens the order at its page; there is no highlighted passage view
  because round 1 has no passage route for a search result (flagged to the owner).
- Chosen cases are stored as ids only; the case numbers are kept in the browser tab, so after a reload the chip says
  "10 Chosen Cases".
- One backend test added (`test_summary_passage_ref_is_item_index_in_parts_order`): the portal counts `ref` over the
  parts in the order the API returns them, which the passage route reads over the stored sections.

**Deviations from the note** are listed in its Deviations section (twelve: the order block's state lines, the kit
`CharCounter`, the chosen-cases list as a line and not a popover, Versions on the label strip, the Closeness hint as a
muted line, two Title Case labels, the Summary Writer's "Last Seen" badge, a 422 `?version=` treated as 404, the research
tools group, no request from an older version, uicheck state 15, the fixtures answering both POSTs without acting).

**Left for later (row 319).** The owner's browser check with summaries still off and the integrator's case-vector check
(Verification 3 and 4); the scripted-writer check in a test database (5); `SUMMARIES_ENABLED` is the owner's step (6);
the two optional server additions above; the Word guides and the `ai-writer` runbook section (row 308). Deploy: rebuild
`web` (and `api` only if the owner turns the switch on, with the court-data switch on every `up`). Process Workflows and
operations are unchanged: nothing a user can do changes while the switch is off. `docs/schema/schema.md`, `.env.example`
and `docs/team/README.md` need no change (no table, variable or command).

## Row 284 deployed (2026-12-17)

Row 284 `similar-and-summaries-portal` (merged as 03ce466, report 0ba76dc) deployed 17 Dec 2026 at 13:11 IST from `main`
at 0ba76dc, on the owner's go: `aslms-web` built from a clean worktree of `main`, `web` recreated with `--no-deps
--force-recreate` and the court-data switch on; no migration, no other service touched; portal down 13:11:31 to 13:11:39.
Checks: web `.next/BUILD_ID` `Gs60sB8h6yAEH_-SE6vYL` equal to the image's, `/` 307, `/login` 200, `NAPIX_ENABLED` true in
api, worker and worker2, `aslms-backup-1` up. `SUMMARIES_ENABLED` stays off until the owner's step (design Verification
6); with it off the AI Summary tab and the order summary block say summaries are not switched on.

## Precedent notes in the portal (18 Dec 2026)

**Built (row 285 `precedent-notes-portal`, round 2 of row 253; design `docs/design/precedent-notes-portal.md`, approved by the owner 17 Dec 2026 with the six recommendations).** Frontend, with one read-only server field. No table, column, reference code or migration.
- **Write a Precedent Note dialog** on All Court Orders (issue, the tab's Search Filters shown read-only, Cases at Most), shown only when the server says notes are on.
- **Precedent Notes card** on the Assistant page listing the officer's own notes with their states and the lock line.
- **Note page** `/assistant/precedent-notes/[id]`: progress while queued, searching and writing (entries appear together when the version ends), entries grouped by year then outcome, citations opening the passage at its page, Copy to Note (full or brief copy), Write Again with the versions history, and the words for cut-short, no-match and failed versions.
- **Court-record view** reached from a citation of any case with `precedent_version`.
- **Precedent Notes section on Data Collection** (counts only, from round 1's data-health block).
- **Read-only addition:** `version.id` on `GET /assistant/precedent-notes/{id}` (`PrecedentVersionOut.id`, `precedent_notes.version_out`), with its line in the API reference, regenerated `docs/api/` files and `schema.d.ts`; one backend test (`test_note_view_carries_version_id`).
- Twenty uicheck states at four widths with fixtures in `frontend/e2e/fixtures/precedent.ts`; component tests in `precedent.test.tsx` and `lib/precedent.test.ts`.

**Decisions and reasons.**
- A note is the officer's own on every screen; another officer or the Super Administrator gets 404, drawn as "This precedent note is not one of yours, or it does not exist." The issue's words appear only on the list card and the note page, never in the address, tab title, breadcrumb, toast, storage or any other screen.
- `version.id` was taken as open question 1 (a), so every citation reaches the court-record view as the parent design intends; it changes no behaviour.
- The note has its own page, not the thread column (it needs an address for a version); entries are shown together when written, not as written, so they do not move above the reader.
- A Data Collection section was added although the parent list did not name it, so the switch, queue and outcomes are visible without the command line.

**Deviations from the note** are in its Deviations section (ten: "Cases at Most" and "Median Time Per Note" for the Title Case guard, list-card rows as links, breadcrumb with plain "Precedent Notes", the contents line always shown, `SummaryRemoved` taking `title` and `lines`, Copy to Note's Continue waiting for the note limit, the newer-version read under its own query key, the source dialog's footer in one wrapping group, twenty uicheck states).

**Left for later (row 321).** The owner's browser checks (notes off, then on after row 317's live checks); the integrator's uicheck run and test-database check; the two wordings that follow row 318; the guides remain row 317. Deploy: rebuild `api` and `web` with the court-data switch on every `up`; `PRECEDENT_NOTES_ENABLED` stays false until the owner's step. Process Workflows and operations are unchanged while the switch is off; `schema.md`, `.env.example` and `docs/team/README.md` need no change (no table, variable or command).

## Row 285 deployed (2026-12-18)

Row 285 `precedent-notes-portal` (merged as f763564, report 0fe4d4d) deployed 18 Dec 2026 at 14:09 IST from `main` at
0fe4d4d, on the owner's go: `aslms-api` (tagged for worker, worker2, scheduler, init, migrate, ai-writer and backup) and
`aslms-web` built from a clean worktree of `main`; `api worker worker2 scheduler web ai-writer` recreated with `--no-deps
--force-recreate` and the court-data switch on; no migration; portal down 14:09:28 to 14:09:48. Checks: every app
service on the new image, web `.next/BUILD_ID` `KSOfTZAcOtvQF-sgzHB7h` equal to the image's, `/` 307, `/login` 200, API
`/health` 200, `/assistant/precedent-notes` 401 (present), `NAPIX_ENABLED` true in api, worker and worker2,
`aslms-backup-1` up. `PRECEDENT_NOTES_ENABLED` stays false until the owner's live check (row 317); with it off the
Write a Precedent Note button is hidden and Data Collection shows the section as switched off. The earlier CI failure on
0ba76dc (`test_hostile_text_reads_quickly`, 1.6 s against its 1.0 s limit on a slow runner) passed on re-run.

## Owner browser checks of rows 284 and 285 (2026-12-18)

The owner confirmed on 18 Dec 2026 that two browser checks passed on the live stack, with AI summaries and precedent
notes still switched off (`SUMMARIES_ENABLED` and `PRECEDENT_NOTES_ENABLED` false):
- Row 285 `precedent-notes-portal`, Verification 4: no Write a Precedent Note button and no Precedent Notes card on
  All Court Orders; Find Cases Like This and the Search Filters work; Data Collection → Overview shows Precedent Notes
  as Off with zero counts.
- Row 284 `similar-and-summaries-portal`, Verification 4 (row 319, point 1, the owner's part): the AI Summary tab says
  in words that summaries are switched off; the Similar Cases tab with its passages and Court Record Only; Find Cases
  Like This with the chosen-cases chip; the AI Summaries section on Data Collection.

Still open: the integrator's case-vector check (row 319, point 1), switching summaries on (row 319, point 3), the
precedent notes live checks (row 317) and the browser check with notes on (row 321). The owner's remaining steps are
gathered in `docs/owner-checklist.md`.

## AI summaries no longer wait for the court work (owner, 2026-12-18)

The owner decided on 18 Dec 2026 that AI summaries, written by the local model and used by many officers, run in
parallel with the court work and never wait for it. This replaces their answer (a) to open question 1 of
`docs/design/similar-and-summaries.md` (decision 20), under which the `ai-writer` waited while any `request`-lane row or
any `daily`-lane row at priority 50 or ahead was running or due. The question arose the same day: after the court
gateway stopped answering from 12:51 to about 14:22 IST, the urgent queue stayed long and the first summaries after
`SUMMARIES_ENABLED` was switched on (14:23) waited for it. A person's Case Assistant question still comes first (the
writer yields), and a summary is still marked out of date and rewritten when its case changes. Built as row 326
`summaries-no-court-wait`, next after row 323.

## Home page and API reference follow-ups, row 323 (2026-12-18)

Rows 282 and 289 (advisories of rows 281 and 283) built as one small cycle on `feature/home-and-api-reference-followups`
(design `docs/design/home-and-api-reference-followups.md`, approved by the owner 18 Dec 2026). No migration, endpoint,
field, error code or behaviour change.

**Built.**
- Home page: the Assistant picture's label now says it cites "the court order or the case details it comes from, with
  the order's page" (`T.home.samples.assistantAria`). The picture holds a still copy (the finished conversation) and a
  live copy; CSS `prefers-reduced-motion` shows one and hides the other and the Pause button from the first paint, the
  emblem's pattern. Neither copy depends on the preference in script, so server and client renders agree and nothing
  changes at hydration; reduced motion only stops the timer. Tests: a hydration test with a MutationObserver, a CSS
  test, a label test, and uicheck states for `/login` server HTML under reduced motion and with motion on.
- API reference: `GET` and `PUT /me/notification-preferences` are documented with `before_gate=True` (their 403 gate
  rows go); a test compares every operation's `before_gate` with its route's sign-in dependency. The court-call test now
  rests on a static call-graph walk over the `aslms` package (`backend/tests/call_graph.py`: the sink is a `NapixClient`
  being made; edges through imports, aliases, `self` and callbacks; Celery tasks are a boundary) with a reviewed list
  of the 22 functions that reach a client (`KNOWN_CLIENT_REACHERS`) as the check on the walker's blind spots. It newly
  flags no route (the same seven). `docs/api/openapi.json`, the offline HTML, `frontend/openapi.json` and the Word copy
  were regenerated.

**Decisions and reasons.** A still copy plus a live copy chosen by CSS, rather than reading the preference in script,
because the server cannot know the preference and any script choice flashes at hydration. A static walk rather than
a source-text search, so a route reaching the court through a helper cannot lack `x-aslms-court-call`.

**Deviations (developer, in the design note).** The hydration state's watch starts once the parser has passed the
picture (an earlier observer counted the parser's own insertions; against `main` it fails with 6 changes, against the
branch it passes); `react-dom/server` resolves to the Node build under vitest; a class attribute that is not a method
resolves to nothing in the walker; two extra assertions (no Celery task among the reachers; a still copy that never
changes while the live copy plays); the layout-signature snapshot regenerated for four new rules; the screen check
run by the developer for `/login` states only (30 passed, 6 skipped by width, no findings), the full run is the
integrator's.

**Left for later.** The integrator's full uicheck run and the owner's browser check (design Verification 4 to 6).
Deploy is a rebuild of `api` and `web` from a clean worktree of `main` with the court-data switch on every `up`; check
`aslms-backup-1`. `schema.md`, `.env.example`, `docs/team/README.md`, Process Workflows, operations and the two Word
guides need no change (no table, variable, command, setting or behaviour); the API reference copies were regenerated
by the developer. No follow-up rows added.

## Row 323 deployed (2026-12-19)

Row 323 `home-and-api-reference-followups` (rows 282 and 289 folded in) deployed 19 Dec 2026 at 14:52 from `main` at 099ef9f, no migration: `aslms-api` and `aslms-web` built from a clean worktree of `main` and tagged for the other app services, then `api worker worker2 scheduler web ai-writer` recreated with `--no-deps --force-recreate --wait` and the court-data switch on (14:52:12 to 14:52:31). Checks: web build ID `YtgibLLgt9ISxa0oKO8GM` equal to the image's; `NAPIX_ENABLED` true in api, worker and worker2; `/` 307, `/login` 200, `/health` 200, `/me/notification-preferences` 401 without a session; `aslms-backup-1` up. The review's three advisories are row 328.

## Rows 326 and 327 designed and built as one cycle (owner, 2026-12-19)

All 8 AI summaries written after the owner switched them on (18 Dec 2026) were withheld by the sentence check: the model `qwen3.5:4b` writes sound text but drops the [Sn] source marks (row 327). The owner chose to have row 327 designed together with row 326 `summaries-no-court-wait`, as one cycle under the slug `summaries-no-court-wait`, starting next, before row 324. The check is not relaxed: an uncited sentence is still removed.

## Rows 326 and 327 built: summaries beside the court work, every sentence with its sources (2026-12-19)

Built on `feature/summaries-no-court-wait` from the approved design `docs/design/summaries-no-court-wait.md` (owner,
19 Dec 2026). No migration, table, column, enum, endpoint, error code, function or Compose change.

**Built.**
- Row 326: the court gate is gone (`COURT_BUSY_SQL`, `DAILY_PRIORITY_MAX` and `model_gate.court_idle` deleted).
  `ai_writer.pick` reads no court queue; `write_now` (`aslms summaries write`) no longer answers `court_busy`. The
  per-case wait for a case's own new orders stays for background writing only (`model_gate.case_waiting`, one shared
  per-order predicate `ORDER_WAITING_SQL`, counter `case_waiting` on the `ai_writer` `job_runs` row). A person's
  request and the CLI write at once; an order still being read is left out with the new reason `not_read_yet`
  ("Its text has not been read yet" in the portal). Precedent notes never had a court gate; source scans pin it.
- Row 327: each summary sentence is an object `{text, sources}` under a schema built per request
  (`case_schema(labels)` / `order_schema(labels)`, sources an enum of the labels given, one to four); `parse_parts`
  reads object items and `answer_checks.place_markers` places the `[Sn]` marks; non-label values are dropped and
  counted `labels_dropped`. Prompt version 2 (rule 1 names the "sources" list, the about part may cite S1).
  `SUMMARY_NUM_PREDICT` default 1,000. A withheld version under an older prompt version is out of date, so the 8
  withheld version 1 summaries are written again without a hand step. The sentence check is unchanged.

**Deviations** are listed in the design note (the self-contained per-order predicate, marks after a closing quote,
`parse_parts_counted`, the rewrite trigger by the queue's fingerprint, the API reference's state text regenerated).

**Left for later.** The owner's `.env` step (`SUMMARY_NUM_PREDICT=1000` if it says 700), the deploy (rebuild, recreate
the app services and `ai-writer` with the court-data switch), Verification 4 to 9 on the live stack, and the Word
guides (row 324).

## Rows 326 and 327 deployed (2026-12-19)

Rows 326 `summaries-no-court-wait` and 327 deployed 19 Dec 2026 at 22:07 from `main` at cdb99ef, no migration: `aslms-api` and `aslms-web` built from a clean worktree of `main`, `api worker worker2 scheduler web ai-writer` recreated with `--no-deps --force-recreate --wait` and the court-data switch on (22:07:05 to 22:07:24). Checks: web build ID `Z-mcrajsy_DwvLi7GhwlU` equal to the image's; `NAPIX_ENABLED` true in api, worker and worker2; `SUMMARIES_ENABLED` true in api and ai-writer; `summary_num_predict` 1000 (the default; `.env` does not set it); `/` 307, `/login` 200, `/health` 200; `aslms-backup-1` up. Within two minutes the writer rewrote the 8 withheld version-1 summaries at prompt version 2 with trigger `rewrite`: no sentence removed as `uncited`; 4 written (2 case, 2 order) and shown, 4 still withheld as `first_sentence` by the `name` check, where the model cites a source that does not hold a name it uses. That is added to row 329 as point (5), and row 329 is built next, before row 324 (owner, 19 Dec 2026).

## Row 329 built: the writer's queue past held cases, a lasting "not read yet", unreadable marks, the rewrite trigger, sources that hold the facts (2026-12-20)

Built on `feature/summaries-no-court-wait-followups` from the approved design
`docs/design/summaries-no-court-wait-followups.md` (owner, 20 Dec 2026, open question 1 answered (b)). No migration,
table, column, enum, endpoint, field, permission, error code, setting, job or Compose change.

**Built.**
- The per-case wait is applied in the queue's own SQL (`model_gate.case_held_sql`, steps 2 to 6, before `LIMIT`), so
  held cases after the nightly refresh no longer fill the writer's 20-subject window; `pick` makes no per-candidate
  query. `case_waiting` on the `ai_writer` `job_runs` row is now a gauge (`summary_queue.held_count`).
- A stored `not_read_yet` is answered `no_text` on read once the order is past `SUMMARY_WAIT_HOURS` with no reading;
  the stored version is never edited.
- The mark grammar moves to `answer_check_rules` (`MARKER_GROUP`, `MARKER_LIKE`); `place_markers` tidies an item's
  inline marks first (unreadable brackets removed and counted in `labels_dropped`) and counts an own mark only when it
  names one of the request's sources.
- `aslms summaries write` on unchanged sources is stored and audited with the trigger `rewrite`.
- For summaries only, a cited sentence whose own sources lack a quote, date, number, case number or name gets at most
  two added sources among those given that hold them (never an uncited sentence or an outcome word); stored as
  `added` on the item and counted `supplemented` and `sources_added`. Prompt version 3 asks for every source a fact
  comes from and names spelt as the source spells them.
- Owner's answer (b): for summaries only, the first sentence is removed like any other; "more than half" and "none
  cited" stay, and an order summary is withheld when no "What the Court Decided" sentence remains (`no_decision`).
  Case Assistant answers and precedent notes keep today's checks.

**Plan.** Nothing departs from the plan; summaries are still written only from court information.

**Deviations** are listed in the design note (rule numbering, the `no_decision` reason, the outcome-first reason, the
re-check of added sources, the `wait_hours` arguments, the failure step's guarded cast, two pure helpers, the test
fixtures).

**Left for later.** The deploy (a rebuild, then `api worker worker2 scheduler web ai-writer` recreated with the
court-data switch), Verification 3 to 7 on the live stack, and the Word guides (row 324).

## Row 329 deployed (2026-12-21)

Row 329 `summaries-no-court-wait-followups` deployed 21 Dec 2026 at 08:13 from `main` at 25176bd, no migration: `aslms-api` and `aslms-web` built from a clean worktree of `main`, `api worker worker2 scheduler web ai-writer` recreated with `--no-deps --force-recreate --wait` and the court-data switch on (08:13:04 to 08:13:23). Checks: web build ID `MNP75OvNt0ie8dAEB9MvG` equal to the image's; `NAPIX_ENABLED` true in api, worker and worker2; `SUMMARIES_ENABLED` true in api and ai-writer; `/` 307, `/login` 200, `/health` 200; `aslms-backup-1` up. Within a minute the writer rewrote the summaries withheld at prompt version 2 at version 3: two case summaries written (one with a source added by the server, one with its misspelt name sentence removed), the order summary that says "dismissed" with no source saying so withheld as `no_decision`, as the design expected. Six of the eight current summaries of the five claimed cases are shown. The eighth, a case with many orders, failed as `too_long`: the reply reached the `SUMMARY_NUM_PREDICT` cap of 1000 tokens (985) in the object format, so it stays withheld at version 2 until the cap is raised or the retry succeeds.

## Row 324 built: the guides brought up to date with 21 December 2026, rows 308 and 314 folded in (2026-12-21)

Row 324 `guides-catch-up-2` (design approved by the owner on 21 Dec 2026 with row 314 folded in; documents only, no code,
no migration, branch `feature/guides-catch-up-2`).

**Built.**
- `docs/ASLMS_Software_Documentation.docx` 1.17: AI summaries in service since 18 Dec 2026 (the AI Summary tab and the
  order summary block in 4.5; written beside the court work, a person's question and a precedent note first; each
  sentence with its own sources, added sources, the withheld rules and the summary's own first-sentence rule in 6.5),
  Similar Cases and Find Cases Like This (4.5, 4.11, 6.5), precedent notes built and deployed and switched off until
  the owner's check (4.11, new 6.5 "Precedent notes", 7.3, 9.7, 13.1, 13.2, Annexures A and D), Enter From a Sheet in
  service since 15 Dec 2026, the row 315 Insights behaviour, the AI Summaries and Precedent Notes sections of Data
  Collection and the thirteen service checks (4.14), the forum deactivation refusal (F.3), and Annexure E.14 to E.16:
  a case summary through the real checks of prompt version 3 from a scripted reply (one sentence removed for a date,
  one source added).
- `docs/ASLMS_Hosting_Guide.docx` 1.10: 6.10 rewritten (summaries on, `SUMMARY_NUM_PREDICT` 1000, switching on and
  off, prompt versions and withheld summaries), new 6.11 Precedent notes, 0048 in 8.8, the model writers' connection
  use in 9.4, 9.6, 9.9, the refused-sheet exit codes in 9.10, 10.2, 10.3, Annexures B and C.
- `docs/operations.md`: sections 1, 6, 18, 30, 31 and 32, the new section 34 (courts, forums and the District Court
  masters) and the go-live checklist (row 308). `docs/ASLMS_Process_Workflows.md`: 2.2, three new parts of 4.9, the
  Insights note, 4.11 and 5.
- Amendment lines in `docs/design/assistant-ollama.md` (similar-and-summaries and precedent-notes) and the two
  "built as 0044" markers in `docs/design/similar-and-summaries.md`.

**Connection budget (row 308 point 4): documented, check unchanged.** The `ai-writer` and the precedent runner give the
connection back before every model call (`services/summaries.py` `write`: read-only gather session, model call outside
any session, a short store session; `services/precedent_runner.py`: sessions only in `search`, `start_writing`,
`order_input`, `insert_entry`, `heartbeat` and `claim_next`, the connector's `write` outside them), so each holds at
most one server connection briefly, inside the reserve of 4: 17 of 20 at the busiest with the defaults. The preflight
formula is unchanged.

**Correction.** Every current document lists ten `RESEARCH_*` settings; the "nine" of the 23 Nov 2026 entry and of row
276 is wrong (history, not edited).

**Plan.** No new deviation from the plan; the guides record the two variations already approved (summaries and similar
cases, and precedent notes, written by the local model). The one departure from an approved note is Annexure E without
a Similar Cases list (design decision 6, owner 21 Dec 2026).

**Left for later.** Row 317 keeps the precedent notes' live checks, the worked precedent note in Annexure E and the
"switched on" wording once owner checklist B4 passes. The owner reads the sections named in the design note's
Verification 7.

## Precedent notes: model check and search check (row 317, owner checklist B2 and B3), 2026-12-21

**Model check (B2), passed.** One entry call on the masked fixture `tests/fixtures/orders/judgment_parts.txt` with the
issue "arrears of revised pay denied to State employees on the ground of financial burden": the structured format was
honoured (the reply parsed), `qwen3.5:4b`, 14.4 s of which 11.3 s loading and 2.7 s writing, 821 prompt tokens and 188
reply tokens. The checks wrote the entry: holding (2 sentences) and directions kept, reasoning withheld for its first
sentence, which cited a party name to a source that does not hold it (the same wrong-source pattern row 329 corrected
for summaries).

**Search check (B3), passed.** Five issues each returned 12 orders from 12 distinct cases in 4 to 10 s. Relevance by
key words in the order text: compassionate appointment all counted orders; contempt 10 of 12; recovery from salary 11
of 12; pension of provincialised teachers most; regularisation of contractual teachers weakest (2 of 12 mention
"contract"). Five orders could not be counted because their shared body is stored under another order.

**Owner decisions (21 Dec 2026).** Row 330 `summaries-long-cases` comes next after the guides and also gives precedent
notes the source corrections summaries got in row 329 (an added source of the same order that holds a quoted name,
date or number, badly written marks tidied, never for an uncited sentence, the check not relaxed). Precedent notes are
switched on (B4) after row 330 is deployed. Row 325 also gains a Data Collection tab "AI and Search" holding the
Research Index, AI Summaries and Precedent Notes sections, each compact (a status line, one row of figures, Show
Details, one line when switched off), side by side on wide screens (three columns, two on a tablet, stacked on a
phone), details in columns, the latest summaries and notes and the items that could not be written listed with their
reason, Research Index coverage, and uicheck at 375, 768, 1024 and 1280 px.

## Row 330 built: summaries of long cases and row 329's source corrections for precedent notes (2026-12-22)

Row 330 `summaries-long-cases` (design approved by the owner on 21 Dec 2026, with the history shortening; branch
`feature/summaries-long-cases`; no migration, no new setting, no endpoint, permission or error code).

**Built.**
- Prompt version 4 (`services/summaries.py`): the history keeps only the orders that decided something or directed
  someone to act, at most 6 (the schema's `history` `maxItems` 6 from 8); a listing or a hearing date is not a
  direction; at most 25 words a sentence in both prompts. Withheld versions under versions 1 to 3 are rewritten in the
  background for claimed cases (row 326, decision 12).
- The length counted after the checks (`services/cited_writing.py`): the raw-reply count and `TooLong` are gone; the
  kept words are counted (marks stripped) against 312 for a case and 187 for an order. A case summary still over leaves
  out history items by `fit_history` (procedural-only first, then interim-only or no court order, then the rest,
  oldest first; never the last history item, never About, Where It Stands or Directions); `checks.shortened` and
  `checks.words`. Still over: a withheld version `too_long`, counted `withheld`, never a `source_failures` row; the
  `too_long` failure family is retired from `ai_writer.family_of`. `SourceMeta.procedural` carries the reading's flag.
- `SummaryVersionOut.shortened` (additive, default 0) and the portal's note "ASLMS Left Out n Sentences on Earlier
  Orders" with the Orders tab link, before the removal block; uicheck state `summary-shortened`.
- `SUMMARY_NUM_PREDICT` default 1500 (config, `.env.example`, the two fallbacks, runbook section 33).
- Precedent notes: `check_field` tidies marks, then the sentence limit, `check_citations` and the checks with
  `supplement=K.SUPPLEMENT_MAX` (one constant `answer_check_rules.SUPPLEMENT_MAX = 2` shared with summaries); the
  holding's first-sentence rule kept; per-field `marks_removed`, `supplemented`, `sources_added`, `added`, summed on the
  version and on the `precedent_note.written` audit row. Precedent prompt version 2 (rule 6: every source a name, date
  or number comes from, one marker per source, never a range or a page; rule 8: names as the source spells them).

**Correction of the 21 Dec 2026 deploy entry (history not edited).** Case ASLMS/GHC/CASE/2026/017702's reply did not
reach the token cap: it stopped (`done_reason` `stop`) at 985 tokens under a limit of 1,500, with 13 sentences and 341
words, about 26 words a sentence. The `too_long` failure came from sentence length, not the cap.

**Plan.** No departure: summaries and precedent notes are still written by the local model from court information
only (deviations already recorded for rows 252 and 253), and the sentence checks are not relaxed. Developer choices
are under "Deviations" in `docs/design/summaries-long-cases.md`.

**Deploy.** A rebuild and recreate of `api worker worker2 scheduler web ai-writer` with the court-data switch carried;
no migration and no `.env` step (the owner's `.env` already says `SUMMARY_NUM_PREDICT=1500`). Verification 3 to 8 of the
design note are the integrator's and the owner's on the live stack; the Word guides go to the next guides row.

## Row 330 deployed (2026-12-23)

Row 330 `summaries-long-cases` deployed 23 Dec 2026 from `main` at 199911a (CI green). The images were built from a
clean worktree of `main`, then `api worker worker2 scheduler web ai-writer` were recreated with `--no-deps
--force-recreate` and the court-data switch on (12:17:27 to 12:17:45). No migration. Checks: the web build ID equals
the image's (`DIcibrolyU2IWzxONrB-c`), `NAPIX_ENABLED` is true in api, worker and worker2, and `SUMMARIES_ENABLED` is
true in api and ai-writer; `/` answered 307, `/login` 200, API health 200, and `aslms-backup-1` is up. `aslms summaries
rewrite --all --yes` queued the 8 current summaries for prompt version 4. The results are in the next entry.

**Row 330 live results (23 Dec 2026).** All 8 current summaries were written at prompt version 4: 5 case summaries
(113 to 200 words) and 3 order summaries (40 to 77 words). None was withheld and none was shortened (`shortened` 0
everywhere). The long case ASLMS/GHC/CASE/2026/017702 now has its case summary: 200 words, 12 of 12 sentences kept,
1 supplemented. Its open `too_long` failure row was resolved by the store. The background rewrite wrote 6 of the 8
within two minutes. It did not take the other 2: 017702 was still inside the retry wait of its old failure, and
022205 was held for unread new orders (`case_waiting`). Both were written at once with `aslms summaries write
--case`. The model still gives some history sentences to listings ("listed the matter on ..."), although prompt
version 4 asks for decisions and directions only. Every summary stays inside its limit, so no change is needed now.
Next: owner checklist B4 (switching precedent notes on).

## System Health in page tabs, the District Court console and Data Collection "AI and Search" (2026-12-23)

Row 325 `system-health-tabs` (branch `feature/system-health-tabs`, in review). Design: `docs/design/system-health-tabs.md`
(approved by the owner 23 Dec 2026). No migration, no table, column, setting or job; `schema.md` is unchanged.

**What was built.**
- **System Health in five page tabs** with addresses: Overview `/system/overview`, High Court APIs
  `/system/high-court`, District Court APIs `/system/district-court`, ASLMS Services `/system/services` and Court Calls
  `/system/calls` (shown only with a health-reader function). `/system` and the old anchors (`#court`, `#services`,
  `#calls`, `?api=...`) redirect on the client through `OLD_SYSTEM_REDIRECTS`. Each tab carries a red or amber mark from
  the statuses the server gives (kit `TabItem.mark`, a dot plus hidden text); Overview has the headline ring, five
  figures (High Court and District Court calls left separately) and a "What Needs Attention" line per tab.
- **The District Court APIs as their own tab:** the allowance card and 11 cards (`dc_state` to `dc_filing_number`) in
  three groups, one catalogue for both families (`ApiEntry.court`, `DC_CATALOGUE`, `ALL_BY_KEY`), counted in the overall
  line capped at `warn` (`dc_working`, `dc_total`).
- **The District Court request console with Send** (owner's change of 23 Dec 2026, no longer a follow-up row): the same
  modal and routes as the High Court's, inputs from the eCourts specification v1.3, defaults only from held data,
  one live call per click spending the District Court window, refused 429 `napix_budget` below `NAPIX_DC_SEARCH_FLOOR`,
  audited as `napix.api_tested` with the new `family` key. Each family's held data stays its own: the High Court checks
  and choosers no longer read District Court codes, cases or uploaded orders (decision 14f).
- **ASLMS Services in four inner tabs** (`service_checks.GROUPS`: Portal and Database, Background Work, Documents and
  Backups, AI Services) with the kit's new `PanelTabs`, compact check cards, `group` on each check and `groups` on the
  answer; opens on the first marked group.
- **Data Collection "AI and Search" tab** (`/data/ai-search`) with the three sections as compact cards side by side and
  four read-only lists: `GET /admin/data-health/ai/summaries`, `/summary-failures`, `/precedent-versions` and
  `/research-unindexed`, new `services/ai_activity.py`. Cases are listed only when the caller may see them; the precedent
  list shows each version's own record only, never the issue, officer or cases (owner, 23 Dec). Old `#research-index`,
  `#ai-summaries`, `#precedent-notes` anchors redirect.
- `docs/api/openapi.json`, the HTML and the Word reference regenerated; runbook line in `docs/operations.md`.

**Owner decisions (23 Dec 2026).** The 17 High Court cards stay all visible with no inner tabs; the Connection Check card
stays on the High Court tab with a line that its calls count against the District Court allowance; precedent list
record only; the District Court console with Send in this row.

**Deviations from the design (design note "Deviations", developer choices).** The 625 `INVALID_DIST_CODE` name is held
in the reference table only, not in `NAPIX_STATUS`, until row 332; `napix_api_check.run` keeps its `hc` parameter; Check
Again is the button name on every tab; the layout signature also changed for the new class names; the three Data
Collection `*Section` wrappers are removed; two uicheck states (an invalid typed console value, a response after a
scripted Send) are covered by vitest because the screen check never types or sends.

**Left for later.** Row 332 `dc-status-codes` (read statuses 624 and 625 as input errors); row 333 `guides-catch-up-3`
(the two Word guides and the Process Workflows document were not changed in this cycle, by design decision 37: they go
to that row). The integrator's live check of at most 4 District Court Sends, the uicheck run and the owner's browser
check are the design's Verification 3 to 6.

**Documents read outside the team.** `docs/operations.md` changed (the System Health line). The two Word guides and
`docs/ASLMS_Process_Workflows.md` were not changed: their update is row 333.

## Row 325 deployed, and the live District Court Sends (2026-12-24)

Row 325 `system-health-tabs` deployed 24 Dec 2026 from `main` at 047467c (on the owner's go). The images were built
from a clean worktree of `main`, then `api worker worker2 scheduler web ai-writer` were recreated with `--no-deps
--force-recreate` and the court-data switch on (15:50:17 to 15:50:36). No migration. Checks: the web build ID equals the
image's (`wYYWUVlKWwXjccEYTbm34`), `NAPIX_ENABLED` is true in api, worker and worker2, `SUMMARIES_ENABLED` and
`PRECEDENT_NOTES_ENABLED` are true in api; `/` answered 307, `/login` 200, API health 200, 18 containers up and
`aslms-backup-1` up.

**Verification 4, the live District Court Sends (15:52, IST).** Sent with the super administrator's account through
the real `POST /admin/system-health/napix/{api}/test` route, in a one-off client inside the api container (no sign-in
session was opened). Three District Court calls, one at a time:
1. `dc_state`, no input: `ok`, 36 rows, "ASLMS holds" 1, 611 ms, District Court allowance 999 of 1,000 left.
2. `dc_case_type` with the held establishment AS0106 (Chief Judicial Magistrate): `ok`, 42 rows, "ASLMS holds" 42,
   374 ms, 998 left.
3. `dc_case_number` with ASKM01, type 44, 49 of 2023 typed in: `ok`, 1 row, `edited` true, 689 ms, 997 left. The stored
   answer (`napix_responses`, the same payload as the 6 Dec sample, `last_seen_at` moved) holds CNR `ASKM010024792023`;
   "Of them held by ASLMS" 0. As designed, the screen's input block leaves out the typed registration number (a case
   number is shown only for a case the sender may see); the audit row's `params` keep it.
4. The same Send again 10 s later: 429 `test_too_soon` ("the next test is possible in 52 s"); no call row written.

Before and after: `napix_call_log` rows on `dc-%` paths 755 → 758, each with the sender's user id; `napix.api_tested`
audit rows 6 → 9, the three new ones with `family` `dc`; the High Court window's remaining 99 before and after (no
High Court call was spent). Every District Court answer logged the known `response_token` mismatch
(`token_verified` false, notes §10), as expected. The District Court window still reads `unknown` (no reset seen yet);
it is learnt from later calls. Still to come: the owner's browser check (design Verification 5 and 6).

## Update From the Court and Fetch Order on the case (2026-12-24)

Row 177 `case-update-from-court` (round 4 of 4 of the Data Collection redesign, design `docs/design/data-collection-redesign.md`
section H, decisions 50 to 56; pointer note `docs/design/case-update-from-court.md`), branch
`feature/case-update-from-court`, in review. No migration.

**Built.**
- **Function `cases.update_from_court`** ("Update Case From the Court", Case Work group): held by default only by the
  Super Administrator, not granted to any other user type in the seed, grantable through the type matrix and per-user
  overrides under the delegation rule. Separate from `admin.napix_refetch` (Data Collection's Fetch Again).
- **Three endpoints** in `routers/cases.py`: `POST /cases/{ref}/update-from-court` (queues the case's dossier, then
  every order PDF the case lacks, at the top priority `NOW_ONE` in the request lane with the person in `requested_by`),
  `POST /cases/{ref}/orders/{order_id}/fetch` (one `order_pdf` row; a `not_available` order is first set back to
  `pending`) and `GET /cases/{ref}/court-update` (the latest request of the last hour with its live progress). Both
  POSTs answer 202, or 200 with `already_running: true` when the same request is already waiting or running, with no
  second audit row. Errors: 403 `forbidden`, 404 for a case the caller cannot see, 409 `merged`, `no_reference`,
  `already_stored` and `manual_entry`. Service code in `services/collect.py` (`update_case`, `fetch_order`,
  `court_data`, `case_update_state`).
- **Read-only addition:** the case summary carries `court_data` (orders total, missing, not available, running update),
  counted from rows already held; visible to every reader of the case, the buttons only to holders.
- **Audit:** `case.update_from_court_requested` and `case.order_fetch_requested`; each call logs the person's user id,
  so Calls by Person shows who spent the allowance.
- **Portal:** Update From the Court in a "Court Record" rail card and, with the incomplete-details notice, in the claim
  modal and the inbox side panel; Fetch Order beside each order without a stored PDF (Try Again for one the court
  marked not available); the progress panel in place; the toast "Case updated from the court."; four uicheck states.
  API reference regenerated.

**Decisions kept from the design.** A stored PDF is never fetched again; no per-person count (the grant is the
control); the worker makes the calls, so the six request slots and `napix_busy` are not involved; when the hourly
limit is used up the work is still queued and the panel says when it will run.

**Deviations (the full list of eleven is in the design note).** Manual entries with no CNR answer 409 `manual_entry`
and get no button; failed order PDFs are asked again by Update but court-marked "not available" ones only through
their own Try Again; a second Fetch Order of a waiting order answers 200 `already_running`; the answers and progress
read carry the court family's window (`hc` or `dc`) and `limit_used_up`, plus `kind`, `asked_at`,
`details_fetched_at` and an optional `request_id`, all additive; the function's description is shortened to the
120-character rule; the layout signature was regenerated.

**Tests.** `backend/tests/db/test_case_update_from_court.py` (18 tests: seeding and grant, 403, 404, 409 cases,
priority before daily and bulk loads, audit, double click, Fetch Order, summary counts, progress states, limit used
up, calls logged with the person) and `frontend/src/components/case/courtUpdate.test.tsx`; the function-count tests
in the access suites were updated for the new function.

**Left for later.** The owner's browser check and live use on one case after deploy (deploy needs `init` for the seed,
then a rebuild and recreate of `api` and `web`, no migration); the guides (Annexure B function list) are carried by
row 333 and the new row below.


## Row 177 deployed (2026-12-25)

Row 177 `case-update-from-court` deployed 25 Dec 2026 from `main` at 4015640 (on the owner's go). The images were built
from a clean worktree of `main`; `init` ran first (exit 0: the database at head 0048, role passwords set, seed
`ref_permission` +1 and `role_permissions` +9, the nine user types' rows for `cases.update_from_court` all switched off,
so only the Super Administrator holds it until it is granted). Then `api worker worker2 scheduler web` were recreated with
`--no-deps --force-recreate` and the court-data switch on (14:28:32 to 14:28:49). No migration. Checks: the web build ID
equals the image's (`30KYHNq9MMmX6_IpQlqCH`), `NAPIX_ENABLED` is true in api, worker and worker2; `/` answered 307,
`/login` 200, API health 200, 18 containers up and `aslms-backup-1` up. The tag `feature/case-update-from-court-done`,
which the integrator could not push (network error), was pushed on 25 Dec. Still to come: the owner's live check of
Update From the Court and Fetch Order in the browser (design Verification), and the advisories of row 335.


## Search and Sort, round 2: sorting on the case lists (2026-12-25)

Row 179 `list-search-case-lists`, round 2 of 4 of the Search and Sort design (`docs/design/list-search.md`, section H),
branch `feature/list-search-case-lists`, in review. No migration, no table or column change (`schema.md` unchanged).

**What was built.** Server-side sorting on the case lists through an allow-listed `sort` and `dir` with a stable id
tie-breaker (400 `bad_sort` for any other key, and for `dir` with no `sort`), in `services/inbox.py`, `my_cases.py`,
`custody.py`, `case_search.py`, `alerts.py`, `next_dates.py`, `documents.py` and the routers (`workflow.py` among them);
the API reference (`docs/api/openapi.json`, the HTML and Word copies) and `frontend/openapi.json` were regenerated.
Portal: sortable `DataTable` headers on Department, My Cases, With Me, Sent by Me, Recommended, Unclaimed Pool,
Transfers, Next Dates to Enter, Search and Inside Documents; Sort By on Search and Alerts at every width; an order line
per list (`components/filters/ListOrder.tsx`); the sort kept in the address (`useUrlSort` in `lib/useListState.ts`);
`sort.label` on the kit's `ColumnSort`.

**Decisions and reasons** (the ten deviations are in the design note, "Deviations, round 2").
- The lists follow today's portal, not the 26 Oct note: the four-tab Case Inbox (row 206) replaced Working On and
  Pending Action, so With Me sorts on `GET /custody/held`, which also offers `next_hearing`.
- A sort is offered in the portal only on a column the list shows (decision 36); keys such as `claimed`, `disposed`,
  `since` and `sent` exist in the API but have no portal control.
- Next Dates to Enter keeps its answer-deadline default; keys are `act_by`, `order_date`, `case_no`.
- Search shows Sort By at every width because its next hearing and year sit inside the case cell.
- Review fix: `GET /cases/search` lists cases the caller cannot open, so ordering by raw `next_hearing_on` would have
  told a department's hidden date to within a day. It orders by the date each row shows
  (`case_search.shown_next_hearing`); lists holding only openable cases are unchanged.

**Tests.** `backend/tests/db/test_case_list_sort.py` (pages of 2 for every endpoint, key and direction with scope
unchanged; case number, date and score orders; `bad_sort` 400; relevance only with words; sign-in required; the hidden
case ordered by the date it shows) and portal tests in the claim, inbox, files, alerts, next dates and search suites;
uicheck states added to `frontend/e2e/uicheck.spec.ts`.

**Left for later.** Rounds 3 (Administration and other pages, row 180) and 4 (case page tabs, row 181). Guides: row 336.

## Order PDFs waiting behind the case refreshes; the machine stays on overnight (owner, 2026-12-25)

From 22 Dec no order PDF was fetched (409,062 stored; 5,406 waiting on 25 Dec). The dev machine had been shut down each
night, so it ran only about 11:00 to 17:00. The 22:00 IST nightly refresh queued 5,000 to 8,000 case refreshes a day
(`dossier`, priorities 57 to 59) that then ran in the daytime and took every court call of the hourly allowance ahead
of the order PDFs (priorities 60 and 80), because the queue takes work strictly by priority. Options put to the owner:
(a) leave the machine on overnight, as the nightly refresh assumes; (b) lower `ROLLING_REFRESH_DAILY_MAX`; (c) a backlog
row giving order PDFs a fixed share of each hour's calls. **The owner chose (a) on 25 Dec 2026: the machine stays on
overnight.** By 20:00 IST on 25 Dec the case refreshes waiting were down from about 6,000 to 21, so the order PDFs come
next. If PDFs still do not move once the refreshes are cleared, (c) is raised again.

## Row 179 deployed (2026-12-25)

Row 179 `list-search-case-lists` deployed 25 Dec 2026 from `main` at dc75eb9 (row 179 merged as 2ded411, CI green; on
the owner's go). The images were built from a clean worktree of `main`, then `api worker worker2 scheduler web
ai-writer` were recreated with `--no-deps --force-recreate` and the court-data switch on (21:00:00 to 21:00:19). No
migration, no seed change. Checks: the web build ID equals the image's (`wrJ_4xpcv5OT1b7mXLqON`), `NAPIX_ENABLED` is true
in api, worker and worker2, `SUMMARIES_ENABLED` and `PRECEDENT_NOTES_ENABLED` true in api; `/` answered 307, `/login`
200, API health 200, 18 containers up and `aslms-backup-1` up. Order PDFs moving again once the case refreshes cleared:
409,901 stored at 21:00 (839 more than the 409,062 held since 22 Dec), 4,567 waiting, 879 Show Order calls in the last
30 minutes. Still to come: the owner's check of the sortable headers on the case lists (design Verification 4) and the
advisories of row 337.

## Search and Sort, round 3: Administration and the other pages (2026-12-25)

Row 180 `list-search-admin`, round 3 of 4 of the Search and Sort design (`docs/design/list-search.md`, section H),
branch `feature/list-search-admin`, in review. No migration, no table or column change (`schema.md` unchanged).

**What was built.** Server-side `q` (400 `bad_q`, with `total_all` the count without it) and allow-listed `sort` and
`dir` (400 `bad_sort`) on the Users list (`email`, `name`, `last_login`; default e-mail A to Z), admin Tickets
(`opened`, `department`, `kind`), Conversations (`last_message`, `started`, `title`), the Data Collection queue (`priority`,
`created`, `attempts`, `not_before`), a request's items (`ref`, `state`, `attempts`; `items_total` added beside `total`),
Possible Duplicates and the Audit Log and Court Calls log (`dir`, with the direction written into the cursor), in the
services (`tickets`, `assistant`, `audit_search`, `collect`, `data_health`, `data_load`) and the routers. Portal: a kit
`BrowserTable` for the tables searched in the browser (Designations, the tracking summaries, By Department), the
`useKeyedOffset` hook, `ListSearch` gaining `title`, `NoMatches` a `clearLabel`, and search and sort on Administration,
the Audit Log, Offices tree, Department Hearings, Search the Court, Reports, View Cause List, Failed Fetches and the Court
Calls log.

**Decisions and reasons** (the fourteen deviations are in the design note, "Deviations, round 3").
- The Data Collection lists named in the 26 Oct note have moved (rows 173 and 174): Failed Fetches offers the one sort
  that fits its columns, Tries; Duplicates and Court Calls are on Problems and Fixes and System Health.
- The Users list gained a Last Signed In column so each sort sits on a shown column (decision 36 of the note).
- Cursors carry the direction (`dir|time|id`); a cursor of the other direction is 400 `bad_cursor`, an old two-part cursor
  reads as newest first.
- A search or sort only narrows or orders what the person may already see; none widens visibility.
- The Court Calls service filter offers the High Court services only; the District Court services are not in it yet.
- The layout signature was regenerated once for one added rule.

**Tests.** `backend/tests/db/test_list_search_admin.py` (pages, every key and direction, `bad_q`, `bad_sort`, the old and a
garbled audit cursor, the ticket `total_all`), two existing data-load and head-change tests adjusted, and portal tests in
`listSearchAdmin.test.tsx` and the audit, reports, data, causelist, assistant suites; four new uicheck states.

**Left for later.** Round 4, the case page tabs (row 181). The run of the four new uicheck states (row 339). Guides: row 338.
`docs/ASLMS_Process_Workflows.md` 4.3 was updated; the Software Documentation and Hosting Guide were not changed.

## Search and Sort, round 4: the case page tabs (2026-12-26)

Row 181 `list-search-case-page`, round 4 of 4 of the Search and Sort design (`docs/design/list-search.md`, section H),
branch `feature/list-search-case-page`, in review. No migration, no table or column change (`schema.md` unchanged).

**What was built.** Server-side `q` (400 `bad_q`, with `total_all` the count without it) and allow-listed `sort` and
`dir` (400 `bad_sort`) on the case page's tabs: Hearings, Listings, Orders, Documents, Notes, the remarks panel and
Movement (custody legs), and `q` on the Timeline, in `case_detail`, `documents`, `notes` and `custody`, with
`list_sort.direction` as the one helper for direction-only tabs; the routers, API docs, `docs/api/openapi.json` and the
HTML and Word API references were regenerated. Portal: a kit `TabSearch` on every tab, Show Former, Hide Corrected Notes
and Show Archived moved onto the toolbar line, one search and order for the three document groups, Search Inside These
Orders (links to the text search for one case) and the text search's one-case mode with Search All Documents.

**Decisions and reasons** (the eleven deviations are in the design note, "Deviations, round 4").
- Search and order apply after the visibility rule; a case the caller cannot open answers the same 404 with any `q`.
- Orders' Order Number sorts as a number where all digits, then as text; an upload's order sorts last.
- Movement keeps Newest First as its default (decision 35: each list keeps its current order), against the note's table.
- Search Inside These Orders links to `/search?tab=text&case=<ref>&group=court_record` and shows only with `documents.view`.
- Timeline has no order (decision 30).

**Tests.** `backend/tests/db/test_case_tab_q.py` (every tab's keys and directions, `bad_q`, `bad_sort`, `total_all`,
visibility), a unit test adjusted, and `frontend/src/components/case/caseTabSearch.test.tsx`; three new uicheck states on
the `case-tab-search` fixture.

**Left for later.** The uicheck run of the three states (the integrator's, runbook section 16); the owner's browser check
(design Verification); follow-ups row 341. This closes the four rounds of row 175. Process Workflows 4.3 updated; the
Software Documentation and Hosting Guide were not changed (no new command, setting or deploy step).


## Rows 180 and 181 deployed (2026-12-26)

Rows 180 `list-search-admin` and 181 `list-search-case-page` deployed together 26 Dec 2026 from `main` at 5bed7b2 (on
the owner's go; CI green on af84d35, row 180's merge; row 181's run was in progress and GitHub then became unreachable
from this machine). The images were built from a clean worktree of `main`, then `api worker worker2 scheduler web
ai-writer` were recreated with `--no-deps --force-recreate` and the court-data switch on (08:32:31 to 08:32:57). No
migration, no seed change. Checks: the web build ID equals the image's (`OwuuZSYoTEyP-yHY20WbE`), `NAPIX_ENABLED` is
true in api, worker and worker2, `SUMMARIES_ENABLED` and `PRECEDENT_NOTES_ENABLED` true in api; `/` answered 307,
`/login` 200, API health 200, 18 containers up and `aslms-backup-1` up. With the machine on overnight (owner, 25 Dec) the
court queue was empty at 08:33: no case refresh and no order PDF waiting, 414,443 orders with their PDF. The tags
`feature/list-search-admin-done` and `feature/list-search-case-page-done` wait to be pushed while GitHub is unreachable
(the row 181 report's Push section predates the successful push of `main`). Still to come: the owner's browser check of
the search boxes and sort headers (rows 340 and 341) and the advisories of row 342.

### Insights side-menu icon deployed (2026-12-26)
The owner noticed that Insights under Oversight had no icon. It was the only side-menu entry missing from `NAV_ICONS`
(`frontend/src/components/shell/icons.tsx`) since row 259. Fixed in 6cd4d54: an `InsightsIcon` (a pie chart, set apart
from the Reports bars) and a test, `icons.test.tsx`, that fails when any `NAV` entry has no icon. Full portal suite 3,606
passed, tsc and eslint clean. On the owner's go, deployed at 10:44:59 to 10:45:06 from `main` at 6cd4d54: `web` rebuilt
and recreated alone with `--no-deps --force-recreate` and the court-data switch on (true in api, worker and worker2),
build ID HeYa9vlaZHWkfqyUYJ7O3 equal to the image's, the icon path present in the served bundle, `/` 307, `/login` 200,
API health 200, `aslms-backup-1` up. Frontend only, no migration, no API change.

## Storage tidy-up: one verbatim copy per NAPIX answer (2026-12-26)

**Built (row 156, design `storage-tidy-up`, branch `feature/storage-tidy-up`; migrations 0049 and 0050).**
- `napix_responses` is the only verbatim home of every JSON answer. The trigger `napix_responses_frozen` makes a stored
  answer unchangeable (only `last_seen_at` moves); it is never purged.
- `case_snapshots` gains `response_id` and `payload_key` and `payload` becomes nullable (kept only when no stored answer
  holds the block); two CHECKs; the block is rebuilt exactly and snapshots heal themselves on a later fetch.
- `cases.raw` and `orders.raw` are no longer written. `aslms ops storage-tidy` (report, then `--apply`; batched, rows
  locked by the worker skipped, `--step`, `--batch`, `--max-seconds`, exit 3 when work is left) points snapshots at their
  answers and empties a `cases.raw` or `orders.raw` value only when its content is found inside a stored answer of the
  case; anything unverifiable is kept. One `job_runs` row (`storage-tidy`) and one audit row `system.storage_tidied`.
- Order events (`order_found`, `order_stored`) are written only for a person's request or an order dated within
  `ALERT_EVENT_MAX_AGE_DAYS` of today, so no `new_order` alert is lost; existing events are never deleted.
- New cause-list entries keep a slim `raw`; `ix_case_snapshots_case_id` and `ix_case_parties_name_normalised` dropped.
- Runbook section 35; District Court and manual case entry fetches (rows 293 to 298) are covered the same way.

**Decisions and reasons.** One home in `napix_responses`, not `case_snapshots` as the coverage addendum's letter said:
the recorder already stores every API there, the System health inspector reads it, and one Current Status answer covers
up to 300 cases. The addendum and DB_STANDARD section 10 were amended through the design (flagged conflict with the
plan's addendum, resolved by the approved note). The data step is a command, not part of the migration, so the migration
is short and the long work runs beside the worker. Order events follow the alert rule's date test and the request lane,
not the backlog's "load lane" wording, because in dev every order-PDF queue row sits in the `daily` lane. Owner's answer
(25 Oct 2026): no compression change at all (no lz4, no toast target).

**Deviations from the design** (design note, Deviations 1 to 13). Migration numbers are 0049 and 0050, not 0028: 0049
created the two CHECKs with doubled names and, as an edited migration is refused, 0050 renames them. `snapshot_ref` takes
the caller's session. The apply touches `updated_at` of the rows it empties, so the next Insights refresh and research
index read those cases once (content unchanged). `storage-tidy` joined the scheduler's job-repair set. A new audit label
changed `enumCodes.json` and `messages.ts` by one line each. Migration 0049 took about 2 minutes on a scratch copy (the
CHECKs read every snapshot under the `migrate` lock).

**Measured on a scratch copy of the dev data (26 Dec 2026).** Report 162 s; `--apply` 247 s, 806,650 rows changed, none
kept, 0 snapshots without a reachable answer, 1,000 of 1,000 random snapshots rebuilt to their hash; `VACUUM (FULL,
ANALYZE)` 12 s: `case_snapshots` 517 to 110 MB, `cases` 354 to 177 MB, `orders` 273 to 165 MB; downgrade restores every
value in 53 s.

**Left for later.** The deploy (migrate step, the report and `--apply`, the optional `VACUUM FULL` in a short stop) and
the guides catch-up are row 343. The `fetch_queue` done rows were reviewed and not purged in this item (decision 12).
Process Workflows, Software Documentation and Hosting Guide were not changed: no screen, setting or user-visible rule
changed; the runbook (`docs/operations.md`) carries the new command. `docs/schema/schema.md` already holds the as-built
note for migrations 0049 and 0050.

### Row 156 deployed (2026-12-26)
On the owner's go, with the owner present, row 156 `storage-tidy-up` was deployed from `main` at 16cc8ab. Images built
from a clean worktree; the app services and PgBouncer stopped at 15:17:17; the `migrate` step passed its code check
(migrations up to 0050), wrote and listed the backup `20261226-1517-pre-migrate`, applied 0049 and 0050 (seed nothing to
insert, audit row `system.migrated`) and ended at 15:57:12, the backup taking most of the 40 minutes. With only
PgBouncer up and the portal still down: the report counted 134,347 dossier and 199,662 status snapshot payloads, 88,125
`cases.raw` and 414,516 `orders.raw` all matchable, none kept; `aslms ops storage-tidy --apply` changed 334,009
snapshots, 88,125 cases and 414,516 orders, kept 0, in 262 s (exit 0); the report run again showed every count 0 and
334,009 snapshots pointing to their answer, so no row was skipped by a worker lock (advisory 2 of row 344 did not
arise). `VACUUM (FULL, ANALYZE) case_snapshots, cases, orders` run as `-U aslms` (the runbook's `$POSTGRES_USER` is
advisory 3 of row 344) took 12 s: `case_snapshots` 581.0 to 109.8 MB, `cases` 639.9 to 178.8 MB, `orders` 320.5 to
165.2 MB, about 1,088 MB returned; `napix_responses` 603.4 MB untouched. At 16:03:31 `api worker worker2 scheduler web
ai-writer` were recreated with `--no-deps --force-recreate` and the court-data switch on (true in api, worker and
worker2; `SUMMARIES_ENABLED`, `PRECEDENT_NOTES_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api), web build ID
XjiaLMFQoT68UhnXcurdR equal to the image's, `/` 307, `/login` 200, API health 200, 18 containers, `aslms-backup-1` up.
Portal down 15:17 to 16:03. The court queue was empty at the restart, so the first fetches written the new way
(snapshots naming their answer, no `cases.raw`) come with the evening jobs; Verification 4 is checked then.

## Row 221 show-business-new-hearings: design approved (2026-12-26)
The owner approved `docs/design/show-business-new-hearings.md` as written and kept decision 4: the District Court
cases already held are included, asked through the District Court client on the District Court allowance. What
happened at each new hearing (from the court's own record, never the cause list alone) is asked from Show Business on
IST days 1, 3, 7 and 14 after the hearing by the 21:30 IST `hearing-business` job (cap `HEARING_BUSINESS_DAILY_MAX`,
default 3,000), kept in `hearing_business_checks` (migration 0051), shown in the Hearings tab's Business column, as the
timeline event `hearing_business_recorded` and to the Case Assistant; no backfill, off until `HEARING_BUSINESS_FROM` is
set at deploy.

## Row 221 show-business-new-hearings: built (2026-12-26)
Branch `feature/show-business-new-hearings`, in review. Design: `docs/design/show-business-new-hearings.md` (approved
26 Dec 2026, with decision 4: the District Court cases already held are included, on the District Court allowance).

**What was built**
- Migration 0051: table `hearing_business_checks` (one row per case and hearing date: `found_by`, `state` waiting /
  given / not_given, `asks`, `next_ask_on`, `last_answer`, `response_id` to the stored verbatim answer), `fetch_kind`
  value `show_business` and event type `hearing_business_recorded`. As-built lines are in `docs/schema/schema.md`.
- `services/hearing_business.py`: the 21:30 IST `hearing-business` job registers new hearings (the daily status check
  moving `last_hearing_date`, or a full record bringing a hearing date not yet held; never the cause list alone) and
  queues due asks, capped by `HEARING_BUSINESS_DAILY_MAX` (default 3,000); the queue handler records each answer
  through `apply_show_business`. Asks on IST days 1, 3, 7 and 14; an empty answer after the last ask ends as
  `not_given` ("Not Recorded by the Court"); text held means never asked again. No backfill of older hearings.
  Off until `HEARING_BUSINESS_FROM` is set at deploy.
- `aslms daily-cycle hearing-business` (with `--dry-run`), `job_runs.job` `hearing-business`, queue priority 52 in
  the daily lane (after urgent re-fetches, before routine refresh and order PDFs).
- Portal and readers: the Hearings tab's Business column (court text, or "Not Recorded by the Court Yet" with the next
  ask date), the timeline event (no alert), the Hearing Business counts on Automatic Collection, the Case Assistant
  and meaning search. Two read-only fields on the hearings list; no new endpoint or screen. API reference regenerated.

**Decisions and deviations from the design** (the developer's list is in the design note's Deviations, 1 to 11)
- District Court asks wait on the District Court window like that family's dossier and order rows (`DC_ROW_SQL`).
- A hearing's business text counts as held only when a `dossier` or `show_business` row holds it; an officer's
  `manual` text neither stops an ask nor is read as the court's record. Review fix: the research sheet and Case
  Details read business text from court rows only, so a hand-entered case later linked to its CNR does not carry the
  officer's text into search, Similar Cases or Case Details.
- Placeholder answers (empty, `0`, `-`, `null`, `none`, `na`, `n/a`) read as absent.

**Left for later**
- The deploy: apply 0051 with the `migrate` step, set `HEARING_BUSINESS_FROM` to the deploy date, rebuild and recreate
  the app services with the court-data switch on; check the first 21:30 run (calls, `asks_per_check`, cap reached).
- The manual row's short-order line ("Pending", "Disposed: ...") is still read by the research sheet as before; left
  for the reviewer's decision.
- The guides carry this in the next catch-up round.

## Row 218 next-date-direct-followups-2: design approved (2026-12-27)
The owner approved `docs/design/next-date-direct-followups-2.md` as written, with the three decisions flagged beyond
the owner's option A of 3 Nov 2026: decision 1 leaves cases entered by hand out of the refusal (their newer entered date
already takes effect); decision 3 lets a standing correction be reported and corrected again, or withdrawn so entering
is allowed again (and reopens a closed manual row of the same order and date, fixing the latent unique-key 500);
decision 6 copies the officer's reason into the `next_hearing_changed` event payload (audit rows keep only the hash).
Enter, Confirm and Reject answer 409 `correction_stands` while a correction stands; every change of a case's next
hearing date writes `next_hearing_changed` with old and new date, source, person, office and reason; no backfill;
migration 0052 (reference data, one `ref_event_type` row).

### Row 221 deployed (2026-12-27)
On the owner's go, with the owner present, row 221 `show-business-new-hearings` was deployed from `main` at 8556d14,
which carries the owner-approved fix of 0051 before it was applied: `hearing_business_recorded` at sort order 490, the
seed's value (row 345 point 1, closed by 707b1f3; row 221's tests and migration test 30 passed). Images built from a
clean worktree; the app services and PgBouncer stopped at 07:08:26; the `migrate` step passed its code check
(migrations up to 0051), wrote and listed the backup `20261227-0708-pre-migrate`, applied 0051 (seed nothing to
insert, audit row `system.migrated`) and ended at 07:51:07. At 07:51:42 `api worker worker2 scheduler web ai-writer`
were recreated with `--no-deps --force-recreate` and the court-data switch on (true in api, worker and worker2;
`SUMMARIES_ENABLED`, `PRECEDENT_NOTES_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api), web build ID
GytwEVPVPWChhlWSKpLPl equal to the image's, `/` 307, `/login` 200, API health 200, 18 containers, `aslms-backup-1` up.
Portal down 07:08 to 07:51. The owner set `HEARING_BUSINESS_FROM=2026-12-27` in `.env` before the recreate; it reads
2026-12-27 in api, worker, worker2 and scheduler. `aslms daily-cycle hearing-business --dry-run` registered 0 and
queued 0: the latest held hearing is 23 Dec 2026 (court vacation), so the first asks follow the court's next sitting.
`ref_event_type` holds `hearing_business_recorded` at 490. Still to come: Verification step 4 (the actual form of a
"not recorded" answer from the first nights) and the owner's browser check of the Hearings tab.

## Row 218 next-date-direct-followups-2: built (2026-12-27)
Branch `feature/next-date-direct-followups-2`, in review. Design `docs/design/next-date-direct-followups-2.md`
(approved 27 Dec 2026). No new table or column; one reference row by migration 0052.

**Built.**
- `services/next_dates.py`, `services/next_hearing.py`: while a correction of the latest order's reading is the
  shown next hearing, Enter Next Date, Confirm and Reject answer 409 `correction_stands` (no row, event or audit row
  written). A standing correction can be reported and corrected again, or withdrawn so entering is allowed; a closed
  `manual` row of the same order and date is reopened (`next_date.reopened`), which also removes a latent
  unique-key 500. Cases entered by hand are not refused.
- Every change of a case's shown next hearing date writes the event `next_hearing_changed` (old and new date and
  basis, source, `next_date_id`, order, acting office, reason), through the engine's stored-value comparison; sources
  `court_record`, `order_reading`, `confirmation`, `correction`, `entered_date`, `order_archived`, `date_passed`,
  `repair`. Shown to every reader of the case's timeline; not an alert source; no backfill. `direct_apply --apply`
  reports `changes_recorded`.
- `workflow_actions.available` no longer offers Enter Next Date in that state (`next_dates_blocked` gains a value,
  `next_date_target` added); API reference regenerated.
- Portal: the standing-correction line in place of Enter Next Date, Report and Correct on the server's target, plain
  next-hearing history lines in the Timeline.
- Migration 0052 (`ref_event_type.next_hearing_changed`, sort order 500); its downgrade refuses while an event
  exists. Schema note added in `docs/schema/schema.md`.

**Decisions.** Owner option A (3 Nov 2026) refuse the entry; decision 1 hand-entered cases not refused; decision 3 a
correction can be corrected again; decision 6 the officer's reason is copied into the event payload (audit rows keep
only its hash), a deliberate exception to "no payload carries the note text".

**Deviations** (recorded in the design note, none changes a rule or field): the reader's "answered" check also leaves
out rejected manual rows; a correction's review event is keyed by its review time so a second review is kept;
`was_correction` on every `corrected` event; an already open manual row of the same date is used as it is; a case
rolled over with a failure is refreshed once; the portal holds a fixed copy of the server's refusal sentence.
Advisory 2 of row 203 (`test_refresh_all_commits_each_page` touching every committed case) is fixed by scoping.

**Left for later / deploy.** Deploy: `pre-migrate` backup, `migrate` step (0052), `init`, `docker compose build`,
recreate `api worker worker2 scheduler web` with the court-data switch on, check the web build ID and
`aslms-backup-1`. Then Verification 3 to 7 of the design note (before-count of standing corrections, a live refusal
check, the first day's `next_hearing_changed` count by source, the owner's browser check). Guides not changed: the
Process Workflows section was updated; the Word guides and `operations.md` need no change (no new command or setting).


### Row 218 deployed (2026-12-27)
On the owner's go, with the owner present, row 218 `next-date-direct-followups-2` was deployed from `main` at b109a84.
Images built from a clean worktree; the app services and PgBouncer stopped at 17:42:24; the `migrate` step passed its
code check (migrations up to 0052), wrote and listed the backup `20261227-1742-pre-migrate`, applied 0052 (seed nothing
to insert, audit row `system.migrated`) and ended at 18:26:15. At 18:26:53 `api worker worker2 scheduler web ai-writer`
were recreated with `--no-deps --force-recreate` and the court-data switch on (true in api, worker and worker2;
`SUMMARIES_ENABLED`, `PRECEDENT_NOTES_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api; `HEARING_BUSINESS_FROM`
2026-12-27), web build ID cvMinOKnIpqWyRqhcvLxY equal to the image's, `/` 307, `/login` 200, API health 200, 18
containers, `aslms-backup-1` up; `ref_event_type` holds `next_hearing_changed` at 500. Portal down 17:42 to 18:26. The
next-hearing history starts now (no backfill). Next, by the owner: row 345, then rows 209 and 210.

## Row 345 show-business-new-hearings-advisories: design approved (2026-12-27)
The owner approved `docs/design/show-business-new-hearings-advisories.md` as written: point 1 (sort order 490) already
closed by 707b1f3 with a test that every migration-inserted `ref_event_type` row matches the seed; the 21:30 job ends
every waiting check more than 14 days past its hearing as `not_given` (`expire_overdue`), the ask re-checks the case's
scope before any court call, counts leave out merged and family-less cases; only the input-error status codes end a
check at once; the case row lock on a given answer and in `_sync_hearings`, and adoption of a `show_business` row
beside a manual row; Case Details and the research sheet read business and short-order text only from `dossier` and
`show_business` rows (officers' typed text never reaches State-wide readers); an end-to-end `sync_sheets` test; guides,
napix notes section 7, runbook section 36. No migration, endpoint, field or screen change; deploy is a rebuild and
recreate of the app services.

## Row 345 show-business-new-hearings-advisories: built (2026-12-27)
Branch `feature/show-business-new-hearings-advisories`, no migration, no endpoint, field, error code or screen change.
`services/hearing_business.py`: `expire_overdue` (first step of the 21:30 job, also when `HEARING_BUSINESS_FROM` is
empty or the cap is 0, counted and rolled back in a dry run) ends every waiting check whose hearing date is more than 14
days before the run's IST date as `not_given` (asks and last answer kept) and resolves its open `fetch_show_business`
failure; `expired` in the job's result, `job_runs` counters and `aslms daily-cycle hearing-business [--dry-run]`.
`ask` skips a merged or family-less case as `out_of_scope` with no call; `ends_at_once` keeps `input_refused` for
603 to 608, 619, 620, 623 or no status, any other status is one empty answer; a given answer takes the case row lock
after the call and before the write. `counts` joins the case conditions and counts a `not_given` check by
`updated_at`. `services/cases.py::_sync_hearings` takes the case row lock before it reads the hearing rows and adopts a
`show_business` row of the date when the record's (date, purpose) is held by an officer's `manual` row (its purpose
kept, the officer's row untouched). Case Details and the research case sheet read both hearing texts only from
`dossier` and `show_business` rows; a `manual` row takes none of the sheet's five hearing places. Tests: the status
rule (unit), the 14-day end, the out-of-scope skip, the counts, two-session lock tests both ways, the adoption beside a
manual row, the manual short order, the sheet pass end to end, 0051's sort order and a guard that every
`ref_event_type` row 0046 to 0052 insert matches the seed. Documents: Software Documentation 1.18, napix notes §7
(Show Business in daily use, with a placeholder for the first nights' forms) and §10.3, runbook §36, the Process
Workflows sections 2.4 and 2.7, the schema note. Deviations in the design note (the guard reaches back to 0045; a
repeated history entry; `asks_per_check` by `updated_at`; the lock statement in place; the Process Workflows and the
`TOC_PAGES` check by a Word rendering). Deploy: rebuild and recreate the app services with the court-data switch on;
then Verification 2 to 6.

### Row 345 deployed (2026-12-28)
On the owner's go, row 345 `show-business-new-hearings-advisories` was deployed from `main` at 1b5ab19 with no
migration and no backup step: images built from a clean worktree, then `api worker worker2 scheduler web ai-writer`
recreated with `--no-deps --force-recreate` and the court-data switch on, 08:10:57 to 08:11:15 (true in api, worker and
worker2; `SUMMARIES_ENABLED`, `PRECEDENT_NOTES_ENABLED` and `RESEARCH_INDEX_ENABLED` true in api;
`HEARING_BUSINESS_FROM` 2026-12-27). The portal is unchanged, so the web build ID stayed cvMinOKnIpqWyRqhcvLxY (image
layers cached, equal to the running one); the api runs image db2fd088e462 with `expire_overdue`. `/` 307, `/login`
200, API health 200, 18 containers, `aslms-backup-1` up. The 21:30 job's dry run: expired 0, registered 0, queued 0
(court vacation). By the owner (28 Dec 2026): rows 347, 349 and 350 come as one cycle right after row 209, before
row 210 and before the courts sit again.

## Row 209 totp-authenticator: built (2026-12-28)
Branch `feature/totp-authenticator`, migration 0053 (not applied to the dev database). An optional authenticator app
for every login, the Super Administrator included, replacing the e-mailed code once switched on (this changes
`otp-and-profile` decision 1, as approved on 30 Oct 2026). Data: `ref_second_factor` (`email`, `totp`),
`auth_settings` (versioned, version 1 `{totp}` by the seed), `user_authenticators` (secret AES-256-GCM under
`ASLMS_TOTP_KEY`, row id as associated data, wiped when the app ends), `user_recovery_codes` (argon2id),
`otp_codes.method` with a nullable `code_hash`, `user_sessions.signed_in_with`, the `authenticator_reset` ticket kind
with one open ticket per login, the reserved function `admin.sign_in_security`. Services `totp.py` (RFC 6238 with the
standard library, the window t-1..t+1, replay by `last_used_step`, the `segno` QR code, the key), `second_factor.py`
(the method layer, SMS shown as a later provision only), `authenticators.py` (set-up, confirmation, recovery code,
switching off, reset, rekey); sign-in, resend and password reset go through the method layer; every wrong app,
recovery, replacement or switch-off code counts toward the sign-in lock; set-up codes do not. API: `POST
/auth/recovery/verify`, `/me/authenticator` (state, setup, confirm, recovery-code, remove, reset-request),
`GET/PUT /admin/sign-in-security`, `POST /admin/tickets/authenticator-reset`; `method`, `recovery_allowed` and a
nullable `sent_to` on the login step; `authenticator_code` on the reset confirm; `authenticator` on
`GET /admin/users/{id}`. CLI `aslms users reset-authenticator` (the Super Administrator's own app only),
`aslms users authenticator-status`, `aslms ops totp-rekey`. Preflight names `ASLMS_TOTP_KEY` (an error in prod) and a
previous key equal to it (a warning). The 5-minute session sweep ends stale set-ups. Runbook sections 5, 14, 15 and the
new 37 (server clock); `.env.example`. Deviations in the design note (12, none changes a rule). Deploy: the owner adds
`ASLMS_TOTP_KEY` to `.env` with a sealed offline copy; `pre-migrate` backup, the `migrate` step (0053), `init` (seed),
`docker compose build`, recreate the app services with the court-data switch on. The portal is row 210.


## Row 356 show-business-row-fixes: design approved (2026-12-28)
The owner approved `docs/design/show-business-row-fixes.md` with proposal A for decision 1: a full record never writes
an officer's `manual` hearing row; the court's hearing is kept on its own `dossier` row beside it (migration 0054
replaces the unique key on `case_hearings` by two partial unique indexes, court rows on (case, date, purpose) and manual
rows on (case, date)). An adopted Show Business row takes the court's purpose, so the follow-up refreshes keep updating
it (row 349); a status on a non-200 answer reads the same as on HTTP 200 through `answer_for_error` (row 350). The
owner also chose to deploy rows 209 (migration 0053) and 356 (0054) together in one downtime once row 356 is merged,
before the courts sit again; row 210 follows.

## Row 356 show-business-row-fixes: built (2026-12-28)
Branch `feature/show-business-row-fixes`, migration 0054 `case_hearings_court_key` (not applied to the dev database;
it goes with 0053 of row 209 in one downtime). Rows 347, 349 and 350 in one cycle, no feature added. `case_hearings`
is unique on (case_id, business_date, purpose) over court rows only (`ix_case_hearings_court_key` WHERE source <>
'manual') and on (case_id, business_date) for officers' rows (`ix_case_hearings_manual_date`); the old constraint is
dropped after both indexes exist; the upgrade stops on two `manual` rows of one (case, date), the downgrade refuses
while a `manual` and a court row share a key. `cases._sync_hearings` reads and writes court rows only: an officer's
Update After Hearing row is never changed by a full record (row 347), the court's hearing of the same date and purpose
is its own `dossier` row, and an adopted Show Business row takes the record's purpose so the next full record writes
onto it by key (row 349); row 345 decision 7's `adopted` branch and its deviation 2 are gone. `apply_show_business`
leaves `manual` rows out when it names a new row, so beside an officer's row of purpose `''` the court's row takes
`''`. `hearing_business.answer_for_error` reads a status alike on HTTP 200 and on any other HTTP answer (row 350): a
District Court 601 or 609 on HTTP 400 is one empty answer and the `show_business` queue row ends `done`; 629, 626, 627,
631 and an unreadable body stay faults on the failure ladder. No API, screen, setting, audit or reference-data change.
Documents: `schema.md` (the `case_hearings` Notes cell and the row 356 note), notes §7, runbook section 36,
`ASLMS_Process_Workflows.md` §4.11; the Software Documentation waits for the next guides catch-up (row 351). Deviation
in the design note: the migration was autogenerated against a scratch database at 0053, since the dev database is at
0052 and autogenerate refuses a database behind head. Deploy with row 209: `pre-migrate` backup, the `migrate` step
(0053 then 0054), `init` (row 209's seed), `docker compose build`, recreate `api worker worker2 scheduler web
ai-writer` with the court-data switch on; Verification 1 of the design note before the `migrate` step.

## Row 356 show-business-row-fixes: tests and review passed (2026-12-28)
The branch passed tests and review and is in `review` on the backlog. Behaviour covered by, among others,
`test_full_record_leaves_manual_row_as_written`, `test_full_record_twice_updates_adopted_row`,
`test_full_record_twice_without_show_business`, `test_show_business_beside_manual_empty_purpose`,
`test_update_after_hearing_beside_the_courts_row`, `test_ask_dc_http_400_status_follows_decision_5`,
`test_ask_hc_and_dc_read_a_status_alike` and `test_migration_0054_up_refused_down_up`. Left for later: the Software
Documentation sentence of design decision 10, now written into backlog row 351 (the next guides catch-up); the Hosting
Guide is unchanged. No new setting or command, so `.env.example` and `docs/team/README.md` are unchanged. The deploy
with row 209 and Verification 1 of the design note are still to come.

## Rows 209 and 356 deployed together (2027-01-01)

Rows 209 `totp-authenticator` and 356 `show-business-row-fixes` deployed together on 1 Jan 2027 from `main` at 49eefcb
(on the owner's go; CI on main green, 49 min 39 s). Row 356's Verification 1 before the `migrate` step: `case_hearings`
held only `dossier` rows (496,921), no `manual` row with a bench or cause-list type and no doubled `manual` date, so
nothing to report. Images built from a clean worktree of `main`; `api worker worker2 scheduler web ai-writer pgbouncer`
stopped at 12:38:32; the `migrate` step wrote and listed the backup `20270101-1238-pre-migrate`, applied 0052 -> 0053
-> 0054 and seeded 11 rows (`auth_settings` +1, `ref_permission` +1, `role_permissions` +9); preflight raised no
`ASLMS_TOTP_KEY` finding. `init` then ran (database at head 0054, role passwords set, nothing left to seed), PgBouncer
started, and the app services were recreated with `--no-deps --force-recreate` and the court-data switch on (back at
13:20:06; the portal was down 12:38 to 13:20). Checks: `alembic_version` 0054; `case_hearings` indexes
`ix_case_hearings_court_key` and `ix_case_hearings_manual_date` present and
`uq_case_hearings_case_id_business_date_purpose` gone, the row count unchanged at 496,921 (row 356 Verification 3);
web build ID `uinL0rsycaVguoPYUka3x` equal to the image's; `NAPIX_ENABLED` true in api, worker and worker2;
`HEARING_BUSINESS_FROM` 2026-12-27 in the scheduler; `ASLMS_TOTP_KEY` present in the api (value not read); `/` 307,
`/login` 200, API health 200; 18 containers; `aslms-backup-1` up, the last restore check passed.
`aslms users authenticator-status`: 0 of 8 logins use the authenticator app (row 209 Verification 4), so every
sign-in still uses the e-mailed code until the portal screens of row 210 are deployed. Still to come: row 356
Verification 4 and 5 after the court's first sittings, row 209 Verification 5 to 7 with the owner's live phone check
after row 210.
