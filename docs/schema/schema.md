# ASLMS v2 — database schema (as built; DB_STANDARD v1.2, migration `0001_core`, 29 Sep 2026)

Source: `docs/Legal_Case_Monitoring_Portal_Plan.docx` section 7 (data groups), the decisions log and
`docs/DB_STANDARD.md` (the binding standard; where the two disagree, the standard wins and this file is updated in
the same commit). The database starts empty; there is no migration of earlier data. Implemented by the single
Alembic migration `0001_core` in `backend/` (67 tables; the model modules under `backend/aslms/domain/` are the
executable form of this document, and `tests/unit/test_schema_metadata.py` keeps the two in step).

**Addendum (approved 1 Oct 2026): `docs/schema/napix_coverage.md`** maps every field the NAPIX APIs
return (docs/specs/napix_field_inventory.md) to a table and column, and adds `napix_responses`, `high_courts`,
`causelist_bench_days`, `case_transfers`, `case_writ_info` and the columns listed there. Migration 0001 is
written from this document plus the approved addendum. **As built (1 Oct 2026):** migration `0001_core`, 73 tables
(the 67 here plus the addendum's six); the decisions log entry "Migration 0001 and seed" records how.

## Conventions (DB_STANDARD §0–§9)
- **Keys.** `id uuid PRIMARY KEY DEFAULT uuid_generate_v7()` (RFC 9562, time-ordered); `uuid6.uuid7()` in Python
  when the id is needed before flush. Business identifiers (CNR, `est_code`, `code`, e-mail) are UNIQUE columns.
  `custody.case_id` and `document_text.document_id` are 1:1 primary keys; `ref_*` tables are keyed by `code`.
- **Table classes.** Every table is `reference` (`ref_*`), `master`, `transaction` or `derived`, declared as
  `__table_class__` on the model and written as `COMMENT ON TABLE … 'class=…'` (`\dt+` shows it).
  Derived tables re-buildable from other tables include `case_office_scores`, `order_sections`,
  `insight_case_facts` (design `state-insights`, migration 0039), `research_chunks` and `research_embeddings` (design
  `research-index`, migration 0042), `research_case_vectors` and `case_summaries` (design `similar-and-summaries`,
  migration 0044).
- **Reference numbers.** Records people quote carry `ref_no varchar(40) NOT NULL UNIQUE`:
  `ASLMS/<OFFICE or COURT>/<TYPE>/<YYYY>/<NNNNNN>` (`ASLMS/GHC/CASE/2026/001842`, `ASLMS/EDU/NOTE/2026/000042`).
  `CASE` is allocated on the case's court code (`courts.ref_code`) however the case is created; other types are
  allocated on the acting office, and `ALR` on `GOA` (DB_STANDARD v1.3 §3). One counter per (code, type, year) in
  `ref_sequences`; allocated once at insert, never changed, with one exception: the owner's one-time renumbering of
  25 Oct 2026 turned every `ASLMS/GOA/CASE/<YYYY>/<NNNNNN>` into `ASLMS/GHC/CASE/<YYYY>/<NNNNNN>` with the same year
  and number (design `case-ref-court-prefix`). Types: `CASE` cases, `REQ` requests (retired
  by `custody-workflow`, never allocated), `NOTE` case notes (allocated at finalisation for a draft), `DOC` uploaded court filings and internal documents, `TRF` ownership transfers, `NXT` manual next dates,
  `ALR` alerts, `TKT` admin tickets (allocated on the target department's code; design `user-memberships`). The API accepts a `ref_no` (also as `ASLMS-GHC-CASE-2026-001842` in a URL) wherever a case id is, and also an old `ASLMS/GOA/CASE/…` or `ASLMS-GOA-CASE-…` number (rule in `refno.current_case_ref_no`, DB_STANDARD §3a).
- **Code sets.** Eight enumerations users see as labels are `ref_*` tables (`code` PK, `label`, `description`,
  `sort_order`, `is_active`): `ref_role`, `ref_office_kind`, `ref_case_stage` (+ `phase`),
  `ref_note_kind`, `ref_doc_type` (+ `doc_group`), `ref_alert_kind` (+ `default_severity`), `ref_event_type`
  (+ `timeline_label`, `icon_key`, `is_tracking_card`), plus `ref_record_type`; `ref_ticket_kind` added by
  `user-memberships` (migration 0008); `ref_request_kind` dropped by `custody-workflow` (migration 0009), so
  eight `ref_*` tables plus `ref_record_type` and `ref_ticket_kind`. Retired codes stay as rows with
  `is_active = false` (the Python members stay, so old rows still load). The business columns are
  `varchar(40) REFERENCES ref_*(code)`; the Python enums stay the ORM type (their values are the codes) and the seed
  upserts one row per member (`ref_case_stage`'s seven appeal and contempt codes also come from migration 0016). The other 48 enumerations (statuses, sources, channels, scan states…) stay native
  Postgres enum types.
- **Extensions.** `btree_gist` (trusted; created by migration 0028 `case_ref_court_prefix` for the exclusion constraint on `courts.ref_code`).
  `vector` (pgvector 0.8.7, not trusted, created by migration 0042 `research_index` through `migrate` as the cluster
  superuser; the server image is `infra/postgres/Dockerfile`; DB_STANDARD §13).
- **Timestamps.** `timestamptz` in UTC, IST in the API; court dates as `date`. `created_at` everywhere, `updated_at`
  on the mutable tables (`case_note_drafts` added by `custody-workflow`), maintained by the `set_updated_at()` trigger.
- **Audit columns.** `ActorSnapshotMixin` (`actor_user_id`, `actor_name`, `actor_designation`, `actor_office_code`)
  where accountability matters; `created_by` / `updated_by` (FK `users`, SET NULL, NULL for system writes) on
  masters and on transactions users write that carry no snapshot.
  Report exports write one `audit_log` row (`report.exported`) (design `reports-dashboards`).
  Insights exports write one `audit_log` row (`insights.exported`, entity `insights`, no id); the Insights groupings
  and cause-title names write `insights.group_created`, `insights.group_updated`, `insights.category_grouped`,
  `insights.case_type_grouped` and `title_name.create`, `title_name.update`, `title_name.deactivate`,
  `title_name.reactivate` (design `state-insights`). Opening Insights writes nothing.
  Precedent notes write `precedent_note.requested` (entity `precedent_note`, the note's id; the first version and
  every Write Again) and `precedent_note.written` (when a version ends, in any state), counts only, never the
  officer's issue or any text written by the model (design `precedent-notes`, decision 26).
- **No deletion.** Every foreign key to a legal-record table is `ON DELETE RESTRICT`. CASCADE remains only on
  `otp_codes`, `refresh_tokens`, `user_notification_preferences`, `notifications`, `digests`, `case_office_scores`,
  `causelist_reconciliations`, `document_text`, `sourcetrace_ingestions`, `assistant_messages`,
  `napix_call_log`. Lifecycle is state: `cases.closed_at`, `documents.archived_at`, `withdrawn_at` on
  transfers, `is_current` on parties and advocates. Masters are deactivated (`is_active`, `deactivated_at`),
  organisation masters versioned (`valid_from`, `valid_to`).
  **Deviation from DB_STANDARD §6 / §9 (owner's rule of 7 Oct 2026):** `aslms_app` may DELETE from
  `case_note_drafts` and `case_note_draft_documents`, which hold unfinished drafts, not legal records (design
  `custody-workflow`, decisions 12–13).
  **Deviation from DB_STANDARD §2 / §6 (design `state-insights`, decision 13):** the derived arrays
  `insight_case_facts.named_title_department_ids` and `named_counsel_department_ids` hold Department-tier office
  ids with no foreign key (PostgreSQL has none on array elements). Offices are never deleted, the builder writes only
  Department-tier ids, and a database test checks every stored id against `offices`. The fact rows are updated in
  place and never deleted, so no child table (which would need DELETE) is used.
- **Append-only** (trigger `aslms_forbid_change`): `events`, `audit_log`, `case_notes`, `custody_history`,
  `case_stages`, `admin_ticket_documents`, `membership_documents` (the last two added by `user-memberships`),
  `case_note_attachments` (added by `custody-workflow`, migration 0009), `precedent_note_entries` (added by
  `precedent-notes`, migration 0048).
- **Roles.** `aslms_owner` (migrations), `aslms_app` (API, workers, CLI: SELECT/INSERT/UPDATE; INSERT only on the
  append-only tables; DELETE only on the cascade list; no DDL), `aslms_readonly` (SELECT on every table; member
  of the predefined role `pg_monitor` for the statistics views read by the Prometheus postgres exporter, migration
  0020, design deployment-checklist decision 27; no write and no DDL). The cluster superuser (`POSTGRES_USER`) is
  used only by `init`, `migrate` and `backup`; the application never connects as it (design deployment-checklist
  decision 5).
- Every JSON answer from NAPIX is kept verbatim once, in `napix_responses.payload`; `case_snapshots` names the answer
  and block it comes from. The small `raw` columns of the dossier's child tables keep their row; `cases.raw` and
  `orders.raw` are no longer written (storage-tidy-up). Scope checks use `offices.path` prefix matching, in SQL only.
- Case visibility is one rule (`services/visibility.py::visibility_bases`, design `cases-api`): the bases
  `state`, `owner`, `recommended`, `pool`, `allotted`, `custody`, `counsel` (`request` removed by
  `custody-workflow`; the custody basis follows the holder membership), OR-ed in SQL for every
  list and evaluated for one case on every detail; summaries of any case are searchable, details only within
  the rule. (user-memberships, migration 0008) The rule is evaluated per active membership and OR-ed;
  functions are per membership (type matrix + the membership's overrides); the union is only a gate.
- Document visibility is one rule (`services/visibility.py::document_visible_condition`, design
  `documents-uploads`): the document function, a visible case the document belongs to (directly or through an
  order), and the document's own setting (`record_visibility_condition`: court records and `counsel_shared` to
  everyone on the case, `case_scope` to everyone but standing counsel, `private_to_office` to the office itself,
  its department-wide callers and the uploader; a State-wide reader sees private records only with
  `cases.view_private_all` (the super admin and, by default, the Auditor); State oversight and the central operator
  do not see `private_to_office` notes and documents or custody remarks (alerts-visibility-roles)). Notes reuse
  `record_visibility_condition`.

## Group 0 — Code sets and sequences (reference)
| Table | Columns | Notes |
|---|---|---|
| `ref_role` (reference) | code (PK, never changes), label varchar(120) NOT NULL, description text NULL, sort_order, is_active, created_at, updated_at | **Seeded from `Role`** with the full user-type names: Super Administrator, State Oversight Officer, Head of Department, Department Administrator, Department Officer, Directorate Officer, Referral Reviewer, Standing Counsel, Central Operator, Auditor. **Descriptions from the plan's Table 1** (design `portal-ui-polish-2`, decisions 7 and 8). The seed sets labels and descriptions on insert only. **Migration 0026** relabels a row only while its label still holds the old seeded text (`Super admin`, `State oversight`, `Dept head`, `Dept admin`, `Dept officer`, `Directorate user`, `Referral reviewer`, `Standing counsel`, `Central operator`); sets a description only where it is NULL; adds the unique index **`uq_ref_role_label_lower`** on `lower(label)`. **Editing.** The label and description are edited only by holders of `access.manage_types` through `PATCH /admin/access/types/{role}/name`: label 1 to 80 characters, white space collapsed, unique without regard to case; description up to 200 characters, empty = NULL; audited `access.type_edited` with before and after `{code, label, description}`. No FK changes. The `aslms_app` UPDATE grant on reference tables is existing (0001), so no new grant is needed. |
| `ref_office_kind`, `ref_note_kind`, `ref_record_type` | code (PK), label, description, sort_order, is_active | Seeded from `OfficeKind`, `NoteKind`, `RecordType`. (custody-workflow) `ref_note_kind` + `opinion`, `hand_over`; `hearing` labelled "Hearing note"; `correction` retired; `ref_record_type` `REQ` retired. `ref_request_kind` dropped by migration 0009. (offices-import, migration 0036) `ref_office_kind` + `board_corporation` "Board / Corporation" (41), `statutory_authority` "Statutory Authority / Commission" (42), `society_mission` "Society / Mission / Project" (43), `institution` "Institution" (44), `local_body` "Local Body" (45), `autonomous_council` "Autonomous Council" (46), each with its description; `directorate` relabelled "Directorate / Commissionerate" (while unedited) with its description. All six sit under a department only, at the directorate tier; none is Department-tier. |
| `ref_case_stage` | + phase (`main` / `appeal` / `contempt` / `counsel`) | The lifecycle stages in order (reference class; `code` PK; `case_stages.stage` → RESTRICT). 17 seeded from `Stage`, then 7 added by `case-stages-extension` (migration 0016, a reference-data migration: `ON CONFLICT DO NOTHING`, the seed carries the same labels and phases): `review_petition_filed`, `appeal_dismissed` ("Appeal or review dismissed"), `appeal_allowed` ("Appeal or review allowed"), `further_appeal_filed` ("Further appeal filed (higher court)"), `complied_after_dismissal` (phase `appeal`, sort 180–220); `vakalatnama_submitted`, `contempt_disposed` (phase `contempt`, sort 230–240). 24 rows, all active. Gaps count only `main` stages. |
| `ref_doc_type` | + doc_group (`court_record` / `court_filing` / `internal`) | The filing vocabulary. |
| `ref_alert_kind` | + default_severity | (custody-workflow) + `workflow` ("Workflow", `normal`); `request_due` retired. (alerts-visibility-roles) + `new_note` ("New note", `normal`, sort 130) and `listed_tomorrow` ("Listed for tomorrow", `critical`, sort 140), migration 0022 and the seed. |
| `ref_event_type` | + timeline_label, icon_key, is_tracking_card | Timeline labels live in data. `case_taken_over` (tracking card) added by recommend-and-claim (seed only). (custody-workflow) `request_sent`, `request_answered` retired. (data-load-console) `case_merged` ("Case merged", not on the tracking card), seed only. (ownership-refinements) `recommendation_closed` ("Recommendation closed", `timeline_label` the same, not on the tracking card, `sort_order` 370, active), migration 0021 and the seed (`EventType.RECOMMENDATION_CLOSED`); payload `{recommendation_id, office_code, claimed_by_office_code, ownership_id, origin, band}`, plus `backfill: true` from the one-off command; shown on the timeline like `dismissed` (to the named department and to State-wide readers). |
| `ref_permission` | + module (`users`, `access`, `admin`, `cases`, `custody`, `requests`, `stages`, `notes`, `documents`, `alerts`, `next_dates`, `reports`, `dashboard`, `assistant`, `audit`) | The functions of the application, seeded from `Permission` (added 1 Oct 2026, migration 0003); `admin.designations` added 4 Oct 2026 (43 functions, seed only, no migration); `admin.scoring` and `cases.take_over` added by recommend-and-claim (45 functions, seed only), `cases.release` relabelled "Stop watching"; `users.propose_head` and `admin.tickets` (reserved: enabled for no type, never overridden) added by `user-memberships` (47 functions, seed only); `custody.recall` and `custody.track` added and `requests.send`, `requests.answer` retired (`is_active = false`, matrix rows disabled, ignored by access) by `custody-workflow` (49 rows, 47 active, seed only); `admin.sourcetrace` ("SourceTrace ingestion", enabled by default for `central_operator`) added by `sourcetrace-connector` (50 rows, 48 active, seed only); `admin.data_load` ("Manage the data load", module `admin`, enabled for no type by default) added by `data-load-console` (51 rows, 49 active, seed only); `admin.service_health` ("System health", module `admin`, enabled for no type by default) added by `api-health-checker` (52 rows, 50 active, seed only); `cases.view_private_all` ("View private records State-wide", module `cases`; "With View all cases: also the notes, documents and file remarks kept private to an office") added by `alerts-visibility-roles` (53 rows, 51 active, seed only); it takes effect only in a State-wide membership (super admin or `cases.view_all`), is enabled by default for `auditor`, and the super admin holds it always; `seed` refreshes labels and descriptions from `PERMISSION_LABELS`. |
| `ref_ticket_kind` | code (PK), label, description, sort_order, is_active | Seeded from `TicketKind`: `head_change` ("Head of department change"). Added by `user-memberships` (migration 0008). (totp-authenticator, migration 0053) + `authenticator_reset` ("Authenticator App Reset"); `ref_second_factor` added, see "Authenticator app" below. |
| `ref_sequences` | office_code, record_type (FK ref_record_type), year, last_value; PK (office_code, record_type, year) | Locked row by row by `allocate_ref_no`. `office_code` holds the office code, or for `CASE` the court's `ref_code`. |

> `ref_alert_kind` gains `next_date_review` (default severity `normal`); `ref_event_type` gains
> `next_date_reviewed` and `next_date_entered` (tracking card); next-date-extraction, migration 0018 and the seed.
> `ref_permission`: `next_dates.review` described as "Confirm or reject next dates read from orders, and enter next
> dates by hand" (seed only).

> `ref_event_type` gains `next_date_differs` ("Next date differs from the court", a court event, not on the tracking card, sort 390); `ref_alert_kind` gains `next_date_reported` ("Next date reported as wrong", default
> severity `normal`, sort 150); next-date-direct, migration 0034 and the seed. `ref_permission` (seed only):
> `next_dates.report_wrong` "Report Wrong Next Date" and `next_dates.correct` "Correct Misread Next Date";
> `next_dates.review` relabelled "Enter Next Dates" (55 rows, 53 active).

> **`ref_event_type`** gains `next_hearing_changed` (label "Next hearing changed", timeline label "Next hearing date
> changed", `is_tracking_card` true, `sort_order` its position in `EventType`, appended last (500), active), inserted by
> migration 0052 with `ON CONFLICT (code) DO NOTHING` and by `aslms seed`; design next-date-direct-followups-2. Payload
> `{from_date, to_date, from_basis, to_basis, from_corrected, to_corrected, source, next_date_id, ref_no, order_id,
> order_no, order_date, office_code, reason}`; `source` one of `court_record`, `order_reading`, `confirmation`,
> `correction`, `entered_date`, `order_archived`, `date_passed`, `repair`; `reason` is the text given with a person's
> action (the one next-date event whose payload carries it). Shown on the case Timeline to every reader of the case;
> not an alert source.

## Group 1 — Organisation and authentication
| Table | Columns (key ones) | Notes |
|---|---|---|
| `offices` (master) | code (unique, e.g. `EDU`, `EDU-DSE`), name, kind (→ `ref_office_kind`), parent_id (self FK), path (materialised, e.g. `GOA/EDU/EDU-DSE`, indexed), is_active, deactivated_at, valid_from, valid_to, created_by, updated_by | Departments and directorates are rows of one table; the visibility tier is derived from kind and path depth. As built (offices-admin, 4 Oct 2026, no migration): `path` is the chain of codes from the root inclusive; `code` and `kind` are immutable after insert; `parent_id` is never changed by the application (no re-parenting); placement: department, central, advocate_general under state, directorate under department, unit under department, directorate, central or advocate_general; deactivation refused while active children, users, ownership or custody reference the office. (offices-import, migration 0036, no column change) placement adds `board_corporation`, `statutory_authority`, `society_mission`, `institution`, `local_body` and `autonomous_council` under department; unit also under each of them; codes created from 14 Nov 2026 are 2 to 17 characters (`^[A-Z0-9][A-Z0-9-]{1,16}$`) so every `ref_no` the office allocates fits `varchar(40)` and `ref_sequences.office_code varchar(20)`. A Department-tier office may exist without an active head (after a head is ended, or when created by `aslms offices import` with No Head Yet); `departments_without_head` lists them. |
| `designations` (master) | code (unique), name, sort_order, is_active, deactivated_at, valid_from, valid_to, created_by, updated_by | Secretariat designations; seeded with 18, extended under Administration. As built (offices-admin, no migration): `code` immutable (letters, digits, `-`, `_`); `name` and `sort_order` editable; deactivated, never deleted; edited by the new function `admin.designations`. |
| `users` (master) | email (unique), mobile, password_hash (argon2), full_name, designation (text as shown), designation_id (→ designations), office_id (→ offices RESTRICT, **NULL only for a login that has never held an office**), role (→ `ref_role`, **NULL with office_id**), is_active, last_login_at, must_confirm_profile, password_changed_at (timestamptz NULL), must_change_password (boolean NOT NULL default false), profile_confirmed_at (timestamptz NULL), created_by, updated_by | **A login** (user-memberships, migration 0008). `office_id`, `role`, `designation`, `designation_id` mirror the primary membership (written only by the membership service, never read for authorisation; kept at the last values when the login has no active membership after an exit). Added by `office-head-picker` (migration 0029): a login created by the Super Administrator with **no office yet** has `office_id` and `role` NULL until its first membership, which becomes primary and writes the mirror; CHECK `ck_users_placed` ((office_id IS NULL) = (role IS NULL)). Such a login signs in, changes its password and confirms its profile, but holds no function and sees nothing. Authority lives in `user_memberships`. `super_admin` (added 1 Oct 2026) holds every function and cannot be denied; an inactive login has none. Added by `otp-and-profile` (migration 0010): `password_changed_at` is set by every password set and by an e-mail change, and access tokens issued before it (whole seconds) are refused; `must_change_password` is set when anyone other than the person sets the password (creation, administrator reset, CLI) and cleared by the person's own change or reset; `profile_confirmed_at` is the first profile confirmation (`must_confirm_profile` false afterwards). Back-fill `must_change_password = must_confirm_profile`. While either flag is set the API admits only the first-sign-in endpoints. |
| `user_memberships` (master, versioned) | id (uuid v7 PK), user_id (→ users RESTRICT), office_id (→ offices RESTRICT), department_id (→ offices RESTRICT; the Department-tier ancestor of office_id, NULL for a State-tier office; derived at insert, immutable), role (→ `ref_role`), designation (text as shown, ≤ 200), designation_id (→ designations RESTRICT, NULL allowed), is_primary boolean NOT NULL default false, is_active, deactivated_at, valid_from, valid_to, end_reason (text ≤ 500, NULL; set when ended), created_at, updated_at, created_by, updated_by (→ users SET NULL) | One row per office a person serves in, with that office's designation and user type. Partial unique `ix_user_memberships_one_per_department` (user_id, department_id) NULLS NOT DISTINCT WHERE is_active; partial unique `ix_user_memberships_primary` (user_id) WHERE is_primary AND is_active; partial unique `ix_user_memberships_one_super_admin` (role) WHERE role = 'super_admin' AND is_active; partial unique `ix_user_memberships_one_dept_admin` (department_id) WHERE role = 'dept_admin' AND is_active; partial unique `ix_user_memberships_one_dept_head` (department_id) WHERE role = 'dept_head' AND is_active; index `ix_user_memberships_office_active` (office_id) WHERE is_active. CHECKs `ck_user_memberships_active` (is_active = (deactivated_at IS NULL)), `ck_user_memberships_primary_active` (NOT is_primary OR is_active). A `super_admin` membership is the login's only membership and is written only by the CLI; `dept_admin` and `dept_head` sit at the department office (service). A login may have no active membership after an exit, or before its first office (office-head-picker). Ended, never deleted. Functions per membership = type matrix + the membership's overrides; visibility = the union over active memberships (design `user-memberships`, migration 0008). |
| `role_permissions` (master) | role (→ `ref_role`), permission (→ `ref_permission`), is_enabled, created_by, updated_by; unique (role, permission) | The type matrix: one row per type and function, seeded from the plan's Table 1; only `access.manage_types` (the super admin) switches `is_enabled`. Added 1 Oct 2026 (migration 0003). `alerts-visibility-roles` changed two defaults on 21 Oct 2026 (owner's decisions, section 6 items 13 and 15): `dept_head` + `custody.recall`, `auditor` − `assistant.use`. Migration 0022 applies them to an already seeded database once. It changes a row only while it still holds the old default with `updated_by IS NULL` and no `access.matrix` audit row for it. Each change writes an `access.matrix_default_changed` audit row and an `access_changed` event; a customised row is kept, with an `access.matrix_default_kept` audit row. The seed's `DEFAULT_MATRIX` carries the new defaults for fresh databases. Defaults of next-date-direct (seed): `next_dates.report_wrong` for the department head, department admin, department officer and directorate user; `next_dates.correct` for no type (the Super Administrator only, who holds every function). |
| `user_permissions` (master) | user_id, membership_id (→ user_memberships RESTRICT, NOT NULL), permission (→ `ref_permission`), effect (`grant` / `deny`), granted_by_user_id, reason, is_active, deactivated_at, valid_from, valid_to, actor snapshot; unique (membership_id, permission) | Overrides per membership (user-memberships, migration 0008; `user_id` equals the membership's user); never deleted, ended with `valid_to` / `is_active`. A non-super-admin may grant only functions they hold in the acting membership, to memberships in their own office subtree, of the types `dept_officer`, `directorate_user`, `standing_counsel`, `referral_reviewer`. `admin.tickets` is never overridden. Added 1 Oct 2026 (migration 0003). |
| `admin_tickets` (transaction) | id (uuid v7 PK), ref_no (unique, `ASLMS/<department code>/TKT/<yyyy>/<n>`), kind (→ `ref_ticket_kind`), status (`ticket_status`: `open` / `approved` / `rejected` / `withdrawn`), department_id (→ offices RESTRICT, NULL for a kind with no department), target_user_id (→ users RESTRICT, NULL), target_membership_id (→ user_memberships RESTRICT, NULL; for `add` filled on approval), requested_by_user_id (→ users RESTRICT), requested_by_membership_id (→ user_memberships RESTRICT), actor snapshot (actor_user_id, actor_name, actor_designation, actor_office_code — the requesting membership), payload jsonb NOT NULL (the proposed change, per kind), request_remark (≤ 2,000, NULL), result jsonb NULL (what approval applied), decision_remark (≤ 2,000, NULL), decided_by_user_id (→ users SET NULL), decided_by_name, decided_by_designation, decided_by_office_code (snapshot), decided_at, created_at, updated_at | CHECKs `ck_admin_tickets_decided` ((status = 'open') = (decided_at IS NULL)), `ck_admin_tickets_reject_remark` (status <> 'rejected' OR decision_remark IS NOT NULL), `ck_admin_tickets_head_change` (kind <> 'head_change' OR department_id IS NOT NULL). Partial unique `ix_admin_tickets_one_open_head_change` (department_id) WHERE kind = 'head_change' AND status = 'open'; indexes `ix_admin_tickets_status_created` (status, created_at), `ix_admin_tickets_department_status` (department_id, status). Trigger `admin_tickets_closed_frozen` refuses UPDATE of a row whose old status is not `open`. Never deleted. Written only by `services/tickets.py` (design `user-memberships` decisions 15–19, migration 0008). |
| `admin_ticket_documents` (transaction, append-only) | id (uuid v7 PK), ticket_id (→ admin_tickets RESTRICT), document_id (→ documents RESTRICT), actor snapshot, created_at | Unique (ticket_id, document_id). The document is kind `admin`. No UPDATE or DELETE for `aslms_app`. |
| `membership_documents` (transaction, append-only) | id (uuid v7 PK), membership_id (→ user_memberships RESTRICT), document_id (→ documents RESTRICT), ticket_id (→ admin_tickets RESTRICT, NULL), actor snapshot, created_at | Unique (membership_id, document_id). The order that authorised the membership's change, findable after the ticket. No UPDATE or DELETE for `aslms_app`. |
| `otp_codes` (derived) | user_id (CASCADE), purpose (`login` / `password_reset` / `new_device`), code_hash, expires_at (10 min), attempts (max 5), consumed_at | The `id` is the challenge id. `code_hash` is HMAC-SHA256 of the 6-digit code keyed with `ASLMS_JWT_SECRET`. `consumed_at` is set on success, on the last failed attempt, and when a newer code of the same purpose is issued. Index `ix_otp_codes_user_purpose_created` (user_id, purpose, created_at) for the resend wait and the hourly cap (`otp-and-profile`, migration 0010). (totp-authenticator, migration 0053) + `method` (→ `ref_second_factor`), `code_hash` NULL for an app challenge; see "Authenticator app". |
| `refresh_tokens` (derived) | user_id (CASCADE), token_hash, expires_at, revoked_at, device_label, device_id (→ user_devices RESTRICT, NULL for tokens issued before 0010; index `ix_refresh_tokens_device_id`), session_id (→ user_sessions RESTRICT, NULL for tokens issued before 0031; index `ix_refresh_tokens_session_id`) | Rotating refresh tokens within one sign-in session: each rotation keeps `session_id`, and `expires_at` is the session's `expires_at` (no longer 14 days). Access tokens are 30-minute JWTs carrying `sid`, never past the session's end. A token without a session is refused. Presenting a rotated token again revokes every refresh token of the login (`otp-and-profile`, decision 10). |
| `user_devices` (derived) | id (uuid v7 PK), user_id (→ users RESTRICT; logins are never deleted), token_hash (char 64, unique; SHA-256 of the device token), label (text ≤ 200, the client's name for itself, NULL), user_agent (≤ 400), first_ip, last_ip (inet as text ≤ 64, valid addresses only), first_seen_at, last_seen_at, verified_at (last successful code from this device), revoked_at (NULL), created_at, updated_at | Index `ix_user_devices_user_id`. CHECK `ck_user_devices_seen` (last_seen_at >= first_seen_at). The client holds a random 32-byte device token issued after its first successful code; each sign-in names its device and refresh tokens are tied to it; a code is still asked at every sign-in (no device trust). Written only by `services/auth.py`; never deleted (`aslms_app` SELECT / INSERT / UPDATE); a revoked device stays as a record. `updated_at` trigger. Design `otp-and-profile` decision 6, migration 0010. |
| `user_sessions` (derived) | id (uuid v7 PK; the access token's `sid`), user_id (→ users RESTRICT; logins are never deleted), device_id (→ user_devices RESTRICT, NOT NULL), started_at (timestamptz NOT NULL; the e-mailed-code sign-in), expires_at (timestamptz NOT NULL; started_at + `SESSION_MAX_HOURS`, fixed at sign-in), last_activity_at (timestamptz NOT NULL; moved only by `POST /me/activity`), ended_at (timestamptz NULL), end_reason (`session_end_reason`: `signed_out` / `idle` / `limit` / `replaced` / `ended`, NULL), created_at, updated_at | One row per sign-in (design `session-timeout`, migration 0031). CHECKs `ck_user_sessions_times` (expires_at > started_at AND last_activity_at >= started_at), `ck_user_sessions_ended` ((ended_at IS NULL) = (end_reason IS NULL)). Indexes `ix_user_sessions_user_id`, `ix_user_sessions_device_id`, partial `ix_user_sessions_open` (last_activity_at) WHERE ended_at IS NULL (the sweep). Idle ends are written at `last_activity_at + SESSION_IDLE_MINUTES` and limit ends at `expires_at` by the 5-minute sweep, each with one audit row (`auth.signed_out_idle`, `auth.session_limit`). Every authenticated request checks its row. Written only by `services/sessions.py` and `services/auth.py`; never deleted (`aslms_app` SELECT / INSERT / UPDATE). `updated_at` trigger. (totp-authenticator, migration 0053) + `signed_in_with` (`sign_in_proof`). |
| `user_notification_preferences` (master) | user_id (CASCADE), channel (`in_app` / `email` / `sms`), enabled, digest (`none` / `daily`), critical_only | |

## Group 2 — Court masters (NAPIX) and places
| Table | Columns | Notes |
|---|---|---|
| `courts` | est_code (unique, NULL for a forum without a NAPIX family, e.g. `GAHC01`), name, state_code, bench_location, court_level (`hc` / `dc` / `sc` / `tribunal` / `other`), napix_family (`hc` / `dc` / NULL), ref_code varchar(10) NOT NULL (case-ref-court-prefix, migration 0028), is_active, deactivated_at | Assam district courts, the Supreme Court and forums are rows since migration 0045 (see "Courts and forums" below). `ref_code` is the court's short code in case reference numbers (`GHC` on `GAHC01`–`GAHC04`), written by the seed and the migration, never by NAPIX sync. A new establishment added by `sync_bench_master` takes the code its High Court's other establishments already hold, and is skipped with a report error when they hold none. The row is never deleted, and FKs to it stay RESTRICT. CHECK `ck_courts_ref_code_format` (`ref_code ~ '^[A-Z][A-Z0-9]{1,9}$' AND ref_code <> 'GOA'`); exclusion `ex_courts_ref_code_one_court` `EXCLUDE USING gist (ref_code WITH =, (COALESCE(high_court_id, id)) WITH <>)`: establishments of one High Court share a code, and different courts never do (needs `btree_gist`). An office code may not equal a court code; `services/offices.py` enforces this. The audit columns are unchanged (`created_at`, `updated_at`, `is_active`, `deactivated_at`). |
| `benches` | court_id, bench_id (NAPIX), judge_names, bench_type, first_seen, last_seen, is_active, deactivated_at | Bench ids change daily; keep every id as seen. |
| `case_types` | court_id, case_type_code (NAPIX numeric), type_name (e.g. `WP(C)`), full_name, aliases text[], is_active, deactivated_at | Aliases hold the spellings printed in cause lists. |
| `states` | lgd_code (unique, nullable until entered), ecourts_code (unique), name (unique), is_active, deactivated_at | Seeded with Assam (LGD 18); `master_sync` fills `ecourts_code`. |
| `districts` | state_id, lgd_code (unique, nullable), ecourts_code, name; unique (state_id, name) | Seeded with the 35 Assam districts by name; LGD codes are entered, never guessed. |
| `acts` | national_act_code (unique, nullable), name (unique), is_active, deactivated_at | From the NAPIX act master. |
| `advocates` | bar_reg_no (unique, nullable), name, name_normalised (indexed), is_active, deactivated_at | Linked from `case_advocates.advocate_id` when the dossier identifies the advocate. |
| `master_sync_runs` (derived) | master (`state` / `district` / `bench` / `case_type` / `act`), fetched_at, row_count, sha256 | |

## Group 3 — Cases
| Table | Columns | Notes |
|---|---|---|
| `cases` | ref_no (unique), cnr (unique; null only when `is_provisional`), court_id, case_type_id, case_type_text, reg_no, reg_year, case_no_text, filing_case_type_id, filing_no_text, filing_date, registration_date, date_first_list, status (`pending` / `disposed` / `unknown`), disposal_date, disposal_nature, disposal_type, short_order, date_filing_disp, reason_for_rej, next_hearing_date, next_purpose, last_hearing_date, bench_id, coram, category, sub_category, judicial_branch, state_id, district_id, fir_no, fir_year, police_station, petitioner_summary, respondent_summary, pet_advocate, res_advocate, is_provisional, is_tracked, first_seen_source (`causelist` / `search` / `discovery` / `link`), last_full_refresh_at, last_status_refresh_at, merged_into_case_id, closed_at, search_vector (tsvector, derived — see below), raw | Never fabricate a CNR: a row without one is provisional. `closed_at` is set on disposal. `merged_into_case_id` is set only by `services/case_dedupe.py::merge_provisional` (a provisional row without portal records merged into the row holding its CNR); merged rows keep their `ref_no` and events and leave every list (data-load-console, migration 0014). CHECK `ck_cases_ref_no_court` (`ref_no ~ '^ASLMS/[A-Z][A-Z0-9]{1,9}/CASE/[0-9]{4}/[0-9]{6}$' AND ref_no NOT LIKE 'ASLMS/GOA/%'`). `ref_no` is allocated on the court's `ref_code` (service rule, tested) and never changed after the renumbering of 25 Oct 2026 (case-ref-court-prefix). (next-date-direct, migration 0034) The case's one next hearing, derived and regenerable, written only by `services/next_hearing.py::refresh`: `next_hearing_on` (date NULL), `next_hearing_basis` (`next_hearing_basis`: `court` / `order` / `around` / `confirmed` / `manual`, NULL), `next_hearing_next_date_id` (uuid NULL → next_dates RESTRICT: the reading or manual row the date comes from), `next_hearing_differs_on` (date NULL: an exact reading of the latest order that differs from the court's record), `next_hearing_differs_id` (uuid NULL → next_dates RESTRICT), `next_hearing_set_at` (timestamptz NULL: when last computed). Rule (design `next-date-direct`, decision 4): the court's record — the earliest of `next_hearing_date` and the current cause-list listings that is today or later and after the latest `order_date` — else the latest open order reading dated today or later, else the court's last given date when it has passed and nothing newer came from the court (shown as Date Passed; owner, 28 Oct 2026: court dates are ultimatums), else the latest open manual row dated today or later. `next_hearing_date` itself stays the court's verbatim `date_next_list`. CHECKs `ck_cases_next_hearing_basis` (`(next_hearing_on IS NULL) = (next_hearing_basis IS NULL)`), `ck_cases_next_hearing_row` (`(COALESCE(next_hearing_basis::text, '') IN ('order', 'around', 'confirmed', 'manual')) = (next_hearing_next_date_id IS NOT NULL)`), `ck_cases_next_hearing_differs` (`(next_hearing_differs_on IS NULL) = (next_hearing_differs_id IS NULL) AND (next_hearing_differs_on IS NULL OR next_hearing_basis = 'court')`). Index `ix_cases_next_hearing_on` (`next_hearing_on`); partial indexes `ix_cases_next_hearing_differs` (`id`) WHERE `next_hearing_differs_on IS NOT NULL` and `ix_cases_next_hearing_unset` (`id`) WHERE `next_hearing_set_at IS NULL`. The refresh writes only these six columns (not `updated_by`). The FKs to `next_dates` are RESTRICT (`next_dates` rows are never deleted). |
| `case_parties` | case_id, role (`petitioner` / `respondent` / `extra`), party_no, name, name_normalised, address, has_legal_heir, is_current | Unique (case_id, role, party_no). A dossier upsert never deletes: parties that disappear get `is_current = false`. |
| `case_advocates` | case_id, side, name_as_listed, advocate_id (→ advocates), bar_reg_no, counsel_code, is_current | `counsel_code` holds the standing-counsel token (e.g. `SC, EDU`) when present. |
| `case_hearings` | case_id, business_date, purpose, bench_text, next_date, business_text, source | Unique (case_id, business_date, purpose) over court rows; one `manual` row per (case_id, business_date). |
| `hearing_business_checks` | id (uuid v7 PK), case_id (→ cases RESTRICT, NOT NULL), business_date (date NOT NULL), found_by (`hearing_business_found_by` NOT NULL: `court_status` / `case_history`), state (`hearing_business_state` NOT NULL default `waiting`: `waiting` / `given` / `not_given`), asks (smallint NOT NULL default 0; answered asks), next_ask_on (date NULL; IST), last_asked_at (timestamptz NULL), last_answer (`hearing_business_answer` NULL: `given` / `empty` / `not_found` / `date_mismatch` / `input_refused`), response_id (→ napix_responses RESTRICT, NULL; the latest stored answer), given_at (timestamptz NULL), created_at, updated_at | Unique (case_id, business_date). CHECKs `ck_hearing_business_checks_waiting` (`(state = 'waiting') = (next_ask_on IS NOT NULL)`), `ck_hearing_business_checks_given` (`(state = 'given') = (given_at IS NOT NULL)`), `ck_hearing_business_checks_asks` (`asks BETWEEN 0 AND 10`). Partial index `ix_hearing_business_checks_due` (next_ask_on) WHERE state = 'waiting'; `ix_hearing_business_checks_response_id`. Trigger `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE; not on the §6 cascade list). Comment `class=transaction`. Written only by `services/hearing_business.py` (the 21:30 job registers, the queue handler records each ask); a (case, date) is asked at most four times, on days 1, 3, 7 and 14 after the hearing (IST), and never again once `given` (design `show-business-new-hearings`, row 221, migration 0051). System-written: no `created_by` / `updated_by`. |
| `case_acts` | case_id, act_name_as_listed, act_id (→ acts), national_act_code, section | Unique (case_id, act_name_as_listed, section). |
| `case_applications` | case_id, ia_number, party_name, status, filing_date, raw | `iafiling{}`; unique (case_id, ia_number). |
| `case_lower_courts` | case_id, level (`appellate` / `trial`), court_name, case_no_text, decision_date, raw | `lower_court_*` / `trial_lower_court_*`; unique (case_id, level). |
| `case_objections` | case_id, objection, scrutiny_date, compliance_by_date, receipt_date, raw | `objections{}`; unique (case_id, scrutiny_date). |
| `case_links` | from_case_id, to_case_id (nullable), to_case_no_text, to_cnr, kind (`main_matter` / `connected` / `ia_in` / `appeal_of` / `contempt_of` / `with`), source | Unique (from, to_case_no_text, kind). (data-load-console, migration 0014) `link_kind` + `court_duplicate` (two CNRs the court issued for one case number or filing number; one row from the newer case to the older, never merged); `link_source` + `dedupe`. |
| `case_snapshots` (derived) | id, case_id (→ cases RESTRICT), source (`cnr` / `current_status`), fetched_at, last_seen_at, payload_sha256 (sha256 of the case's block, `napix_store.payload_sha256`), response_id uuid NULL (→ napix_responses RESTRICT: the stored answer holding the block), payload_key varchar(40) NULL (the block's top-level key inside a Current Status answer, e.g. `cases12`; NULL when the block is the whole answer), payload jsonb NULL (the block itself, kept only when no stored answer holds it), created_at | Unique (case_id, payload_sha256), which also serves every lookup by case_id (`ix_case_snapshots_case_id` dropped by 0049). CHECKs `ck_case_snapshots_payload_home` (`payload IS NOT NULL OR response_id IS NOT NULL`) and `ck_case_snapshots_payload_key` (`payload_key IS NULL OR response_id IS NOT NULL`). The block is `COALESCE(payload, CASE WHEN payload_key IS NULL THEN r.payload ELSE r.payload -> payload_key END)` and hashes to `payload_sha256` (`cases.snapshot_block`). No index on response_id: answers are never deleted, and reads go from snapshot to answer by primary key. Written only by `services/cases.py::_snapshot` and `aslms ops storage-tidy` (design storage-tidy-up). Diffing successive snapshots produces status and next-date change events. |

> `cases.search_vector` (tsvector) is derived. As built, migration 0005 (adds only this function and two indexes, no table or column): `aslms_case_search_vector(case_id)` (SQL
> function, config `simple`) builds it from the current party names, the party summaries and the cause-list
> party texts (weight A), the current advocates, counsel codes and cause-list advocate texts (weight B) and the
> CNR, case number, filing number and `ref_no` (weight C). It is refreshed by
> `services/cases.py::refresh_search_vector` after every dossier apply, cause-list apply and court-search store;
> never written by hand. GIN index `ix_cases_search_vector_gin`; expression index `ix_cases_case_no_compact` on
> the upper-cased case number without white space.

> Reporting indexes (reports-dashboards, migration 0012, no table or column): partial index
> `ix_cases_disposal_date` (disposal_date) WHERE disposal_date IS NOT NULL; index
> `ix_case_hearings_business_date` (business_date). Dashboards and reports (`services/dashboard.py`,
> `services/reports.py`) only read; they store nothing. Export files are streamed, never kept in `documents`.

> (department-discovery, migration 0017) A case first created by a discovery search has `first_seen_source =
> discovery` and is numbered on the court like every case (design `case-ref-court-prefix`, decision 4).
> `recommendations.origin` gains `discovery`.

> As built from show-business-new-hearings-advisories (row 345, no migration): a `waiting` check ends `not_given` at
> the 21:30 job once the run's IST date is later than `business_date` + 14, whatever its case's state (`asks` and
> `last_answer` kept; its open `fetch_show_business` failure resolved). `last_answer` `input_refused` only for the
> input-refusal statuses (603 to 608, 619, 620, 623) or a request ASLMS refused before the call; any other status
> other than 628 reads as `empty` and takes the next step. An ended check is never written again, so `updated_at` is
> its end time. Checks of merged cases or of courts without a NAPIX family are left out of every count. The case row
> lock is taken by the Show Business write and by the full record before they read a case's hearing rows.

> As built from show-business-row-fixes (row 356, migration 0054): `case_hearings` (class transaction; PK `id` uuid
> v7; `case_id` → cases RESTRICT; `created_at`, `updated_at`; system-written and officer-written through
> `case_entry`, no `created_by` / `updated_by`) is unique on (case_id, business_date, purpose) over court rows only,
> by the partial unique index `ix_case_hearings_court_key` WHERE source <> 'manual', and on (case_id, business_date)
> for officers' rows, by `ix_case_hearings_manual_date` WHERE source = 'manual'; the constraint
> `uq_case_hearings_case_id_business_date_purpose` is dropped. A full record (`cases._sync_hearings`) and a Show
> Business answer (`cases.apply_show_business`) read and write court rows only: an officer's `manual` row (Update
> After Hearing) is never changed after it is written, and the court's hearing of the same date and purpose is its
> own `dossier` row beside it. A Show Business row is adopted by the first full-record item of its date and takes
> that item's purpose. A Show Business ask reads a status the same whether it came on HTTP 200 or on another HTTP
> answer: 600 and 628 not found, the input-refusal statuses at once, 629, 626, 627 and 631 a fault, any other status
> one empty answer. Grants unchanged (no DELETE; not on the §6 cascade list).

## Group 4 — Cause lists
| Table | Columns | Notes |
|---|---|---|
| `causelists` | court_id, list_date, bench_id (NAPIX), napix_causelist_id, list_type (`daily` / `supplementary` / `lawazima` / `vacation` / `other`), label, source (`napix` / `ghc_website` / `local_dir`), document_id (stored PDF), fetch_status, parse_status, entry_count, fetched_at, error, raw | Unique (court_id, list_date, bench_id, napix_causelist_id, source, list_type, version) NULLS NOT DISTINCT, as built by migration 0023 (it was six columns without `version`); see the note below. |
| `causelist_entries` | causelist_id, sr_no, court_no, cnr (nullable), case_id (nullable until resolved), case_no_text, petitioner_text, respondent_text, pet_advocate_text, res_advocate_text, counsel_codes text[], with_text, remarks, source (`napix_details` / `pdf_parse`), resolution_status, raw | Unique (causelist_id, source, sr_no). Immutable once written, except `case_id`, which is filled on resolution and re-pointed when a provisional case is merged into the row holding its CNR (design `data-load-console`, decision 14). |
| `causelist_reconciliations` (derived) | causelist_id (CASCADE), cnr, in_napix, in_pdf, mismatch_fields jsonb | Feeds the data-collection-health report. |

> **`causelists`** (transaction; court-data-freshness, migration 0023) gains the following columns:
> - `version smallint NOT NULL DEFAULT 1`;
> - `supersedes_id uuid NULL` (→ causelists **RESTRICT**): the version this row replaces;
> - `superseded_at timestamptz NULL`: set when a later version replaces this row;
> - `last_checked_at timestamptz NULL`: the latest evening recheck that found the list unchanged or replaced it;
> - `entries_sha256 varchar(64) NULL`: the fingerprint of the row's entries, written at every parse.
>
> As built (migration 0023), the six-column unique constraint `uq_causelists_court_id_list_date_bench_id_napix_causeli_7741`
> is replaced by the seven-column **unique (court_id, list_date, bench_id, napix_causelist_id, source, list_type,
> version) NULLS NOT DISTINCT**, named `uq_causelists_court_id_list_date_bench_id_napix_causeli_5f67` (the naming
> convention truncates it with a hash, as 0001's was). Existing rows become version 1 and current. A partial unique index `ix_causelists_current` on the six identity columns
> NULLS NOT DISTINCT WHERE `superseded_at IS NULL` allows one current version per list. A partial unique index
> `ix_causelists_supersedes` (supersedes_id) WHERE `supersedes_id IS NOT NULL` means a version is replaced at most once.
>
> CHECKs:
> - `ck_causelists_version`: `(version = 1) = (supersedes_id IS NULL)`;
> - `ck_causelists_not_self`: `supersedes_id IS NULL OR supersedes_id <> id`.
>
> **How a re-issue is written** (`services/causelists.py`, one transaction): it sets the current row's `superseded_at`,
> then inserts the new row with `version + 1`, `supersedes_id`, its own document and its own entries. Nothing else on
> the old row and nothing on its entries changes; neither is deleted. Every reader filters `superseded_at IS NULL`,
> except the named exceptions of design `court-data-freshness`, decision 12. `aslms_app` grants are unchanged
> (SELECT / INSERT / UPDATE). `audit_log` is not written: system writes of court data are recorded by events.

> The downgrade of 0023 refuses while any list has a version above 1 or a `causelist_recheck` queue row is pending or
> running; PostgreSQL cannot drop an enum value, so `causelist_recheck` stays.

> **`causelist_entries`**: unchanged and still immutable. An entry belongs to exactly one version of its list.

> **`ref_event_type`** gains `listing_changed` (label "Listing changed", timeline label "Cause list corrected",
> `is_tracking_card` true, `sort_order` 380, active), inserted by migration 0023 with `ON CONFLICT (code) DO NOTHING` and by `aslms seed`.
> Payload `{list_date, bench_id, causelist_id, version_from, version_to, change: added | removed | moved, before,
> after}`; dedupe `listing_changed:<new list id>:<case id>`.

> **`cases`** (court-data-freshness): no new column. `closed_at` is cleared when a dossier shows a disposed case pending
> again (restoration), and that change emits `status_changed`.

## Group 5 — Ownership and matching (recommend and claim)
As built by `recommend-and-claim` (migration 0004). Index names carry the `ix_` prefix with an explicit suffix
because the convention's generated name (`ix_<table>_<column>`) is already used by the plain indexes.

| Table | Columns | Notes |
|---|---|---|
| `scoring_settings` (master, versioned) | id, version integer (unique), weight_counsel_code, weight_name_pattern, weight_watchlist, weight_linked_case, weight_keyword numeric(4,3) (each > 0 and ≤ 1, CHECK `ck_scoring_settings_weights`), weight_counsel_code_partial numeric(4,3) NULL (NULL only on versions written before migration 0027; CHECK `ck_scoring_settings_partial`: NULL or > 0 and ≤ 1; CHECK `ck_scoring_settings_partial_current`: NOT is_current OR weight_counsel_code_partial IS NOT NULL), weight_named_in_title numeric(4,3) NULL (design `state-insights`, decision 38, migration 0040: NULL only on versions written before migration 0040; CHECK `ck_scoring_settings_named`: NULL or > 0 and ≤ 1; CHECK `ck_scoring_settings_named_current`: NOT is_current OR weight_named_in_title IS NOT NULL), threshold_strong, threshold_possible numeric(4,3) (CHECK `ck_scoring_settings_thresholds`: 0 < possible < strong ≤ 1), reason text, is_current boolean default false, valid_from timestamptz default now(), valid_to timestamptz (CHECK `ck_scoring_settings_current`: is_current = (valid_to IS NULL)), created_at, updated_at, created_by, updated_by (→ users SET NULL) | Partial unique `ix_scoring_settings_current` (is_current) WHERE is_current. A save inserts a new version and closes the previous one; never updated in place for values, never deleted. The service also requires threshold_possible ≤ weight_counsel_code_partial < threshold_strong and weight_counsel_code_partial < weight_counsel_code (design `partial-code-match`, decision 12), and threshold_possible ≤ weight_named_in_title < threshold_strong (design `state-insights`, decision 37). Version 1 (0.950, partial 0.600, 0.800, 0.750, 0.700, 0.400; 0.850, 0.500; "Plan §4.2 defaults") is inserted by `aslms seed`; an empty table means the same defaults as version 0. Migration 0027 adds the next version to a database that already has one (the partial weight 0.600 and the other values copied). Migration 0040 does the same for the cause-title weight (0.600, or the thresholds' midpoint when 0.600 falls outside the possible band), with one `scoring_settings.update` audit row and one `config_changed` event; `aslms seed` on an empty table inserts version 1 with all seven weights (cause title 0.600). |
| `counsel_codes` (master) | code (unique, stored normalised, e.g. `SC, EDU`), office_id (→ offices RESTRICT, any office; its Department-tier ancestor receives the score), weight numeric(4,3) NULL (NULL = the kind's setting; a value is an override set by `admin.scoring` holders; CHECK `ck_counsel_codes_weight`), is_generic_state (mapped to `GOA`, scores nothing), notes, is_active, deactivated_at, created_by, updated_by | Deactivated, never deleted; its scores stay until the next rescore. `weight` overrides exact matches only; a partial match always uses the global `weight_counsel_code_partial` (design `partial-code-match`, decision 10). An active generic code with a single part also counts as a generic part for partial matching (decision 5). |
| `office_name_patterns` (master) | office_id, pattern (exact/prefix stored normalised; regex validated by the service), kind (`exact` / `prefix` / `regex`), weight NULL (same meaning, CHECK `ck_office_name_patterns_weight`), discover boolean NOT NULL default false (department-discovery, migration 0017), is_active, deactivated_at, created_by, updated_by | Unique (office_id, pattern, kind). `discover`: the pattern's text is run through NAPIX Search by Party Name (design `department-discovery`). CHECK `ck_office_name_patterns_discover` (`kind <> 'regex' OR NOT discover`). The service sets it on create to whether the text is discoverable (3–200 characters of `[A-Z0-9 .,'&()/-]`, kind `exact` / `prefix`) unless the caller chooses; changing it is audited in the rule's `name_pattern.*` row. The migration sets it true on existing non-regex rows whose text is discoverable. |
| `office_keywords` (master) | office_id, keyword (stored normalised: upper case, dots as spaces, whitespace collapsed), weight NULL (same meaning, CHECK `ck_office_keywords_weight`), discover boolean NOT NULL default false (department-discovery, migration 0017), is_active, deactivated_at, created_by, updated_by | Unique (office_id, keyword). `discover` has the same meaning and rules as on `office_name_patterns` (keywords have no kind); audited in the rule's `keyword.*` row. The migration sets it true on existing rows whose text is discoverable. |
| `discovery_terms` (derived) | id (uuid v7 PK), term varchar(200) NOT NULL UNIQUE (the normalised rule text sent as `litigant_name`; CHECK `ck_discovery_terms_term`: `term ~ '^[A-Z0-9 .,''&()/-]{3,200}$'`), full_sweep_queued_at timestamptz NULL (when the term's first sweep was queued), recent_sweep_queued_at timestamptz NULL (when the latest weekly or manual sweep was queued), last_searched_at timestamptz NULL (the latest completed search of any year), searches_done integer NOT NULL default 0, cases_found integer NOT NULL default 0 (distinct cases in `discovery_hits`), created_at, updated_at (trigger `set_updated_at`) | One row per distinct discoverable text of any department; created by `services/discovery.py` when a rule makes the text active (or a user asks for older years of it), never deleted. Its departments and its active state are derived live from the active discoverable rules (office and Department-tier ancestor active), never stored. No FK to the rules (several rules of several offices share one term). Automatic sweeps cover registration years `DISCOVERY_FROM_YEAR` (2025) to the current year; older years only on a user's request (owner, 14 Oct 2026). `aslms_app` SELECT / INSERT / UPDATE (design `department-discovery`, migration 0017). |
| `discovery_hits` (derived) | id (uuid v7 PK), term_id (→ discovery_terms RESTRICT), case_id (→ cases RESTRICT), reg_year integer NOT NULL (the year searched), first_found_at timestamptz NOT NULL default now(), last_found_at timestamptz NOT NULL default now(), created_at, updated_at (trigger `set_updated_at`) | Unique (term_id, case_id); index `ix_discovery_hits_case_id` (case_id). One row per case a term's search returned; `last_found_at` bumped on every later return. Written only by the `party_search` handler. Never deleted (not on the DB_STANDARD §6 cascade list); `aslms_app` SELECT / INSERT / UPDATE. Read by the pool filter `found_for` and the Court search screen. |
| `office_watchlist` (master) | office_id, cnr (16-character CNR checked by the service), case_id (→ cases RESTRICT, filled when the case is held), reason, weight NULL (same meaning, CHECK `ck_office_watchlist_weight`), is_active, deactivated_at, actor snapshot | Unique (office_id, cnr). |
| `case_office_scores` (derived) | case_id (CASCADE; recomputed), office_id (a Department-tier office), score numeric(4,3), signals jsonb, computed_at, engine_version (`"<engine>.<scoring_settings version>"`, `2.<version>` from migration 0027, `3.<version>` from migration 0040 (`3.1` on a fresh seed)) | Unique (case_id, office_id). Only rows with score > 0; rows that drop to 0 are deleted. `signals` is an array of `{kind, rule_id, rule_office_code, weight, matched, where, ref}` (kind ∈ `counsel_code`, `counsel_code_partial`, `keyword`, `name_pattern`, `linked_case`, `watchlist`, `named_in_title`; `where` ∈ `causelist_entry`, `case_advocates`, `case_parties`, `case_summary`, `case_links`, `watchlist`, `insight_case_facts`), plus `{kind: "suggested_unit", office_code}` when the strongest rule sat below the department; a `counsel_code_partial` signal also carries `printed` (the printed code, normalised), `relation` (`contained` / `contains` / `same_parts`) and `reason` (the sentence shown in Case Claim), and `matched` is the department's code; a `named_in_title` signal (design `state-insights`, decision 36; engine version 3) is read from `insight_case_facts` (the departments named and each phrase's position, never a map), one per department, and is withheld when every phrase naming the department comes from respondent evidence a keyword or name pattern of that department already scored (design `cause-title-signal-review-advisories`, decisions 1 and 2), and carries `phrase` (the department phrase read, normalised; also `matched`), `source` (`cause_title` or `party`), `order_date` (the date of the order whose cause title was read, when `source` is `cause_title`) and `reason` (the sentence shown in Case Claim), with `where` = `insight_case_facts` and `ref` = `{order_id, order_date}` or `{role: "respondent"}`. |
| `recommendations` | case_id, office_id (always a Department-tier office), score (CHECK `ck_recommendations_score_range`: 0..1), band (`high` / `medium`), status (`recommended` / `claimed` / `dismissed` / `suggested_elsewhere` / `expired` / `claimed_elsewhere`), origin, suggested_office_id, acted_at, reason, actor snapshot | Partial unique `ix_recommendations_active` (case_id, office_id) WHERE status = 'recommended' (unchanged). Engine rows carry the system actor (`actor_name = 'matching'`), suggestion rows the suggesting user. `expired` is set by the engine when an engine score drops below the current `threshold_possible` or the case is merged; `claimed_elsewhere` when another department claims the case. (ownership-refinements, migration 0021) `claimed_elsewhere` is set on every other department's open recommendation when a department claims the case as primary owner, with `acted_at` and `reason = "claimed by <DEPT>"`; it is also set once, by `aslms close-claimed-recommendations`, on cases claimed before 21 Oct 2026. The actor snapshot keeps the row's creator; the claimer is recorded in the claim's `ownership.claim` audit row (`closed_recommendations`). The engine never re-opens a `claimed_elsewhere` row and never recommends a case that has ever had a primary owner (design `ownership-refinements`, decisions 9 and 13); the only open recommendations on a claimed case are human suggestions made after the claim. The unclaimed pool is "cases that have never had a primary owner". |
| `case_ownership` | case_id, office_id (a Department-tier office), role (`primary` / `watcher`), officer_user_id, unit_office_id (an office strictly inside office_id), allotted_at, allotted_by_user_id (→ users SET NULL), claimed_at, status (`active` / `transferred` / `released`), released_at, release_reason, actor snapshot | Partial unique `ix_case_ownership_active_primary` (case_id) WHERE status = 'active' AND role = 'primary'; `ix_case_ownership_active_office` (case_id, office_id) WHERE status = 'active'. CHECK `ck_case_ownership_release_watcher` (status <> 'released' OR role = 'watcher'): a primary row is never released; a claimed case never returns to the pool and leaves a department only by an accepted transfer. Written only by an explicit claim, transfer or take-over. |
| `ownership_transfers` | ref_no (unique, `ASLMS/<from office>/TRF/<yyyy>/<n>`), case_id, from_office_id, to_office_id, status (`requested` / `accepted` / `declined` / `withdrawn`), reason, stay_as_watcher boolean default false, decision_note, decided_by_user_id, decided_at, withdrawn_at, actor snapshot | Partial unique `ix_ownership_transfers_open` (case_id) WHERE status = 'requested'. The inbox "Transfers" tab. |

`custody` / `custody_history` (Phase 2 tables) are first written by `recommend-and-claim`, for primary-ownership
moves only; `custody_history.reason` codes `claimed`, `allotted`, `taken_over`, `transferred`; `custody-workflow`
adds `sent`, `recalled` and (with `user-memberships`) `reassigned_on_exit`.

## Group 6 — Documents and orders
| Table | Columns | Notes |
|---|---|---|
| `documents` (transaction) | ref_no (unique; allocated for `upload` and `attachment` rows on the uploader's office, `ASLMS/<office>/DOC/<yyyy>/<n>`), sha256 (indexed, **not** unique), storage_key, mime, size_bytes, original_filename, kind (`causelist` / `order` / `upload` / `attachment` / `admin`), doc_type (→ `ref_doc_type`), doc_group (`court_record` / `court_filing` / `internal`), case_id (→ cases RESTRICT), doc_date, description, visibility (`case_scope` / `counsel_shared` / `private_to_office`), office_id (→ offices RESTRICT; the uploader's office), virus_scan_status, scanned_at, text_status (`pending` / `extracted` / `failed` / `none`), text_extracted_at, page_count, sourcetrace_status, sourcetrace_ref, archived_at, archive_reason, actor snapshot, created_at, updated_at | Partial unique `ix_documents_system_sha` (kind, sha256) WHERE kind IN ('causelist','order'); partial unique `ix_documents_upload_dedupe` (case_id, office_id, sha256) WHERE kind = 'upload' AND archived_at IS NULL; one stored file may back several rows (the store is content-addressed). CHECKs: `ck_documents_internal_not_sent` (internal → `sourcetrace_status = not_applicable`), `ck_documents_user_file` (uploads and attachments carry ref_no, office_id, doc_date, scan `clean`, never `court_record`), `ck_documents_upload_case`, `ck_documents_archive_reason`; (user-memberships, migration 0008) `ck_documents_user_file` covers `upload`, `attachment`, `admin`, and `ck_documents_admin_file` (kind <> 'admin' OR (case_id IS NULL AND doc_group = 'internal' AND visibility = 'private_to_office')): an `admin` document belongs to an admin ticket or membership (link tables), never to a case. Uploads are stored only after a clean virus scan (design `documents-uploads`); system PDFs are `skipped`. Only `court_record` and `court_filing` may ever be sent to SourceTrace, and a `private_to_office` filing is not sent. Retired with `archived_at` + `archive_reason`, never deleted; visibility may change (audited), content never. (sourcetrace-connector, migration 0011) `sourcetrace_attempts` (integer NOT NULL default 0; attempts since the document last became `pending`), `sourcetrace_next_at` (timestamptz NULL; not claimed before this), `sourcetrace_ingested_at` (timestamptz NULL). CHECKs `ck_documents_sourcetrace_kind` (`sourcetrace_status = 'not_applicable' OR kind IN ('order', 'upload')`), `ck_documents_private_not_sent` (`visibility <> 'private_to_office' OR sourcetrace_status = 'not_applicable'`), `ck_documents_sourcetrace_ingested` (`sourcetrace_status <> 'ingested' OR (sourcetrace_ref IS NOT NULL AND sourcetrace_ingested_at IS NOT NULL)`). Partial index `ix_documents_sourcetrace_due` (`sourcetrace_next_at`) WHERE `sourcetrace_status = 'pending'`. `sourcetrace_status`, `sourcetrace_ref`, `sourcetrace_attempts`, `sourcetrace_next_at` and `sourcetrace_ingested_at` are written only by `services/sourcetrace_ingest.py`, except the transitions of `services/documents.py` (upload, visibility change, archive: design `sourcetrace-connector` decisions 9–10). `sourcetrace_ref` is SourceTrace's reference stored verbatim (≤ 200). |
| `document_text` (transaction) | document_id (PK, CASCADE), page_count, full_text, search_vector (tsvector, `to_tsvector('english', left(full_text, 500000))`, GIN `ix_document_text_search_vector_gin`), created_at, updated_at | Written only by the text-extraction job. |
| `orders` | case_id, order_no (NAPIX), order_date, kind (`interim` / `final` / `judgment`), is_reportable, document_id, download_status, download_attempts, last_error, raw | Unique (case_id, order_no, order_date). |
| `order_sections` (derived) | id (uuid v7 PK), order_id (→ orders RESTRICT, NOT NULL), document_id (→ documents RESTRICT, NOT NULL; the order's PDF at parse), pdf_sha256 (varchar 64 NOT NULL; `documents.sha256` at parse), text_sha256 (varchar 64 NOT NULL; SHA-256 of the exact `document_text.full_text` read), text_chars (integer NOT NULL), parser_version (smallint NOT NULL), layout (`order_layout` NOT NULL), form (`order_kind` NOT NULL; the parser's reading, never written to `orders.kind`), heading (varchar 80 NULL; as printed, whitespace collapsed), oral (boolean NOT NULL default false), cav (boolean NOT NULL default false), printed_cnr (varchar 16 NULL), printed_case_no (varchar 80 NULL), printed_date (date NULL), printed_reserved_on (date NULL), printed_pronounced_on (date NULL), neutral_citation (varchar 40 NULL; as printed), author (varchar 200 NULL; as printed), registrar (boolean NOT NULL), procedural (boolean NOT NULL), outcome (`order_outcome` NULL), spans (jsonb NOT NULL; `{name: [start, end]}` for `header`, `cnr`, `case_no`, `cause_title`, `advocates`, `coram`, `judgment_dates`, `heading`, `date`, `author`, `body`, `signoff`, each present only when found), linked_cases (jsonb NOT NULL default `[]`; `[{case_no (as printed, ≤ 80), src: [start, end] of the block, title: [start, end] or null}]`), body_text (text NOT NULL; the cleaned body, paragraphs separated by a blank line, may be empty only with `empty_body`), body_sha256 (varchar 64 NOT NULL; of `body_text` with whitespace collapsed and trimmed), paragraphs (jsonb NOT NULL; `[{i, label, page, page_to, src: [s, e], txt: [s, e], part}]`), parts (jsonb NOT NULL; `[{part, first, last, page, src: [s, e], txt: [s, e]}]`, part ∈ `body`, `opening`, `facts`, `petitioner_submissions`, `respondent_submissions`, `issues`, `reasoning`, `conclusion`), facts (jsonb NOT NULL; `{outcome: {value, text, page, src, txt} or null, directions: [{kind, text, addressee, period, due_on, page, src, txt}], acts: [{act, act_key, provisions, kind, count, page, src, txt}], judgments: [{citation, reporter, year, case_name, count, page, src, txt}]}`), flags (`order_section_flag[]` NOT NULL default `{}`), replaced_at (timestamptz NULL), replaced_by_id (→ order_sections RESTRICT, NULL), replace_reason (`order_section_replace_reason` NULL), created_at, updated_at | One current row per order: partial unique `ix_order_sections_current` (order_id) WHERE replaced_at IS NULL. Indexes `ix_order_sections_order_created` (order_id, created_at) for the history, `ix_order_sections_document_id`, `ix_order_sections_replaced_by_id`, partial `ix_order_sections_body_sha256` (body_sha256) WHERE replaced_at IS NULL. CHECKs: `ck_order_sections_replaced` (`(replaced_at IS NULL) = (replace_reason IS NULL)`); `ck_order_sections_successor` (`(replaced_by_id IS NULL OR replaced_at IS NOT NULL) AND (replace_reason IS NULL OR replace_reason = 'text_gone' OR replaced_by_id IS NOT NULL)`); `ck_order_sections_whole` (`layout = 'template' OR 'off_template' = ANY(flags)`); `ck_order_sections_registrar` (`NOT registrar OR procedural`); `ck_order_sections_outcome` (`outcome IS NULL OR form <> 'interim'`). Trigger `order_sections_replace_once` (function `aslms_order_section_replace_once`, the 0035 pattern): every column except `replaced_at`, `replaced_by_id`, `replace_reason` and `updated_at` is fixed, and those three change once, from NULL; plus `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE; not on the §6 cascade list). Comment `class=derived`. Written only by `services/order_sections.py`, from the stored text of court orders, by the rules of `services/order_parse.py` (no AI, no network). All offsets are 0-based code-point offsets into `document_text.full_text` (`src`) or `body_text` (`txt`), end exclusive: `substr(full_text, s + 1, e - s)`. A reader of `src` spans first checks that the SHA-256 of the `document_text.full_text` it reads equals the row's `text_sha256` and treats a mismatch as no reading (`order_sections.src_text`; design `order-sections-review-advisories`, decision 11). A changed text is found by that hash in the job's daily full check, not by timestamps (decision 8). Pages are PDF pages (1-based). Mismatches with `orders` and `cases` are not stored: they are computed when read (design `order-sections`, decision 5). Parties, advocates and coram are not copied: only their spans. Re-buildable and never deleted; a new reading replaces the old row, which stays (design `order-sections`, decisions 4 and 18). Size on the dev data, measured 17 Nov 2026 after the version 2 backfill: 672 MB for 269,999 rows (heap 470 MB, TOAST 136 MB, indexes 66 MB). |
| `research_chunks` (derived) | id (uuid v7 PK), kind (`research_chunk_kind` NOT NULL), body_sha256 (varchar 64 NULL; `order_body`: the readings' `body_sha256`), form (`order_kind` NULL; `order_body`), parser_version (smallint NULL; `order_body`), chunker_version (smallint NOT NULL), seq (smallint NOT NULL; 0-based within the set; 0 for a sheet), first_reading_id (→ order_sections RESTRICT, NULL; `order_body`: the reading the set was cut from), case_id (→ cases RESTRICT, NULL; `case_sheet`), part (varchar 30 NULL; row 250's part name), para_first (smallint NULL), para_last (smallint NULL), txt_start (integer NULL), txt_end (integer NULL; offsets in `body_text`, 0-based, end exclusive), split (boolean NOT NULL default false), context_line (varchar 200 NOT NULL; the embedded context line, decision 10), text (text NOT NULL; `order_body`: exactly `body_text[txt_start:txt_end]` of every reading with the key; `case_sheet`: the sheet), sheet_sha256 (varchar 64 NULL; `case_sheet`: of `text`), embed_sha256 (varchar 64 NOT NULL; SHA-256 of the exact embedding input: profile document prefix, context line, newline, text; the profile is fixed per model key, see `research_embeddings`), chars (integer NOT NULL), search_vector (tsvector, `GENERATED ALWAYS AS (to_tsvector('english', text)) STORED`), retired_at (timestamptz NULL), retire_reason (`research_retire_reason` NULL), created_at, updated_at | CHECK `ck_research_chunks_shape`: `order_body` ⇔ body_sha256, form, parser_version, first_reading_id, part, para_first, para_last, txt_start, txt_end NOT NULL and case_id, sheet_sha256 NULL; `case_sheet` ⇔ case_id and sheet_sha256 NOT NULL and the order columns NULL. CHECK `ck_research_chunks_retired` (`(retired_at IS NULL) = (retire_reason IS NULL)`); CHECK `ck_research_chunks_span` (`txt_start IS NULL OR (0 <= txt_start AND txt_start < txt_end)`). Partial unique `ix_research_chunks_set_current` (body_sha256, form, parser_version, chunker_version, seq) WHERE kind = 'order_body' AND retired_at IS NULL; partial unique `ix_research_chunks_sheet_current` (case_id) WHERE kind = 'case_sheet' AND retired_at IS NULL. Indexes: partial `ix_research_chunks_key` (body_sha256, form, parser_version) WHERE retired_at IS NULL; partial `ix_research_chunks_embed_sha256` (embed_sha256) WHERE retired_at IS NULL; partial GIN `ix_research_chunks_search_vector_gin` (search_vector) WHERE retired_at IS NULL; `ix_research_chunks_first_reading_id`; partial `ix_research_chunks_case_id` (case_id) WHERE case_id IS NOT NULL. Trigger `research_chunks_retire_once` (function `aslms_research_retire_once`, the 0035 pattern): every column except `retired_at`, `retire_reason` and `updated_at` is fixed, and those two change once, from NULL; plus `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE; not on the §6 cascade list). Comment `class=derived`. Written only by `services/research_index.py` from current `order_sections` readings and court-public case fields (design `research-index`, decisions 2, 9 and 11); re-buildable; never deleted. The chunk set of a key is cut once; every current reading with the same (body_sha256, form, parser_version) shares it; pages and `src` offsets are read from each reading's own `paragraphs` when cited (decision 13). Estimated size about 0.9 GB for about 421,000 current rows. |
| `research_embeddings` (derived) | id (uuid v7 PK), input_sha256 (varchar 64 NOT NULL; equals `research_chunks.embed_sha256` of every chunk it serves), first_chunk_id (→ research_chunks RESTRICT, NOT NULL), model (varchar 160 NOT NULL; Ollama's full name with tag, `embeddinggemma:300m` today), model_digest (varchar 80 NOT NULL; as `/api/tags` gives it), model_key (varchar 180 NOT NULL; `<model>@<first 12 hex digits of the digest>`), profile (varchar 40 NOT NULL; the `EMBED_PROFILES` entry, which fixes the prefixes), dims (smallint NOT NULL), embedding (halfvec NOT NULL), retired_at (timestamptz NULL), retire_reason (`research_retire_reason` NULL), created_at, updated_at | CHECK `ck_research_embeddings_dims` (`dims BETWEEN 64 AND 4000 AND vector_dims(embedding) = dims`); CHECK `ck_research_embeddings_retired` (`(retired_at IS NULL) = (retire_reason IS NULL)`). Partial unique `ix_research_embeddings_current` (input_sha256, model_key) WHERE retired_at IS NULL. Indexes: `ix_research_embeddings_first_chunk_id`; partial `ix_research_embeddings_model_key` (model_key) WHERE retired_at IS NULL; HNSW `ix_research_embeddings_hnsw_768` USING hnsw ((embedding::halfvec(768)) halfvec_cosine_ops) WITH (m = 16, ef_construction = 64) WHERE dims = 768 AND retired_at IS NULL (768 is the dimension of `embeddinggemma:300m`, the model chosen by the test; decision 5). Trigger `research_embeddings_retire_once` (the same function) plus `set_updated_at`. Grants as `research_chunks`. Comment `class=derived`. Written only by `services/research_embed.py` with vectors from the local Ollama model (`integration/ollama/`, `POST /api/embed`, `truncate: false`); never from notes, remarks, internal documents or drafts. Joined to chunks by `input_sha256` = `embed_sha256` with no foreign key (DB_STANDARD §13); `first_chunk_id` keeps the chain. Retired (`chunk_retired`) when no current chunk has its hash, and (`model_changed`) by `aslms research-index rebuild --embeddings`; never deleted. Estimated size about 0.7 GB of heap plus about 0.8 to 0.9 GB of index for about 420,000 vectors at 768 dimensions. |
| `research_case_vectors` (derived) | id (uuid v7 PK), case_id (→ cases RESTRICT, NOT NULL), model_key (varchar 180 NOT NULL; the live key of `research_embeddings` the inputs were read under), dims (smallint NOT NULL), embedding (halfvec NOT NULL; `l2_normalize(sheet + l2_normalize(avg(order vectors)))`, design `similar-and-summaries` decision 4), recipe_version (smallint NOT NULL; `CASE_VECTOR_RECIPE`), sheet_embedding_id (→ research_embeddings RESTRICT, NULL; the case sheet's vector used), order_vectors (integer NOT NULL; distinct substantive-order vectors averaged, 0 when the sheet alone), inputs_sha256 (varchar 64 NOT NULL; SHA-256 of the sorted input vector ids and the recipe version), computed_at (timestamptz NOT NULL), retired_at (timestamptz NULL), retire_reason (`research_retire_reason` NULL: `model_changed`, `case_merged`, `rebuilt`), created_at, updated_at | CHECK `ck_research_case_vectors_dims` (`dims BETWEEN 64 AND 4000 AND vector_dims(embedding) = dims`); CHECK `ck_research_case_vectors_inputs` (`sheet_embedding_id IS NOT NULL OR order_vectors > 0`); CHECK `ck_research_case_vectors_retired` (`(retired_at IS NULL) = (retire_reason IS NULL)`). Partial unique `ix_research_case_vectors_current` (case_id, model_key) WHERE retired_at IS NULL. Indexes: `ix_research_case_vectors_case_id`; partial `ix_research_case_vectors_model_key` (model_key) WHERE retired_at IS NULL; HNSW `ix_research_case_vectors_hnsw_768` USING hnsw ((embedding::halfvec(768)) halfvec_cosine_ops) WITH (m = 16, ef_construction = 64) WHERE dims = 768 AND retired_at IS NULL. Trigger `research_case_vectors_guard` (function `aslms_case_vector_guard`): case_id, model_key and dims fixed; the vector and its input columns change only while not retired; retired once; plus `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE). Comment `class=derived`. Written only by `services/case_vectors.py` in SQL from current `research_embeddings` vectors (no model call; DB_STANDARD §13 as amended in v1.5: kept current in place while its key is live, retired never deleted). Court information only. About 85,000 current rows, about 140 MB of heap and about 150 MB of index. |
| `ai_requests` (transaction) | id (uuid v7 PK), kind (`ai_request_kind` NOT NULL), case_id (→ cases RESTRICT, NOT NULL), order_id (→ orders RESTRICT, NULL; `order_summary` only), requested_by (→ users RESTRICT, NOT NULL; the person who opened or asked), state (`ai_request_state` NOT NULL default `waiting`), attempts (smallint NOT NULL default 0), not_before (timestamptz NOT NULL default now(); the retry back-off), last_error (varchar 40 NULL; a failure family), summary_id (→ case_summaries RESTRICT, NULL; the version that answered it), done_at (timestamptz NULL), created_at, updated_at | CHECK `ck_ai_requests_shape` (`(kind = 'order_summary') = (order_id IS NOT NULL)`); CHECK `ck_ai_requests_done` (`(state IN ('done', 'failed')) = (done_at IS NOT NULL)`). Partial unique `ix_ai_requests_open` (kind, case_id, COALESCE(order_id, '00000000-0000-0000-0000-000000000000'::uuid)) WHERE state IN ('waiting', 'running'): one open request per subject; a second person's request returns the open one. Indexes: partial `ix_ai_requests_waiting` (not_before, created_at) WHERE state = 'waiting'; `ix_ai_requests_case_id`; `ix_ai_requests_requested_by_created` (requested_by, created_at) for the hourly limit; partial `ix_ai_requests_summary_id` WHERE summary_id IS NOT NULL. Trigger `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE). Comment `class=transaction`. Written by `services/summaries.py` (a person's request, audited `summary.requested`) and `services/ai_writer.py` (state); never deleted. Row 253 may add a kind by its own migration. |
| `case_summaries` (derived; AI output, versioned, never deleted) | id (uuid v7 PK), subject (`summary_subject` NOT NULL), case_id (→ cases RESTRICT, NOT NULL), order_id (→ orders RESTRICT, NULL; `order`), reading_id (→ order_sections RESTRICT, NULL; `order`: the reading summarised), version (integer NOT NULL; 1, 2, … per subject), outcome (`summary_outcome` NOT NULL), sections (jsonb NOT NULL default '[]'; `[{key, items: [{text, labels: ["S2", …], refs: [{label, page, src: [start, end], exact}]}]}]`, the checked text only), text (text NULL; the kept sentences in part order with their `[Sn]` markers, one per line; NULL when withheld), removed_note (varchar 300 NULL), citations (jsonb NOT NULL; per label: `{label, kind: case_details or court_order, order_id, reading_id, document_id, order_date, form, part, paragraphs, page, page_to, src, pdf_sha256, text_sha256, parser_version, cited, quotes}`, the court-order fields equal to row 251's), sources (jsonb NOT NULL; `{details_sha256, orders: [{order_id, reading_id, text_sha256, pdf_sha256, given, left_out}], orders_total, orders_given, budget_chars}`; `orders[].left_out` is NULL when the order was given, else one of `procedural_left_out`, `did_not_fit`, `no_text`, `text_changed` or `not_read_yet` (an order that arrived within `SUMMARY_WAIT_HOURS` and whose text or reading is still coming; row 326). From `prompt_version` 2 the model's `response` holds each sentence as `{text, sources}`, and the `[Sn]` marks in `text` and `sections` are placed by ASLMS from that list (row 326, decision 8). From row 329, an item in `sections[].items[]` may carry `added: ["S8", …]`: the sources ASLMS added because they hold a quote, date, number, case number or name that the model's own cited sources lacked (at most two, never for an uncited sentence or an outcome word; `checks.supplemented` and `checks.sources_added` count them). A stored `orders[].left_out` of `not_read_yet` is answered as `no_text` once the order is no longer waiting (`ORDER_WAITING_SQL`) and still has no current reading; the stored row is not changed. From row 329 a summary is withheld when more than half of its sentences are removed, when no cited sentence remains, or (an order summary) when no sentence of its "decided" part remains (`checks.withheld` `no_decision`); its first sentence is removed like any other (owner, 20 Dec 2026; the Case Assistant keeps the first-sentence rule). From row 330 (prompt version 4), the length is counted on the kept sentences after the checks. When they are over the word limit by more than a quarter, a case summary leaves out history items (never the last; procedural orders first, then interim, then the rest, oldest first in each); `checks.shortened` counts them and `checks.words` holds the kept words. A reply still over is stored as a withheld version with `checks.withheld` `too_long` (it is no longer a `source_failures` row)), orders_sha256 (varchar 64 NOT NULL), details_sha256 (varchar 64 NULL; `case`), sources_sha256 (varchar 64 NOT NULL), model (varchar 160 NOT NULL), model_digest (varchar 80 NULL), prompt_version (smallint NOT NULL), checks_version (smallint NOT NULL), checks (jsonb NOT NULL; counts only, as row 251's `model_info.checks`), model_info (jsonb NOT NULL; options, token counts, durations, `yielded` count), response (jsonb NULL; the model's own reply, never shown), trigger (`summary_trigger` NOT NULL), request_id (→ ai_requests RESTRICT, NULL), superseded_at (timestamptz NULL), superseded_by_id (→ case_summaries RESTRICT, NULL), created_at, updated_at | CHECK `ck_case_summaries_shape` (`subject = 'case'` ⇔ order_id, reading_id NULL and details_sha256 NOT NULL; `subject = 'order'` ⇔ order_id and reading_id NOT NULL); CHECK `ck_case_summaries_outcome` (`(outcome = 'written') = (text IS NOT NULL)`); CHECK `ck_case_summaries_superseded` (`(superseded_at IS NULL) = (superseded_by_id IS NULL)`). Unique `uq_case_summaries_version` (subject, case_id, order_id, version) NULLS NOT DISTINCT; partial unique `ix_case_summaries_current` (subject, case_id, order_id) NULLS NOT DISTINCT WHERE superseded_at IS NULL. Indexes: `ix_case_summaries_case_id`; partial `ix_case_summaries_order_id` WHERE order_id IS NOT NULL; partial `ix_case_summaries_request_id` WHERE request_id IS NOT NULL; `ix_case_summaries_created_at` (data-health). Trigger `case_summaries_supersede_once` (function `aslms_summary_supersede_once`) plus `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE). Comment `class=derived`. Written only by `services/summaries.py` through the `ai-writer` service or `aslms summaries write`, from court information only (the stable court-public case fields and current `order_sections` bodies; never filings, notes, remarks, internal documents or drafts), every version audited `summary.written`. Never deleted; the migration's downgrade refuses when rows exist. About 5 KB a version. |
| `precedent_notes` (transaction) | id (uuid v7 PK), user_id (→ users RESTRICT, NOT NULL; the officer who asked, the only reader), issue (varchar 300 NOT NULL; the officer's words, whitespace collapsed), filters (jsonb NOT NULL default `{}`; row 251's filter shape `{forms, outcomes, against_state, cites, act, from, to}` as stored by `Filters.stored()`; `substantive_only` is implied and not stored), cases (smallint NOT NULL; the cap asked for), last_version (smallint NOT NULL default 1), last_activity_at (timestamptz NOT NULL default now()), created_at, updated_at | CHECKs `ck_precedent_notes_issue` (`char_length(issue) BETWEEN 3 AND 300`), `ck_precedent_notes_cases` (`cases BETWEEN 1 AND 50`; the setting's bound is enforced by the service), `ck_precedent_notes_version` (`last_version >= 1`). Index `ix_precedent_notes_user_activity` (user_id, last_activity_at DESC; also serves the foreign key). Trigger `precedent_notes_touch` (function `aslms_precedent_note_touch`): only `last_version`, `last_activity_at` and `updated_at` may change, `last_version` only upward; DELETE refused; plus `set_updated_at`. Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT / UPDATE to `aslms_app` (no DELETE; not on the §6 cascade list). Comment `class=transaction`. No `ref_no` (private, never quoted, like `assistant_conversations`); `user_id` is the creator, so no `created_by`. Written only by `services/precedent_notes.py` (design `precedent-notes`, migration 0048). Never holds notes, remarks, internal documents or drafts. |
| `precedent_note_versions` (transaction) | id (uuid v7 PK), note_id (→ precedent_notes RESTRICT, NOT NULL), version (smallint NOT NULL), state (`precedent_version_state` NOT NULL default `queued`: `queued`, `searching`, `writing`, `written`, `no_match`, `failed`), cases (smallint NOT NULL; the cap used), mode (varchar 20 NOT NULL; `ollama`), model (varchar 160 NULL; Ollama's full name, set when writing starts), model_digest (varchar 80 NULL), prompt_version (smallint NULL), checks_version (smallint NULL), embed_model_key (varchar 180 NULL; the search's live key, NULL for words only), retrieval (jsonb NULL; `{kind: hybrid / words_only, reason?, words, meaning, fused, stale_dropped, unindexed}`, counts only), candidates (jsonb NULL; up to 100 `{order_id, case_id, rank, score, match, chosen}`, ids and numbers only), orders_planned (smallint NULL), orders_done (smallint NOT NULL default 0), cut_short (boolean NOT NULL default false), stop_reason (varchar 30 NULL; `time_limit`, `wall_limit`, `interrupted`, `model_unavailable`), error_family (varchar 40 NULL), checks (jsonb NULL; the version's summed counts), queued_at (timestamptz NOT NULL default now()), started_at, heartbeat_at, finished_at (timestamptz NULL), work_ms (integer NULL; the time counted against the limit), duration_ms (integer NULL), created_at, updated_at | Unique `uq_precedent_note_versions_note_version` (note_id, version). CHECKs `ck_precedent_note_versions_failed` (`(state = 'failed') = (error_family IS NOT NULL)`), `ck_precedent_note_versions_cut` (`cut_short = (stop_reason IS NOT NULL) AND (NOT cut_short OR state IN ('written', 'no_match'))`), `ck_precedent_note_versions_finished` (`(state IN ('written', 'no_match', 'failed')) = (finished_at IS NOT NULL)`). Indexes: partial `ix_precedent_note_versions_queue` (queued_at) WHERE state = 'queued'; partial `ix_precedent_note_versions_active` (heartbeat_at) WHERE state IN ('searching', 'writing'); `ix_precedent_note_versions_created` (created_at) for the daily count and data-health. Trigger `precedent_note_versions_freeze` (function `aslms_precedent_version_freeze`): `id`, `note_id`, `version`, `cases`, `mode`, `queued_at` and `created_at` never change; once `state` is `written`, `no_match` or `failed` no column changes; DELETE refused; plus `set_updated_at`. Grants as `precedent_notes`. Comment `class=transaction`. Written only by `services/precedent_notes.py` and `services/precedent_runner.py`. Holds no text written by the model or the officer: the fields are on the entries, the issue on the note. |
| `precedent_note_entries` (transaction, append-only) | id (uuid v7 PK), version_id (→ precedent_note_versions RESTRICT, NOT NULL), seq (smallint NOT NULL; the order's rank in the version, 1-based), state (`precedent_entry_state` NOT NULL: `written`, `withheld`, `not_relevant`, `failed`, `stale`), order_id (→ orders RESTRICT, NOT NULL), case_id (→ cases RESTRICT, NOT NULL), reading_id (→ order_sections RESTRICT, NOT NULL; the current reading used), document_id (→ documents RESTRICT, NOT NULL), pdf_sha256 (varchar 64 NOT NULL), text_sha256 (varchar 64 NOT NULL), parser_version (smallint NOT NULL), chunker_version (smallint NULL), chunk_ids (uuid[] NOT NULL default `{}`; the matched chunks, without FK: derived ids kept for the chain, as citations keep them; the search's model key is the version's `embed_model_key`), order_date (date NULL), form (`order_kind` NOT NULL), outcome (`order_outcome` NULL; the reading's rule-read outcome), against_state (boolean NOT NULL default false; row 251's rule), score (real NOT NULL), match (varchar 10 NOT NULL), same_order_cases (uuid[] NOT NULL default `{}`; the other cases holding the same body, at most 10, without FK, checked against `cases` by a database test), same_words_in (integer NOT NULL default 0), sources (jsonb NOT NULL; `[{n, label, kind (outcome / directions / matched / reasoning / background), part, para_first, para_last, page, page_to, src: [s, e], txt: [[s, e], …], chars, given_sha256}]`), holding, reasoning, directions (text NULL; the checked text with its `[Sn]` markers and any removal line; NULL when not written or left out), fields_withheld (varchar(12)[] NOT NULL default `{}`), quotes (jsonb NULL; `{label: [{txt: [s, e], src: [s, e], page, exact}]}`, `txt` in the given text and `src` in the stored text), checks (jsonb NULL; per field `answer_checks` counts plus `over_limit`; from row 330 also `marks_removed`, `supplemented`, `sources_added` and `added` (the labels ASLMS added because they hold a quoted name, date or number the cited sources lacked; at most two a sentence, never for an uncited sentence or an outcome word); the version's summed `checks` gain the three counts), response (jsonb NULL; the model's own reply, never shown, as `assistant_messages.response`), engine (jsonb NULL; model, `eval_count`, `prompt_eval_count`, milliseconds, retried), error_family (varchar 40 NULL), duration_ms (integer NULL), created_at | Unique `uq_precedent_note_entries_version_seq` (version_id, seq). CHECKs `ck_precedent_note_entries_failed` (`(state = 'failed') = (error_family IS NOT NULL)`), `ck_precedent_note_entries_written` (`state <> 'written' OR holding IS NOT NULL`), `ck_precedent_note_entries_silent` (`state = 'written' OR (holding IS NULL AND reasoning IS NULL AND directions IS NULL)`), `ck_precedent_note_entries_match` (`match IN ('words', 'meaning', 'both')`). Indexes `ix_precedent_note_entries_order_id`, `ix_precedent_note_entries_case_id`, `ix_precedent_note_entries_reading_id`, `ix_precedent_note_entries_document_id`. Trigger `precedent_note_entries_append_only` (`aslms_forbid_change`). Grants: ALL to `aslms_owner`, SELECT to `aslms_readonly`, SELECT / INSERT to `aslms_app`. Comment `class=transaction`. Written only by `services/precedent_runner.py`, once per order read. Every source is a run of paragraphs of the current reading of a court order; the text given is not stored and is rebuilt from `order_sections.body_text` and proved by `given_sha256`. Never holds notes, remarks, internal documents or drafts. Size: about 5 to 8 KB per entry. |

> (next-date-extraction, migration 0018) `orders` gains `next_date_status` (`order_next_date_status`: `pending` / `specific` /
> `period` / `unclear` / `none` / `no_text`; NOT NULL default `pending`), `next_date_found` (date NULL: the written
> or counted date), `next_date_rule` (varchar(40) NULL: `list_on_date`, `returnable_date`, `qualified_date`, `list_after_period`,
> `after_returnable_period`, `returnable_period`, `conflicting_dates`, `no_countable_date`), `next_date_phrase`
> (varchar(400) NULL: the court's sentence the reading rests on), `next_date_rules_version` (smallint NULL),
> `next_date_read_at` (timestamptz NULL). CHECKs `ck_orders_next_date_found` (`(next_date_status IN ('specific',
> 'period')) = (next_date_found IS NOT NULL)`) and `ck_orders_next_date_read` (`(next_date_status = 'pending') =
> (next_date_read_at IS NULL)`). Partial index `ix_orders_next_date_pending` (`created_at`) WHERE
> `next_date_status = 'pending'`. Written only by `services/next_dates.py` (the reader), from the stored text of the
> order's document; an order without a stored document stays `pending`; a document with `text_status = none` gives
> `no_text`. Court text only; nothing is sent to SourceTrace or any AI service. FKs unchanged.

> **document-ocr (20 Oct 2026, no migration).** No table or column added. `documents.text_status = none` stays what
> text extraction gives to a PDF without a text layer, a JPEG or PNG, an old `.doc` and an empty `.docx`; there is no OCR
> in Phase 1, so these are shown as "Scanned, not read" and counted by `GET /admin/data-health` (`documents_text`).

## Group 7 — Next dates, alerts and notifications
As built by `alerts-notifications` (migration 0007, 6 Oct 2026): `alerts` gains `office_id`, `data`, `closed_at`, `closed_by_user_id` (indexed), CHECKs and indexes; `notifications` gains `severity`, `attempts`, `next_attempt_at` and the outbox index; `digests` gains its sending state. `ref_alert_kind` gains `ownership` and `new_document` (seed only). The rows below are the as-built columns.
| Table | Columns | Notes |
|---|---|---|
| `next_dates` (transaction) | ref_no (unique; `ASLMS/<office>/NXT/<yyyy>/<n>` on the acting office, `manual` rows only), case_id (→ cases RESTRICT), next_date, source (`causelist` / `current_status` / `order_specific` / `order_period` / `manual`), order_id (→ orders RESTRICT; the order read, or the order a manual date answers), confidence numeric(4,3) (1.000 plain written date, 0.800 returnable date or a date qualified by "after", "from", "commencing", "onwards" and the like, 0.600 counted period), needs_review, review_status (`not_needed` / `pending` / `confirmed` / `rejected` / `superseded` / `expired`), reviewed_by_user_id (→ users SET NULL), reviewed_at, note (≤ 300, manual and rejected rows; shown to every reader of the case), created_by, updated_by (→ users SET NULL), created_at, updated_at | Unique (case_id, next_date, source, order_id) NULLS NOT DISTINCT. CHECKs `ck_next_dates_manual_ref` (`(source = 'manual') = (ref_no IS NOT NULL)`), `ck_next_dates_pending_review` (`review_status <> 'pending' OR needs_review`), `ck_next_dates_reviewed` (`review_status NOT IN ('confirmed', 'rejected') OR reviewed_at IS NOT NULL`). Partial index `ix_next_dates_pending` (`case_id`, `next_date`) WHERE `review_status = 'pending'`. Written by `services/tracking.py` (`current_status`) and `services/next_dates.py` (order readings, reviews, manual dates; design `next-date-extraction`, migration 0018). A reading becomes a row only for the case's current order with a date today or later, and is `not_needed` (needs review false): it is the court-given date from orders, shown directly, around for periods, qualified and returnable dates (design `next-date-direct`, owner 28 Oct 2026). `pending` remains only on rows written before migration 0034 and is retired by `aslms next-dates direct --apply`; no code path writes it. A user may enter a `manual` row only when the case has no court-given date (409 `court_date_fixed` otherwise); an open `manual` row is `superseded` by a system closure, audited `next_date.superseded_by_court`, as soon as the court's record or an order reading gives a date. A reading of the latest order is changed only by `next_dates.correct` (`rejected`, the reason in `note`, reviewer and time set; an optional correct date as a `manual` row linked to the same order); the order's reading columns are never changed. `superseded` and `expired` are system closures; `superseded` also closes the open rows of older orders, and manual rows without an order entered before its date, when the case's current order is read without a usable date. On a case entered by hand the entry's next hearing is its one open `manual` row: a new date closes the other open manual rows, no next hearing closes them all (audited `next_date.superseded_by_entry`), and a date entered again reopens its row (`next_date.reopened`); an archived uploaded court order is left out of every reading and its open rows close (`next_date.ended_with_order`; design `manual-case-entry`, decisions 36, 42 and 44). A correction (a `manual` row linked to an order whose reading was marked wrong) that is the case's next hearing can itself be corrected: it becomes `rejected` (the reason in `note`, reviewer and time set) and the new date is a new correction, or, when that order already has a closed `manual` row of the same date, that row is reopened (`not_needed`, reviewer, time and note cleared; audited `next_date.reopened`); while a correction stands, no date may be entered, confirmed or rejected on the case (409 `correction_stands`; design next-date-direct-followups-2). The case's one next hearing is kept on `cases.next_hearing_*`. Never deleted; changed only by review. |
| `alerts` (transaction) | ref_no (unique, `ASLMS/GOA/ALR/<yyyy>/<n>`, allocated only for a new dedupe key), case_id (→ cases RESTRICT, NULL only for `admin_ticket` and `general_request`), kind (→ `ref_alert_kind`: `hearing_due`, `next_date_changed`, `new_order`, `status_changed`, `compliance_due`, `request_due` (retired), `recommendation`, `ownership`, `new_document`, `admin_ticket`, `workflow` (custody-workflow: file received, file recalled, due / overdue; key `workflow_due:<leg id>` for the date alert), `new_note` (alerts-visibility-roles: key `new_note:<note id>`; `data`: `note_id`, `ref_no`, `seq_no`, `kind`, `kind_label`, `visibility`, `office_code`, `author_name`, `author_designation`, `supersedes_ref_no`, `finalised`; never the note text; every reading path applies the note rule), `listed_tomorrow` (alerts-visibility-roles: key `listed_tomorrow:<case id>:<YYYY-MM-DD>`; `data`: `hearing_date`, `entries` [`list_type`, `court_no`, `item_no`, `bench_text`] up to 5, `entries_total`; closes an open `hearing_due` of the same case and date as `done` / `listed_tomorrow`)), office_id (→ offices RESTRICT; the office addressed), due_at, severity (`critical` / `high` / `normal`; may only rise), status (`open` / `acknowledged` / `done` / `expired`), title, body, data jsonb (links and dates: `order_id`, `document_id`, `recommendation_id`, `request_id`, `transfer_id`, `hearing_date`, `previous_date`, `source`, `closed_reason`), source_event_id (→ events), dedupe_key (unique, `<kind>:<subject>`), acknowledged_by_user_id, acknowledged_at, closed_at, closed_by_user_id (→ users SET NULL), created_at, updated_at | CHECKs `ck_alerts_closed` (done/expired ⇔ closed_at), `ck_alerts_acknowledged`, `ck_alerts_case` ((case_id IS NULL) = (kind IN ('admin_ticket', 'general_request')); user-memberships, migration 0008, widened by general-requests, migration 0043: a case-less alert is visible only to its notified recipients). Indexes `ix_alerts_case_status`, partial `ix_alerts_open_kind`, `ix_alerts_office_id`. Written by the event scan and the date sweep (design `alerts-notifications`); raised only for cases with an active owner or watcher, except `recommendation`. Never deleted; closed by state. |
| `notifications` (derived) | alert_id (CASCADE), user_id (CASCADE), channel (`in_app` / `email`; `sms` reserved), status (`queued` / `sent` / `failed` / `read`), severity (the level notified), title, body, attempts, next_attempt_at, sent_at, read_at, error, dedupe_key (unique, `n:<alert>:<user>:<channel>:<severity>`), created_at | CHECK `ck_notifications_read` (`read` only for in-app, with read_at). Indexes `ix_notifications_user_inbox`, partial `ix_notifications_outbox`. In-app rows are `sent` on insert; e-mail rows are sent by the sender job, retried up to 3 times. |
| `digests` (derived) | user_id (CASCADE), digest_date (unique per user), status (`queued` / `sent` / `failed`), item_count, alert_ids uuid[], body, attempts, next_attempt_at, sent_at, error, created_at | Daily 08:00 IST digest; no row when there is nothing to send. |

## Group 8 — Events and audit (append-only)
| Table | Columns | Notes |
|---|---|---|
| `events` | case_id, type (→ `ref_event_type`), occurred_at, actor_user_id, payload jsonb, dedupe_key (unique), visibility (`tracking_card` / `scoped`) | Every state change emits one event; timelines, alerts and dashboards read from here. |
| `audit_log` | action, entity_type, entity_id, case_id, ip, user_agent, before jsonb, after jsonb, actor snapshot | Searchable by user, case and date; read-only for auditors. |

> Audit search indexes (audit-screens, migration 0013, no table or column): `ix_audit_log_created_at`
> (created_at) and `ix_audit_log_actor_created` (actor_user_id, created_at). The log is read by
> `services/audit_search.py` only (`GET /audit`, keyset on `(created_at, id)`, IST date bounds), by holders of
> `audit.view` in a State-wide membership; reading writes nothing. `audit_log` stays append-only (`aslms_app`
> SELECT / INSERT), class `derived`, FKs unchanged (`case_id` → cases RESTRICT, `actor_user_id` → users SET NULL).

## Group 9 — Integration and operations (data-collection health)
| Table | Columns | Notes |
|---|---|---|
| `job_runs` (derived) | job, run_date, started_at, finished_at, status, counters jsonb, error | |
| `napix_call_log` (derived) | api, params_sha256, http_status, napix_status (6xx), duration_ms, ok, error, called_at, job_run_id (CASCADE) | Indexed on called_at; pruned after a retention period (the one allowed deletion): 730 IST days by default, job `napix-log-purge` (court-data-freshness). `rate_limit_remaining` is a reading of the allowance of the API's court family, told from the path in `api`: `hc-…` High Court, `dc-…` District Court. Any other path, Overview included, is in neither quota window (design `napix-window-per-family`, decision 1). The 17 `dc-*` rows of 3 Nov 2026 hold NULL by an owner-approved one-off. |
| `source_failures` (derived) | kind, ref, error, first_seen, last_seen, attempts, resolved_at | Read by the administration "needs attention" screen. |
| `data_load_settings` (master, versioned) | id (uuid v7 PK), version integer NOT NULL UNIQUE, paused boolean NOT NULL default false, load_order (`load_order` enum: `cases_first` / `lists_first` / `cases_with_orders`) NOT NULL default `cases_first`, first_from date NULL, first_to date NULL, reason text NOT NULL, is_current boolean NOT NULL default false, valid_from timestamptz NOT NULL default now(), valid_to timestamptz NULL, created_at, updated_at, created_by, updated_by (→ users SET NULL) | CHECKs `ck_data_load_settings_current` (is_current = (valid_to IS NULL)), `ck_data_load_settings_first` ((first_from IS NULL) = (first_to IS NULL) AND (first_from IS NULL OR first_from <= first_to)). Partial unique `ix_data_load_settings_current` (is_current) WHERE is_current. A pause, resume or order change inserts a new version and closes the previous one; values never updated in place, rows never deleted. Empty table = running, `cases_first`, nothing brought forward. Read by `queue.claim` (pause) and by the load priority policy; written only by `services/data_load.py` (design `data-load-console`, migration 0014). |

> `fetch_queue` (napix_coverage §A) gains `lane` (`fetch_lane` enum: `request` / `daily` / `load`, NOT NULL default
> `daily`; precedence in that order, a row asked by two lanes keeps the higher one) and `list_date` (date NULL: the
> cause-list date whose loading queued the row; inherited by the dossiers and order PDFs it spawns). Indexes
> `ix_fetch_queue_claim` (priority, created_at) WHERE status = 'pending', and `ix_fetch_queue_lane_list_date` (lane,
> list_date). `queue.claim` skips `lane = 'load'` while the current `data_load_settings` row is paused, and the
> runner claims `load` rows only above `NAPIX_RATE_RESERVE` and other lanes only above `NAPIX_LIVE_RESERVE`.
> Priorities: masters 10, the daily list days 20, status batches and a person's requests 30, today's new dossiers and
> live-case order PDFs 40, the load 41–48 (design `data-load-console`, decision 3), the weekly sweep 50,
> disposed-case order PDFs 80. `napix_call_log` gains `lane` (`fetch_lane` NULL: the lane of the queue item that
> made the call; NULL for calls made by the API). `napix_call_log`, `fetch_queue` and `source_failures` are read
> live by `services/data_health.py` and `services/data_load.py` (`/admin/data-health`, `/admin/napix/*`,
> `/admin/data-load*`); buttons write `fetch_queue` rows only through `queue.enqueue`. `source_failures` kind
> `case_duplicate` (ref `<provisional id>|<holder id>`) lists provisional rows that could not be merged.

> `napix_call_log` gains `user_id` (uuid NULL, → users **RESTRICT**; users are never deleted): the person whose
> action caused the call — a court search or fetch, the connectivity check, or a `request`-lane queue row they
> asked for. NULL for daily and load lane work, window probes, CLI checks and rows written before 0015. Partial
> index `ix_napix_call_log_user_called` (user_id, called_at) WHERE user_id IS NOT NULL. `called_at` is the
> attempt's own time (`NapixResult.called_at`), not the flushing transaction's. `fetch_queue` gains
> `requested_by` (uuid NULL, → users **RESTRICT**): the person who asked for the row's pending run; set on insert,
> revive or requeue from the caller, kept (`COALESCE`) while pending; CHECK `ck_fetch_queue_requested_by`
> (`requested_by IS NULL OR lane = 'request'`); copied by the runner to the calls the row makes and inherited by
> the rows it spawns. The quota window is derived, not stored: `services/napix_window.py` reads the call-log
> readings (`rate_limit_remaining` NOT NULL) of the last 6 hours; a reset is a rise of at least
> `NAPIX_WINDOW_RESET_JUMP`, precise when the previous reading is at most 300 s older; the phase comes from the
> latest precise reset (design `napix-window`, migration 0015). Both tables stay class `derived`; `aslms_app`
> grants unchanged (INSERT / SELECT on `napix_call_log`; SELECT / INSERT / UPDATE on `fetch_queue`).
> A token renewal is logged as two rows in the order they happened: the HTTP 401 step (`ok` false, `http_status`
> 401, `error_family` NULL, `error` naming the renewal) and the repeated attempt with its own outcome; a renewal that
> fails is recorded on the 401 row with its family. The System health rates leave the 401 step out
> (`http_status = 401 AND error_family IS NULL`); the quota window and per-person counts include it
> (design `api-health-checker-followups`).

> `fetch_queue.result.request_ids` (design `data-collection-redesign`, decision 32; row 174 `data-collection-fetch`,
> deviations 20, 21 and 27-29; no migration, no column): a JSON list of request ids, each the `audit_log.id` of a Collect
> Now request (`data_load.collect_requested`), a re-fetch or reference-list button (`napix.refetch_requested`,
> `napix.masters_sync_requested`) or Fetch Details (`data_load.details_requested`), whose run the row's pending,
> running or latest run is. The request's audit row says `after.tagged`. Written by `services/queue.py`, and
> removed by `napix_admin.retry_failed` in its own UPDATE: `enqueue(..., request_ids=)` sets exactly the caller's ids on an inserted or revived row and removes them when a
> caller without ids (system work, a claim's court refresh, a person's court search) revives it; it adds them to a
> pending or running row and leaves a `done` row's alone. `complete` keeps them next to the run's result and `fail`
> leaves them, so a retry is still the request's; the order PDFs a claimed row spawns take the ids it carries at
> that moment, in the request lane (`from_parent`). Retry All (`napix_admin.retry_failed`, `aslms
> queue-retry-failed`) and the single Retry clear them. Read by `services/collect.py`: a request's items are its
> own rows and the `order_pdf` rows of its cases carrying its id; an item is open while pending or running with the
> id. The rest of `result` stays the latest run's outcome.

> System health (design `api-health-checker`, no migration, no table or column): the function `admin.service_health`
> joins `ref_permission` through `aslms seed`. No user type has it by default; the super admin holds every function.
> The screen reads `napix_call_log` over the last 7 days for its court cards, served by `ix_napix_call_log_called_at`.
> It reads `job_runs`, `fetch_queue`, `causelists`, `orders`, `documents`, `cases`, `case_parties`, `case_advocates`,
> `case_hearings`, `case_types`, `discovery_terms` and the master tables for samples and service checks; it never
> writes to them. A "Test now" writes one `napix_call_log` row per attempt (`user_id` the caller, `lane` and
> `job_run_id` NULL), at most one `napix_responses` row through the recorder, and one `audit_log` row
> `napix.api_tested` (`entity_type` `napix`, `entity_id` NULL, no `case_id`; `after` holds the API key, the outcome,
> the non-personal sample values and the summary, never the payload). The per-API interval and the per-user hourly
> cap of the test count those audit rows (`ix_audit_log_created_at`, `ix_audit_log_actor_created`).
> The test's `napix_call_log` rows and `napix_responses` row are committed in a session of their own as soon as the
> call ends, and its `audit_log` row in another, so a failure later in the request loses neither; the request
> transaction holds only reads and the advisory locks `napix-api-test:<key>` and `napix-api-test-user:<user>`. The
> data-health connectivity check commits its rows the same way and takes `napix-api-test:overview`
> (design `api-health-checker-followups`, no migration).

> System health request console (design `system-health-inspector`, no migration, no table or column): the console,
> the token card and the documentation read `napix_call_log` (the latest calls of an API and the calls since the
> current token was issued, served by `ix_napix_call_log_called_at`), `napix_responses` (the stored answer of a send
> by its id, or the latest stored answer by `(api, params_sha256)`, for its structure and, for holders of
> `admin.service_health` and `cases.view_all`, its verbatim payload) and `audit_log` (`napix.api_tested`). A send's
> `audit_log.after` also holds `params` (the plain parameters sent), `params_sha256`, `edited`, `response_id`,
> `token_verified`, `rate_limit` and `structure` (field paths, types and counts, no values). A send is never applied to
> case data. New audit actions: `napix.response_viewed` (`after`: api, response_id, source, bytes; never the payload)
> and `napix.token_checked` (`after`: outcome, HTTP status, error family, duration, expires_in, the token endpoint's
> rate headers; never the token). The per-API interval counts `napix.api_tested`; the per-person hourly cap counts
> `napix.api_tested` and `napix.token_checked`; the token-check interval counts `napix.token_checked`. Outside the
> database, the integration layer keeps non-secret token metadata in Redis (`napix:token:meta`,
> `napix:token:requests:<date>`, 8-day expiry).

> (department-discovery, migration 0017) `fetch_kind` gains `party_search` (ref `<est_code>|P|<reg_year>|<term>`);
> `fetch_lane` gains `discovery` between `daily` and `load` (precedence request < daily < discovery < load).
> Discovery rows are claimed only at or above `NAPIX_RATE_RESERVE` and while the discovery calls of the current window
> are below `NAPIX_DISCOVERY_SHARE`; priorities 41 (dossiers of found cases), 42 (weekly searches and a user's
> requested years), 43 (a new term's first sweep), 49 (order PDFs of found cases). The load's pause does not apply
> to them. `napix_call_log.lane` carries `discovery` for their calls.

> (details-first, 24 Oct 2026, owner; no migration) Case details before order PDFs: `fetch_queue` order PDFs of the
> `daily`, `load` and `discovery` lanes take priority 60 for a pending case and 80 for any other (disposed or unknown), after every
> cause-list day and dossier (daily dossiers 40, the load 41-46, discovery 41-43, the weekly sweep 50, the disposed
> refresh 55); `request`-lane order PDFs stay at 40. The load presets rank only cause-list days and dossiers
> (41 / 44, 42 / 46). Rows queued before the change are moved by `aslms data-load pdfs-after-details --apply`.

> (safety-fixes, migration 0019) `fetch_kind` gains `search_rows` (ref `<napix_responses.id>`): the background
> storing of an advocate search's rows beyond the first `NAPIX_ADVOCATE_STORE_NOW`, lane `request`, priority 30,
> `requested_by` the person. It makes no NAPIX call. Its rows are claimed only by the Celery task
> `aslms.store_search_rows`, never by the queue runner (`queue.LOCAL_KINDS`). Every kind is retried on the ladder
> 10 min, 1 h, 6 h, 24 h, 72 h after its first five failures and becomes `failed` after the sixth
> (`queue.RETRY_LADDER`, `MAX_ATTEMPTS = 6`). A `request`-lane enqueue on a pending row brings its `not_before`
> forward. `fetch_queue` stays class `derived`, with RESTRICT keys and no DELETE.

> `source_failures` (derived; unique (kind, ref); `created_at`, `updated_at` with the `set_updated_at` trigger; no
> FK) gains the kinds `fetch_<fetch_kind>` (`fetch_dossier`, `fetch_order_pdf`, `fetch_causelist_day`,
> `fetch_status_batch`, `fetch_masters`, `fetch_party_search`, `fetch_search_rows`), ref = the queue row's ref. One
> is written when a queue row becomes `failed` (`error`, `error_family`, `attempts + 1`, `last_seen`; `resolved_at`
> cleared) and resolved (`resolved_at = now()`) when that row later ends `done` or `skipped`. Written only through
> `services/source_failures.py`.

> (court-data-freshness, migration 0023) **`fetch_kind`** gains `causelist_recheck` (ref `YYYY-MM-DD`): the evening
> recheck of the held NAPIX lists of a date, making Show Cause List calls only. Lane `daily`, priority 21, or `request`
> and 20 from `aslms refetch-date --recheck`. The value is added in an autocommit block, as 0017 and 0019 did.
> Priorities gain 21 (list rechecks) and 55 (dossiers of disposed cases within a year of disposal, lane `daily`).
>
> **`source_failures`** gains the kinds `causelist_reissue` (ref `<causelist id>|<sha256 of the new PDF>`: a re-issued
> PDF that did not parse or had no entries) and `fetch_causelist_recheck` (the queue kind's failure).
>
> **`napix_call_log` retention** (owner decision 12, DB_STANDARD §6): rows are kept for `NAPIX_CALL_LOG_KEEP_DAYS`
> (default 730) IST days. The daily 03:45 IST job `napix-log-purge` deletes rows with `called_at` before the IST
> midnight of that many days ago, in batches of `NAPIX_CALL_LOG_PURGE_BATCH` (5,000), each committed on its own, for at
> most `NAPIX_CALL_LOG_PURGE_MAX_SECONDS` (600). It writes a `job_runs` row and, when it deleted rows, one `audit_log`
> row `napix.call_log_purged` (system actor). This is the only deletion of this table and needs no new grant
> (`aslms_app` DELETE since 0001).
>
> **`napix_responses` retention:** kept without limit and never purged (design `court-data-freshness`, decision 21).
>
> **`job_runs.job`** gains the free-text values `disposed-refresh` and `napix-log-purge`. New audit action:
> `napix.call_log_purged`.

> Roles (DB_STANDARD §8, as built from safety-fixes): the Compose `api`, `worker` and `scheduler` connect as
> `aslms_app`. `init` connects as `POSTGRES_USER` and runs `alembic upgrade head`, `aslms seed` and `aslms db-roles`.
> The last sets the `aslms_app` (required) and `aslms_readonly` (optional) passwords from `.env` on every run.
> Migrations still run as the cluster superuser, not `aslms_owner` (row 80).
>
> As built from deployment-checklist Part A (19 Oct 2026): no table, column or migration. `init` now runs `aslms ops preflight && aslms ops db-guard && aslms db-roles && aslms seed`; migrations are an explicit `migrate` step (`aslms ops migrate`, which takes a pre-migration backup and exits 2 while `aslms_app` is connected). `job_runs.job` gains the free-text values `backup` and `restore_check`; new audit actions `system.migrated` and `system.restored`. `aslms_readonly` is unchanged until row 77 adds `pg_monitor` by migration.
>
> As built from deployment-checklist Part B (row 77, `deployment-monitoring`): migration 0020 runs `GRANT pg_monitor TO aslms_readonly` (downgrade: `REVOKE`); no table, column or reference code. The Prometheus postgres exporter and the ASLMS operations exporter (`aslms ops metrics`) connect as `aslms_readonly`; Grafana has no SQL data source.
>
> As built from causelist-day-gap-sweep (row 200): no table, column or migration. `job_runs.job` gains the free-text values `causelist-gap-sweep` (the nightly 04:15 IST sweep and `aslms data-load gaps --apply`) and `lists-catchup` (the daily cycle's catch-up at scheduler start and at 06:30 / 18:30, written only when it queued a day). `fetch_queue` priorities gain 22: a `causelist_day` row of the `daily` lane queued by the catch-up for a day older than yesterday within `CAUSELIST_CATCHUP_DAYS`. New audit action `data_load.gaps_queued` (a person's `--apply`; the nightly sweep writes no audit row).
>
> As built from rolling-case-refresh (row 238): no table, column or migration. `fetch_queue` priorities gain 56 and 57 (the nightly routine `dossier` refresh of a claimed and an unclaimed case due its 7-day refresh) and 58 and 59 (the same, refreshed early to level the night); 50 now also carries the hearing follow-ups and the Sunday first fetches. The nightly, status-change, follow-up and Sunday `dossier` rows revive a finished row `as_new`. `job_runs.job` gains the free-text values `nightly-refresh` (the 22:00 IST job and `aslms daily-cycle nightly`) and `queue-run-second` (the passes of the second worker slot). The Sunday sweep no longer queues fetched cases. `fetch_queue` stays class `derived`, RESTRICT keys, no DELETE.
>
> As built from show-business-new-hearings (row 221, migration 0051): `fetch_kind` gains `show_business` (ref `<CNR>|<YYYY-MM-DD>`, daily lane, priority 52: one Show Business ask of a hearing on the ladder of `hearing_business_checks`). `job_runs.job` gains the free-text value `hearing-business` (the 21:30 IST job and `aslms daily-cycle hearing-business`). `ref_event_type` gains `hearing_business_recorded`.

## Phase 2 and 3 tables
| Table | Columns (key ones) | Notes |
|---|---|---|
| `custody` | case_id (PK, → cases RESTRICT), holder_office_id (→ offices RESTRICT), holder_user_id (→ users SET NULL), holder_membership_id (→ user_memberships RESTRICT, NULL for an office-held leg), pending_action, since, due_date, current_leg_id (→ custody_history) | Exists only for claimed cases. Written only by `services/custody.py::move_custody`: ownership moves, `sent`, `recalled`, `reassigned_on_exit`, `closed` and `reopened` (design `close-case`). A closed case's row rests at the owning department's office with no officer; `held`, `summary_for` and every custody count leave closed cases out. Partial index `ix_custody_due` (due_date) WHERE due_date IS NOT NULL; index `ix_custody_holder_user_id` (holder_user_id). `request_id` dropped by 0009. |
| `custody_history` (derived, append-only) | id, case_id, seq_no (unique per case), holder_office_id + holder_office_code, holder_user_id + holder_user_name, holder_membership_id (→ user_memberships RESTRICT) + holder_designation (snapshot, ≤ 200), reason (CHECK `ck_custody_history_reason`: `claimed`, `allotted`, `taken_over`, `transferred`, `sent`, `recalled`, `reassigned_on_exit`, `closed`, `reopened` — the last two added by 0035, design `close-case`: `closed` is a Close Case leg to the owning department's office with no officer, `pending_action = none`, no due date and no remark; `reopened` is a reopen leg, automatic or manual, to the owning department's office with no officer, `pending_action = examine`, no due date and no remark, its actor "court status" or the reopener), pending_action, due_date, remark (≤ 2,000; CHECK `ck_custody_history_remark`: reason NOT IN ('sent','recalled','reassigned_on_exit') OR remark IS NOT NULL), started_at, actor snapshot (the sender or recaller), created_at | One row per movement; the chain is the file's movement record. `request_id` dropped by 0009; exit-step legs written before 0009 get their remark back-filled from their `custody_moved` event. |
| `case_stages` (append-only) | case_id, office_id, stage (→ `ref_case_stage`), response_mode, note, actor snapshot | Latest row is the current stage. Guided, not enforced. Index `ix_case_stages_case_created` (case_id, created_at DESC). |
| `case_notes` (transaction, append-only) | ref_no (unique), case_id, seq_no (unique per case), kind (→ `ref_note_kind`), body, visibility, office_id, author_role, custody_leg_id, supersedes_id, source, drafted_at timestamptz NULL (set when the note came from a draft), actor snapshot | The noting trail; corrections supersede, both kept. CHECK `ck_case_notes_not_self`; partial unique `ix_case_notes_supersedes` (supersedes_id) WHERE supersedes_id IS NOT NULL. A note is permanent from insert; drafts live in `case_note_drafts`. Kinds `closing` (the closing remark, written only by Close Case) and `reopening` (the reopening remark, written only by Reopen Case), added by 0035 (design `close-case`): both fixed to `case_scope` and never selectable in Add Note. |
| `case_note_attachments` (transaction, append-only) | note_id, document_id | Internal documents; never sent to SourceTrace. Trigger `aslms_forbid_change` added by 0009; no UPDATE for `aslms_app`. |
| `case_note_drafts` (transaction, **mutable and deletable**) | id (uuid v7 PK), case_id (→ cases RESTRICT), membership_id (→ user_memberships RESTRICT; the holder membership that wrote it), author_user_id (→ users RESTRICT), custody_leg_id (→ custody_history RESTRICT; the leg during which written), kind (→ `ref_note_kind`), body (1–20,000), visibility (`doc_visibility`), supersedes_id (→ case_notes RESTRICT, NULL), created_at, updated_at, actor snapshot | Index `ix_case_note_drafts_case_membership` (case_id, membership_id). Visible only to `author_user_id`. Exists only while `membership_id` holds the case; turned into `case_notes` rows and deleted in the transaction that moves custody away (design `custody-workflow` decisions 12–13). `aslms_app` has DELETE on this table. |
| `case_note_draft_documents` (transaction, deletable with its draft) | id, draft_id (→ case_note_drafts RESTRICT), document_id (→ documents RESTRICT), created_at | Unique (draft_id, document_id). The document belongs to the draft's case. Rows deleted by the service before their draft; become `case_note_attachments` on finalisation. `aslms_app` has DELETE. |
| `case_closures` (transaction; design `close-case`, migration 0035) | id (uuid v7 PK), case_id (→ cases RESTRICT, NOT NULL), office_id (→ offices RESTRICT, NOT NULL: the owning department at closing), ownership_id (→ case_ownership RESTRICT, NOT NULL: the active primary row at closing), closed_as (varchar 12 NOT NULL: `holder` / `head` / `super_admin`), note_id (→ case_notes RESTRICT, NOT NULL, UNIQUE: the closing remark, kind `closing`), close_leg_id (→ custody_history RESTRICT, NOT NULL, UNIQUE: the `closed` leg), disposal_date (date NULL: the court's `cases.disposal_date` at closing, a snapshot), closed_at (timestamptz NOT NULL default now()), reopened_at (timestamptz NULL), reopen_kind (varchar 10 NULL: `automatic` / `manual`), reopen_leg_id (→ custody_history RESTRICT, NULL, UNIQUE: the `reopened` leg), reopened_status (`case_status` NULL: the court status at the reopening), reopen_note_id (→ case_notes RESTRICT, NULL, UNIQUE: the reopening remark, kind `reopening`; manual only), reopened_by_user_id (→ users SET NULL, NULL), reopened_by_name (≤ 200), reopened_by_designation (≤ 200), reopened_by_office_code (≤ 40): the reopener's snapshot, manual only; the actor snapshot (the closer, through the acting membership: actor_user_id → users SET NULL, actor_name, actor_designation, actor_office_code); created_at, updated_at | CHECKs `ck_case_closures_closed_as` (`closed_as IN ('holder', 'head', 'super_admin')`), `ck_case_closures_reopen_kind` (`reopen_kind IS NULL OR reopen_kind IN ('automatic', 'manual')`), `ck_case_closures_reopened` (`(reopened_at IS NULL) = (reopen_leg_id IS NULL) AND (reopened_at IS NULL) = (reopened_status IS NULL) AND (reopened_at IS NULL) = (reopen_kind IS NULL)`), `ck_case_closures_reopen_manual` (`(reopen_kind = 'manual') = (reopen_note_id IS NOT NULL) AND (reopen_kind = 'manual') = (reopened_by_name IS NOT NULL) AND (reopen_kind IS DISTINCT FROM 'automatic' OR reopened_status = 'pending')`). Partial unique `ix_case_closures_open` (case_id) WHERE `reopened_at IS NULL` (at most one open closure per case); `ix_case_closures_case_closed` (case_id, closed_at DESC). Triggers `case_closures_reopen_once` (BEFORE UPDATE, function `aslms_case_closure_reopen_once`: refuses any change except `updated_at` and the reopening columns, and those only from NULL, once) and `set_updated_at`. In `MUTABLE_TABLES`; not append-only (one update, the reopening) and not a cascade table. `aslms_owner` ALL; `aslms_readonly` SELECT; `aslms_app` SELECT, INSERT, UPDATE; no DELETE (a closure is a legal record). Written only by `services/case_closure.py`: `close` inserts; `reopen_on_court_status` and `reopen` update. A case is **Closed** while a row with `reopened_at IS NULL` exists, and **Open** otherwise. No `created_by` / `updated_by`: the two snapshots are the audit columns (DB_STANDARD §5). Never deleted. |
| `sourcetrace_ingestions` (derived, append-only) | id (uuid v7 PK), document_id (→ documents CASCADE, DB_STANDARD §6), attempt (integer NOT NULL; the document's `sourcetrace_attempts` after this attempt), ok (boolean NOT NULL), connector (varchar 40 NOT NULL; the implementation's `name`), reference (≤ 200, NULL), error (text ≤ 2,000, NULL), error_family (varchar 40 NULL: `unavailable` / `timeout` / `rejected` / `protocol` / `store` / `error`), duration_ms (integer NOT NULL default 0), metadata_sent (jsonb NOT NULL; exactly what was sent besides the bytes), response (jsonb NULL; SourceTrace's answer verbatim), created_at | CHECK `ck_sourcetrace_ingestions_outcome` (`(ok AND reference IS NOT NULL AND error_family IS NULL) OR (NOT ok AND error IS NOT NULL AND error_family IS NOT NULL)`). Index `ix_sourcetrace_ingestions_document_created` (document_id, created_at) replaces `ix_sourcetrace_ingestions_document_id`. Trigger `aslms_forbid_change` (`sourcetrace_ingestions_append_only`); `aslms_app` SELECT / INSERT only. One row per attempt, written only by `services/sourcetrace_ingest.py` in the transaction that records the outcome on the document. Never holds secrets, note text or internal documents (design `sourcetrace-connector`). |
| `assistant_conversations` (transaction) | id (uuid v7 PK), user_id (→ users RESTRICT; the owner, the only reader), case_id (→ cases RESTRICT, NULL), scope (`assistant_scope`: `case`, `research`, `my_cases` — `my_cases` added by 0024 — and `my_work` — added by 0037, the sidebar Assistant's My Work tab, ollama and preview modes only, never with a case), title (≤ 300; the first 80 characters of the first question; "New Conversation" for an empty conversation switched on before its first question), last_message_at, internal_included_at (timestamptz NULL; set once, by the asker's "Include This Case's Internal Records" in the case tab, ollama mode only; never cleared — switching off starts a new conversation; audited as `assistant.internal_included`; migration 0032), created_at, updated_at | CHECK `ck_assistant_conversations_case_scope` (`(scope = 'case') = (case_id IS NOT NULL)`); CHECK `ck_assistant_conversations_internal_case` (`internal_included_at IS NULL OR scope = 'case'`); trigger `assistant_conversations_internal_once` (BEFORE UPDATE: refuses any change of `internal_included_at` once it holds a value). Index `ix_assistant_conversations_user_last` (user_id, last_message_at DESC NULLS LAST) replaces `ix_assistant_conversations_user_id`; `ix_assistant_conversations_case_id` kept. Never deleted (`aslms_app` has no DELETE); updated only for `title`, `last_message_at` and the one-time `internal_included_at`. `case_dedupe` does not re-point conversations: a provisional case with a conversation is listed for review and not merged (design `assistant`, deviation 7). Private to the user: no API reads another user's conversations (design `assistant`, decision 8). No `created_by` column: `user_id` is the creator and only writer. |
| `assistant_messages` (transaction, append-only) | id (uuid v7 PK), conversation_id (→ assistant_conversations CASCADE, DB_STANDARD §6; cannot fire, conversations are never deleted), role (`message_role`; `system` not written), content (text; a question 3–2,000 characters, an answer ≤ 20,000), reply_to_id (→ assistant_messages RESTRICT, NULL; an answer's question), mode (varchar 20 NULL: `preview` / `sourcetrace` / `ollama` — `ollama` added by 0032), connector (varchar 40 NULL; the implementation's name: `preview`, `ollama`, `facts` — a quick fact answered from the case's court record without a model, design `assistant-polish` — `work` — a My Work answer written by ASLMS from the asker's lists, design `assistant-ollama-work` — or SourceTrace's), outcome (varchar 20 NULL: `answered` / `no_match` / `failed`), error_family (varchar 40 NULL: `unavailable` / `timeout` / `rejected` / `protocol` / `scope` / `error`), duration_ms (integer NULL), scope_info (jsonb NULL; on a question: kind, case_id, include_related, focus_cases, filings_passed, truncated — ids and counts, no text), citations (jsonb NULL; on an answer: a list of `{source_kind, label? (S1.., ollama), cited? (ollama; absent means true), document_id?, order_id?, case_id?, note_id? (note), legs? ([first, last] seq_no and remarks: bool; file_movement), chars? ([from, to]; note), page?, passage? (≤ 1,000; court kinds), context? (court kinds only: the exact court text given to the model, ≤ 12,000), rank?, related, work? ({question, list_label, as_of, fields}; work_row only; fields from the per-question allow-list of design assistant-ollama-work decision 10, never a remark, note, document or alert body, recommendation reason or score)}`; source_kind is `court_order` / `court_filing` / `case_details` / `note` / `file_movement` / `department_document` / `work_row`; `work_row` appears only on answers of scope-`my_work` conversations, whose connector is `work`; internal kinds appear only on ollama answers of scope-`case` conversations switched on (`internal_included_at` set before the question) and name only records of that conversation's case; internal kinds hold references, never text; a `facts` answer has exactly one citation, `case_details` of the conversation's own case, label `S1`), model_info (jsonb NULL; the connector's own engine or model label verbatim; preview `{"engine": "postgresql_full_text", "match": "all" / "any"}`; ollama `{"engine": "ollama", "model", "prompt_version", "history_answers" (`none` / `short` / `full`), "overlap_prev" (0–1 or null; the word 4-gram containment of the answer in the previous answered turn), "sources_supplied", "sources_dropped", "cited", "internal", "invalid_markers", "cut_short", "options", counts and durations}` — numbers and labels only, `prompt_version` 2 from row 198; `suggest_internal` on a court-only case-tab answer; `facts` `{"engine": "case_record", "facts": [names], "facts_version": 1}`; `work` `{"engine": "work_list", "work_version": 1, "question", "params", "chosen_by", "choice_fallback", "model", "total", "shown", "scan_capped", "departments", "durations"}`; `suggest_work` on a My Cases or All Court Orders answer), response (jsonb NULL; SourceTrace's or Ollama's reply verbatim (for a `work` answer, the tools reply that chose the question), never shown), created_at | CHECKs: `ck_assistant_messages_role_shape` (`(role = 'user' AND reply_to_id IS NULL AND mode IS NULL AND outcome IS NULL) OR (role = 'assistant' AND reply_to_id IS NOT NULL AND mode IN ('preview', 'sourcetrace', 'ollama') AND outcome IN ('answered', 'no_match', 'failed'))`, `ollama` added by 0032); `ck_assistant_messages_failure` (`(outcome = 'failed') = (error_family IS NOT NULL)`); `ck_assistant_messages_length` (`role <> 'user' OR char_length(content) BETWEEN 3 AND 2000`). Partial unique `ix_assistant_messages_reply_to` (reply_to_id) WHERE reply_to_id IS NOT NULL (one answer per question). Index `ix_assistant_messages_conversation_created` (conversation_id, created_at) replaces `ix_assistant_messages_conversation_id`. Trigger `aslms_forbid_change` (`assistant_messages_append_only`); `aslms_app` SELECT / INSERT only. Written only by `services/assistant.py`. Never holds secrets or note drafts. Preview and SourceTrace answers never draw on notes or internal documents. An ollama answer of a scope-`case` conversation switched on may quote internal records of that case which its asker could open when asking; its citations hold references to them, re-checked at every read, and the conversation is readable by its asker only (design `assistant-ollama`, decisions 3, 4, 9). A `facts` answer draws on no model and no internal record; its mode is the assistant's mode at the time. A `work` answer draws on no model text: its content is written by ASLMS from the asker's own lists, and its rows are snapshots of allow-listed fields, re-checked for case sight at every read. |

As built by `close-case` (migration 0035, 2 Nov 2026; revises 0034): the new table `case_closures` above with its CHECKs, indexes, the `case_closures_reopen_once` trigger and function, `set_updated_at` and grants; `ck_custody_history_reason` dropped and added again with nine reasons (`closed`, `reopened`); reference rows `ref_event_type` `case_closed` ("Case closed", on the tracking card, sort 400) and `case_reopened` ("Case reopened", on the tracking card, sort 410), `ref_note_kind` `closing` ("Closing remark", sort 110) and `reopening` ("Reopening remark", sort 120); `ref_case_stage` `closed` set `is_active = false` (retired from Set Stage; past rows keep it). `cases` is unchanged: `closed_at` stays the court disposal mark (set on disposal, cleared on restoration) and the department's Open / Closed is in `case_closures` — a deviation from the wording of DB_STANDARD §6 ("set on disposal + owner closure"), flagged for the owner. The two functions `cases.close` and `cases.reopen` need no schema change (the seed adds their `ref_permission` and `role_permissions` rows). The downgrade refuses while a `case_closures` row, a `closed` or `reopened` custody leg or a `closing` or `reopening` note exists.

As built by `assistant` (migration 0024, 24 Oct 2026; revises 0023): `assistant_messages` gains `reply_to_id`, `mode`, `connector`, `outcome`, `error_family`, `duration_ms`, `scope_info`, `citations`, `model_info`, `response` and the three CHECKs, the partial unique index, the append-only trigger and the removal of UPDATE and DELETE from `aslms_app`; `assistant_conversations` gains the CHECK `ck_assistant_conversations_case_scope`, the index swap and the enum value `my_cases` (added last, in an autocommit block, and not removable by the downgrade). The upgrade stops if any `assistant_messages` row exists; the downgrade stops if any message exists or a conversation has scope `my_cases`. `assistant_messages` joins `APPEND_ONLY_TABLES` and stays in `CASCADE_TABLES`. No new `ref_*` code set and no new function.

As built by `assistant-ollama` (migration 0032, 27 Oct 2026; revises 0030, applied to the dev database on 28 Oct 2026 before row 169's 0031 merged, so the two are joined by merge migration 0033 below): `ck_assistant_messages_role_shape` is dropped and added again with `mode IN ('preview', 'sourcetrace', 'ollama')`; `assistant_conversations` gains `internal_included_at` (timestamptz NULL), the CHECK `ck_assistant_conversations_internal_case` and the BEFORE UPDATE trigger `assistant_conversations_internal_once` (function `aslms_assistant_internal_once`). `aslms_app`'s grants are unchanged. The downgrade stops while any message has `mode = 'ollama'` or any conversation has `internal_included_at` set (a restore is needed, runbook section 6); otherwise it drops the trigger, its function, the CHECK and the column and restores the old mode CHECK. No new table, index, `ref_*` code set or function of `ref_function`.

As built by `assistant-ollama-work` (migration 0037, 14 Nov 2026; revises 0036, `offices-import`; not yet applied to the dev database): `assistant_scope` gains `my_work` in an autocommit block (the domain enum `AssistantScope.MY_WORK`). No table, column, index, grant, trigger, `ref_*` code or function changes: `ck_assistant_conversations_case_scope` keeps `case_id` null for `my_work` and `ck_assistant_conversations_internal_case` keeps `internal_included_at` null. A My Work answer is stored with connector `work`, `work_row` citations and the `work` keys of `model_info` (jsonb). The downgrade stops while any conversation has scope `my_work` (a restore is needed, runbook section 6); the enum value itself cannot be dropped and stays. `aslms assistant check` gains a sixth count, `work_rows_out_of_rule`.

Merge migration `0033_merge_session_timeout` (row 169, 28 Oct 2026): `down_revision = ("0031", "0032")`, no schema change in either direction. It joins row 169's `0031_session_timeout` (revises 0030; `user_sessions` and `refresh_tokens.session_id` above) and row 188's 0032 into one head, because 0032 was applied to the dev database first and an applied or existing migration is never edited. The head is 0033; the dev database was migrated 0032 → 0031 → 0033 on 28 Oct 2026.

As built by `case-workspace-admin` (migration 0025, 25 Oct 2026; revises 0024): no table, column, type or grant changes; a reference-data migration only. `ref_note_kind.label` for `file_noting` changes from "File noting" to "Office note", and `ref_event_type.timeline_label` for `custody_moved` from "Custody moved" to "Case moved", each only while it still holds the seeded text; the downgrade reverses each under the mirror condition. No `audit_log` row (the 0016 precedent). `aslms seed` carries the same labels for fresh databases.

### State Insights (design `state-insights`, row 258, migration 0039)

Five tables for the Insights page under Oversight: the groupings Insights counts by, the derived per-case readings
and the printed department names mapped to offices. Grants on all five: ALL to `aslms_owner`; SELECT to
`aslms_readonly`; SELECT, INSERT and UPDATE to `aslms_app` (no DELETE). Each has its `COMMENT ON TABLE … 'class=…'`
and the `set_updated_at` trigger.

> **`insight_groups`** (master). The subject groups and the kinds of case used by Insights. Columns: id (uuid v7 PK);
> kind (varchar 10 NOT NULL: `subject` / `family`); code (varchar 40 NOT NULL); label (varchar 120 NOT NULL);
> description (text NULL); sort_order (integer NOT NULL default 0); is_reserved (boolean NOT NULL default false);
> is_active (boolean NOT NULL default true); deactivated_at (timestamptz NULL); created_at, updated_at; created_by,
> updated_by (→ users SET NULL). Checks and keys: `ck_insight_groups_kind` (`kind IN ('subject', 'family')`);
> `ck_insight_groups_code` (`code ~ '^[a-z][a-z0-9_]{1,39}$'`); `ck_insight_groups_active`
> (`is_active = (deactivated_at IS NULL)`); `ck_insight_groups_reserved` (`NOT is_reserved OR is_active`); unique
> `uq_insight_groups_kind_code` (kind, code); unique index `uq_insight_groups_kind_label` (kind, lower(label));
> unique `uq_insight_groups_id_kind` (id, kind), the target of the composite FKs below. Triggers: BEFORE UPDATE
> `insight_groups_fixed` (function `aslms_insight_group_fixed`) refuses a change of `kind`, `code` or `is_reserved`;
> and `set_updated_at`. Reserved rows: `family`/`contempt`, `family`/`ia`, `family`/`other` and `subject`/`contempt`.
> Never deleted. Written only by `services/insights_groups.py`, every change audited.

> **`insight_subject_categories`** (master). The court's subject categories and their group. Columns: id (uuid v7
> PK); court_id (→ courts RESTRICT NOT NULL); category_code (integer NOT NULL; the five-digit code the court prints
> before the label); label (varchar 300 NOT NULL; the court's label as last seen, without the code and the trailing
> number); group_id (uuid NULL) and group_kind (varchar 10 NOT NULL default `subject`), together → insight_groups
> (id, kind) RESTRICT, NULL = Not Grouped; first_seen_at, last_seen_at (timestamptz NOT NULL default now());
> created_at, updated_at; created_by, updated_by (→ users SET NULL). Checks and keys:
> `ck_insight_subject_categories_code` (`category_code BETWEEN 1 AND 99999`); `ck_insight_subject_categories_kind`
> (`group_kind = 'subject'`); unique (court_id, category_code); index `ix_insight_subject_categories_group_id`. The
> migration and the seed insert the 235 categories of `docs/design/state-insights-subject-groups.md` for the
> Gauhati High Court; the fact job inserts a category it meets for the first time with no group; the label and
> `last_seen_at` follow the court. Never deleted.

> **`insight_case_type_groups`** (master). The kind of case of each case type. Columns: id (uuid v7 PK);
> case_type_id (→ case_types RESTRICT NOT NULL, UNIQUE); group_id (uuid NOT NULL) and group_kind (varchar 10 NOT NULL
> default `family`), together → insight_groups (id, kind) RESTRICT; created_at, updated_at; created_by, updated_by
> (→ users SET NULL). CHECK `ck_insight_case_type_groups_kind` (`group_kind = 'family'`); index on group_id. A case
> type without a row is of kind `other`. The migration, the seed and the `insights-refresh` and `insights-rebuild`
> jobs place the seed line of each of the 57 seeded case types (by court and `case_type_code`) that has none; a placed
> line is reference data (no audit row), and an existing line is never changed by them. The court master sync never
> writes this table. A line's `updated_at` makes its cases' readings dirty. Never deleted.

> **`insight_case_facts`** (derived). The per-case readings Insights counts, rebuilt by `services/insights_facts.py`
> (jobs `insights-refresh` and `insights-rebuild`, `aslms insights refresh`); re-buildable at any time. Columns:
> case_id (uuid PK → cases RESTRICT); category_code (integer NULL; parsed from `cases.category`);
> subject_category_code (integer NULL; the original writ's category for a linked contempt case, else category_code);
> main_case_id (→ cases RESTRICT NULL; an IA's resolved `main_matter`); state_basis (varchar(10)[] NOT NULL default
> `{}`); title_phrases (varchar(200)[] NOT NULL default `{}`; the department phrases read, normalised);
> title_phrase_department_pos (smallint[] NOT NULL default `{}`; design `cause-title-signal-review-advisories`,
> decision 6, migration 0041; parallel to `title_phrases`: element *i* is the 1-based position in
> `named_title_department_ids` of the department phrase *i* names (an explicit active mapping, else the department
> name core), 0 when it names none; empty only on a row not derived since migration 0041; written by the builder and
> the re-derivation from the stored phrases, so `named_title_department_ids` is exactly the departments the stored
> phrases name, in order of first phrase); named_changed_at (timestamptz NULL; decision 8; set, by
> `clock_timestamp()` in the same statement as the row, when the departments named or, while it names any, the titled
> order, the phrases or the positions change; cleared by the matching engine when it scores the case with the row
> carrying that value, and by the drain `insights_facts.rescore_marked` for a case whose scoring failed (recorded in
> `source_failures`));
> named_title_department_ids (uuid[] NOT NULL default `{}`) and named_counsel_department_ids (uuid[] NOT NULL default
> `{}`): Department-tier office ids, without FK (deviation, Conventions); posts (varchar(40)[] NOT NULL default `{}`);
> counsel_codes (varchar(120)[] NOT NULL default `{}`; every normalised printed code of current lists and current
> advocates); government_codes (varchar(120)[] NOT NULL default `{}`; those passing the `counsel` test);
> original_writ_text (varchar 60 NULL); original_writ_case_id (→ cases RESTRICT NULL); latest_order_on (date NULL);
> orders_count (integer NOT NULL default 0); title_order_id (→ orders RESTRICT NULL; the order whose cause title was
> read); reader_version (varchar 20 NOT NULL); built_at (timestamptz NOT NULL; the build's watermark: every change
> committed before it is reflected in the row. It is the build transaction's start, or 1 µs before the start of the
> oldest open transaction of the application role at that moment when that is earlier, never more than
> `INSIGHTS_DIRTY_LOOKBACK_MINUTES` earlier; the dirty test compares the change times of the case, its orders, their
> readings, its cause-list entries and its case type's line with it); created_at, updated_at. Checks:
> `ck_insight_case_facts_basis` (`state_basis <@ ARRAY['party','officer','counsel','title','writ']::varchar[]`;
> `claimed` is evaluated live, never stored); `ck_insight_case_facts_writ` (`original_writ_case_id IS NULL OR
> original_writ_text IS NOT NULL`); `ck_insight_case_facts_orders` (`orders_count >= 0`);
> `ck_insight_case_facts_phrase_pos` (migration 0041: `cardinality(title_phrase_department_pos) = 0 OR
> (cardinality(title_phrase_department_pos) = cardinality(title_phrases) AND array_position(title_phrase_department_pos,
> NULL) IS NULL AND 0 <= ALL (title_phrase_department_pos) AND cardinality(named_title_department_ids) >= ALL
> (title_phrase_department_pos))`). Indexes:
> `ix_insight_case_facts_built_at` (built_at); partial `ix_insight_case_facts_main_case_id` (main_case_id) WHERE
> main_case_id IS NOT NULL; partial `ix_insight_case_facts_original_writ` (original_writ_case_id) WHERE NOT NULL;
> partial `ix_insight_case_facts_title_order_id` (title_order_id) WHERE NOT NULL; partial
> `ix_insight_case_facts_named_changed_at` (named_changed_at) WHERE named_changed_at IS NOT NULL (migration 0041). One row per case, updated in place,
> never deleted; a merged case keeps its row and readers join live cases only. Post codes are checked by the service
> (the list is code). No audit row is written for it (derived data, as the matching engine).

> **`office_title_names`** (master). Printed department names in cause titles and respondent names, mapped to an
> office. Columns: id (uuid v7 PK); office_id (→ offices RESTRICT NOT NULL); phrase (varchar 200 NOT NULL UNIQUE;
> the normalised phrase); is_active (boolean NOT NULL default true); deactivated_at (timestamptz NULL); created_at,
> updated_at; created_by, updated_by (→ users SET NULL). Checks and keys: `ck_office_title_names_phrase`
> (`phrase ~ '^[A-Z0-9][A-Z0-9 ()&.,/-]{2,199}$'`); `ck_office_title_names_active`
> (`is_active = (deactivated_at IS NULL)`); index `ix_office_title_names_office_id`. Managed with `admin.keywords` in
> the office subtree (the super admin everywhere); every create, update, deactivate and reactivate is audited
> (`title_name.*`) with a `config_changed` event. A phrase equal to a Department-tier office's name core matches it
> without a row. Never deleted.

Reference data in migration 0039 (hard-coded, `ON CONFLICT DO NOTHING`, no `audit_log` row, as 0016): the 20 kinds of
case and 15 subject groups; the 235 categories for each court with `ref_code = 'GHC'` (the Gauhati High Court's
establishments); the case-type mappings for those courts' `case_types` rows by `case_type_code`. The seed
carries the same lists from `services/insights_groups.py` and a unit test holds the two equal. The downgrade refuses
(a restore is needed, runbook section 6) while any `office_title_names` row exists or any row of the three grouping
tables has a `created_by` or `updated_by`; otherwise it drops the five tables, the trigger and its function.
`job_runs.job` gains `insights-refresh` and `insights-rebuild` (free text). `ref_permission` gains `insights.state`,
`insights.department` and `admin.insights_groups` (seed only; `admin.insights_groups` is reserved, held by the super
admin alone).

### General requests (design `general-requests`, row 287, migration 0043)

Requests any signed-in officer raises to the Department Administrator, forwarded to the Super Administrator and sent
back, each step on a track the requester sees in full. Grants: ALL to `aslms_owner`; SELECT to `aslms_readonly`;
SELECT, INSERT and UPDATE to `aslms_app` on `ref_general_request_kind` and `general_requests`; SELECT and INSERT only
on the three append-only tables (trigger `aslms_forbid_change`). No DELETE anywhere. Each table has its
`COMMENT ON TABLE … 'class=…'`. Four new enum types: `general_request_status`, `general_request_level`,
`general_request_step_kind` and `general_request_outcome`.

| Table | Columns (key ones) | Notes |
|---|---|---|
| `ref_general_request_kind` (reference) | code (PK), label, description, sort_order, is_active, created_at, updated_at | Seeded from `GeneralRequestKind`: `new_user` ("New User"), `access_change` ("Change to My Access"), `case_data` ("Correct Case Data"), `portal_problem` ("Problem With the Portal"), `other` ("Other"). Written by the migration (`ON CONFLICT DO NOTHING`) and `aslms seed`. Trigger `set_updated_at`. |
| `general_requests` (transaction) | id (uuid v7 PK), ref_no (varchar 40, unique, `ASLMS/<department code>/GRQ/<yyyy>/<nnnnnn>`, `GOA` when there is no department), kind (varchar 40 → `ref_general_request_kind` RESTRICT), subject (varchar 150 NOT NULL), description (text NOT NULL, ≤ 4,000), details (jsonb NULL; the kind's extra fields), case_id (→ cases RESTRICT, NULL; only for `case_data`), status (`general_request_status`: `open` / `resolved` / `closed` / `withdrawn`), level (`general_request_level`: `department` / `state`; where it is, or was when resolved), department_id (→ offices RESTRICT, NULL for a State-level requester or a login with No Office Yet), requested_by_user_id (→ users RESTRICT), requested_by_membership_id (→ user_memberships RESTRICT, NULL for No Office Yet), actor snapshot of the requester (actor_user_id, actor_name, actor_designation, actor_office_code), last_seq (int NOT NULL, the track's last step number), waiting_since (timestamptz NOT NULL), send_back_count (smallint NOT NULL DEFAULT 0), reopen_count (smallint NOT NULL DEFAULT 0), period_started_at (timestamptz NOT NULL; the raise, or the latest reopen: the start of the 30-day count, decision 27), head_alerted_at (timestamptz NULL; set when the head was alerted in the current period, cleared on reopen), outcome (`general_request_outcome`: `done` / `not_possible`, NULL), resolved_at, resolved_by_user_id (→ users SET NULL), closed_at, withdrawn_at, created_at, updated_at | CHECKs `ck_general_requests_level_dept` (level <> 'department' OR department_id IS NOT NULL), `ck_general_requests_outcome` ((outcome IS NOT NULL) = (status IN ('resolved','closed'))), `ck_general_requests_resolved_at` ((resolved_at IS NOT NULL) = (status IN ('resolved','closed'))), `ck_general_requests_closed` ((status = 'closed') = (closed_at IS NOT NULL)), `ck_general_requests_withdrawn` ((status = 'withdrawn') = (withdrawn_at IS NOT NULL)), `ck_general_requests_case_kind` (case_id IS NULL OR kind = 'case_data'), `ck_general_requests_subject` (char_length(subject) BETWEEN 5 AND 150), `ck_general_requests_description` (char_length(description) BETWEEN 10 AND 4000). Indexes `ix_general_requests_queue` (status, level, department_id, waiting_since), `ix_general_requests_requester` (requested_by_user_id, created_at DESC), partial `ix_general_requests_resolved` (resolved_at) WHERE status = 'resolved', partial `ix_general_requests_head_due` (period_started_at) WHERE status = 'open' AND head_alerted_at IS NULL, and the foreign-key indexes. Trigger `set_updated_at`; trigger `general_requests_final_frozen` (function `aslms_general_request_final_frozen`) refuses UPDATE of a row whose old status is `closed` or `withdrawn`. Never deleted (no DELETE for `aslms_app`). Written only by `services/general_requests.py`. A reopen sets status `open`, clears outcome, resolved_at and head_alerted_at, and sets period_started_at; the earlier resolution stays on the track. |
| `general_request_steps` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), seq (int NOT NULL), kind (`general_request_step_kind`: `raised` / `routed` / `forwarded` / `sent_back` / `taken` / `remark` / `resolved` / `reopened` / `closed` / `auto_closed` / `withdrawn` / `head_alerted`), from_level, to_level (`general_request_level`, NULL when the step does not move the request), status_after (`general_request_status`), outcome (`general_request_outcome`, NULL except on `resolved`), remark (text NULL, ≤ 2,000), acting_membership_id (→ user_memberships RESTRICT, NULL for the system or a login with No Office Yet), actor snapshot (actor_user_id NULL for system steps), created_at | Unique `uq_general_request_steps_seq` (request_id, seq). CHECKs `ck_general_request_steps_remark` (kind NOT IN ('forwarded','sent_back','taken','remark','resolved','reopened') OR char_length(remark) BETWEEN 3 AND 2000), `ck_general_request_steps_remark_length` (remark IS NULL OR char_length(remark) <= 2000), `ck_general_request_steps_outcome` ((kind = 'resolved') = (outcome IS NOT NULL)), `ck_general_request_steps_system` (kind NOT IN ('routed','auto_closed','head_alerted') OR actor_user_id IS NULL). In `APPEND_ONLY_TABLES` (trigger `aslms_forbid_change`). The track: never edited, never deleted. |
| `general_request_head_alerts` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), step_id (→ general_request_steps RESTRICT; the `head_alerted` step), period_seq (int NOT NULL; the seq of the step that opened the period), head_user_id (→ users RESTRICT), head_membership_id (→ user_memberships RESTRICT), alert_id (→ alerts RESTRICT), created_at | Unique `uq_general_request_head_alerts_period` (request_id, period_seq). Index `ix_general_request_head_alerts_head` (head_user_id, request_id) for the sight check of decision 27 (b). In `APPEND_ONLY_TABLES`. Written only by the daily job's head-alert step. |
| `general_request_documents` (transaction, append-only) | id (uuid v7 PK), request_id (→ general_requests RESTRICT), step_id (→ general_request_steps RESTRICT), document_id (→ documents RESTRICT), actor snapshot, created_at | Unique (request_id, document_id). The document is kind `admin`, type `request_attachment`. In `APPEND_ONLY_TABLES`. |

Changes to existing rows by 0043: `ref_record_type` gains `GRQ` ("General request"; numbered on the requester's
department, `GOA` when none); `ref_alert_kind` gains `general_request` ("General Request", default severity `normal`);
`ref_doc_type` gains `request_attachment` ("Supporting Document", group `internal`; case uploads refuse it and
`upload_types()` leaves it out); `alerts.ck_alerts_case` is dropped and added again as `(case_id IS NULL) = (kind IN
('admin_ticket', 'general_request'))`. `ref_permission` gains `requests.handle` ("Handle General Requests", module
`requests`, enabled for `dept_admin`) and `admin.requests` ("General Requests at the State Level", reserved to the
Super Administrator) through the seed only. `job_runs.job` gains `general-requests-daily` (free text). The downgrade
refuses while `general_requests` holds a row; otherwise it drops the five tables, the trigger function, the four enum
types and the four reference rows (if unused), and restores `ck_alerts_case`.

### Courts and forums (design `manual-case-entry`, round 2, row 294 `courts-and-forums`, migration 0045)

One `courts` list for every court and forum: the Gauhati High Court seats and the Assam district court establishments
synced from NAPIX (each with its `napix_family`), and the Supreme Court, tribunals and other forums kept by the Super
Administrator (no family, no `est_code`). Forum case types live in `case_types` beside the NAPIX ones. Written from
the design's "Migration 0045 `courts_and_forums`" paragraphs and the DC coverage addendum
(`docs/schema/napix_coverage.md` §F, approved by the owner on 6 Dec 2026). DB_STANDARD v1.6 amends §0 rule 2 and §3.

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
> - CHECK `ck_courts_dc_napix`: `court_level <> 'dc' OR napix_family IS NOT NULL` (with `ck_courts_family_level`, a District Court is always of the `dc` family; written NULL-safe because a CHECK passes on NULL).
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

> **`master_sync_runs.master`** (enum `master_kind`) gains `dc_state`, `dc_district`, `dc_court_complex` and
> `dc_case_type`.

Downgrade of 0045:
- it refuses while any court has `napix_family = 'dc'` or NULL beyond the seeded rows, any admin case type exists,
  or any `case_processes` row exists (a restore is needed, runbook section 6);
- otherwise it drops the columns, the table and the checks;
- the enum values stay.

### Manual case entry (design `manual-case-entry`, round 3, row 295 `manual-case-entry`, migration 0046)

Cases entered by hand for any court, looked up in ASLMS and then in NAPIX first; the entry record with its versions,
the lookups, the link candidates (used from round 4), the case chain, uploaded court orders and the Insights entry
group. Written from the design's "Migration 0046 `manual_case_entry`" paragraphs. None of the new tables is on the
§6 cascade list; `aslms_app` has no DELETE on any of them.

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
> - Index `ix_case_entries_department_created` (department_id, created_at); index `ix_case_entries_entry_group_id`
>   (entry_group_id) for the composite foreign key.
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
>   IS NOT NULL OR candidates <> '[]'::jsonb` (a `found` answer with several court rows names its candidates and no
>   case until the officer picks one).
> - Index `ix_case_entry_lookups_user_created` (user_id, created_at).
>
> Behaviour:
> - A save must name an unexpired, unused lookup of the same person, court and identity; the save sets `used_at`.
> - Never deleted.

> **`case_entry_matches`** (transaction, new). Link candidates (written from round 4). Columns:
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
> → insight_groups (id, kind) RESTRICT, CHECK `entry_group_kind = 'subject'`, partial index
> `ix_insight_case_facts_entry_group_id` (entry_group_id) WHERE entry_group_id IS NOT NULL. They are copied by the
> builder from `case_entries` (reader version 3).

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

Still deferred: PostgreSQL schemas per bounded context (DB_STANDARD §9, revisited with Phase 3).

Removed by `custody-workflow` (migration 0009, after checking they are empty): `requests`, `request_messages`,
`ref_request_kind`, the `request_status` enum and the `request_id` columns of `custody` and `custody_history`
(sending the file replaces requests, owner's rule of 7 Oct 2026).

> (design `manual-case-entry`, round 4, row 296 `manual-case-recheck`, no migration) No table or column is added. Round 4
> is the first writer of the 0046 columns `case_entries.recheck_next_at`, `recheck_count`, `last_recheck_at` and
> `last_recheck_outcome` (`found`, `found_held`, `not_found`, `input_error`) and of the link-candidate table's decision
> fields; a superseded candidate is reopened in place (status `open`, decision fields cleared) because
> `(entry_id, cnr)` is unique. `fetch_kind` `entry_recheck` (0046) is queued in the daily lane at priority 90. A
> District Court status batch's queue ref is `dc:<date>:<n>`.

### Bulk entry from a sheet (design `manual-case-entry`, round 6, row 298 `case-entry-import`, migration 0047)

A department's case register entered from an Excel sheet (decision 49): Check, Check the Court Records, Apply. The
workbook is scanned and read in memory and **never stored**: only its SHA-256, name and size and the parsed rows are
kept. Written only by `services/case_import.py` (and `case_entry.save` for `case_entries.import_row_id`). Neither
table is on the §6 cascade list; `aslms_app` has SELECT, INSERT and UPDATE, no DELETE.

> **`case_entry_imports`** (transaction, new). One row per sheet checked. Columns:
> - id (uuid v7 PK);
> - department_id (→ offices RESTRICT; the claiming department) and membership_id (→ user_memberships RESTRICT; the
>   membership that checked the sheet, whose user the court lookups run as);
> - file_sha256 (varchar 64 NOT NULL), file_name (varchar 200 NOT NULL) and file_bytes (integer NOT NULL);
> - row_count (integer NOT NULL; the data rows read);
> - status (`case_import_status`: `checked` / `looking_up` / `ready` / `applied` / `abandoned`);
> - plan_fingerprint (varchar 12 NULL; the fingerprint of the row states last written);
> - counts (jsonb NOT NULL; rows by state, and the apply's counts);
> - lookups_started_at (timestamptz NULL), applied_at (timestamptz NULL), abandoned_at (timestamptz NULL);
> - the actor snapshot (who checked the sheet);
> - created_at, updated_at.
>
> Checks and indexes: CHECK `ck_case_entry_imports_applied` (`(status = 'applied') = (applied_at IS NOT NULL)`);
> CHECK `ck_case_entry_imports_abandoned` (`(status = 'abandoned') = (abandoned_at IS NOT NULL)`); index
> `ix_case_entry_imports_department_created` (department_id, created_at). An import not applied within 7 days becomes
> `abandoned` (the 03:50 IST job `case-imports-abandon`). Trigger `set_updated_at`. Never deleted.

> **`case_entry_import_rows`** (transaction, new). One row per data row of the sheet. Columns:
> - id (uuid v7 PK);
> - import_id (→ case_entry_imports RESTRICT);
> - row_no (integer NOT NULL; the sheet row);
> - values (jsonb NOT NULL; parsed into the `case_entry_versions.values` shape, partial when the row has errors);
> - problems (jsonb NOT NULL DEFAULT '[]'; `{column, code, message}` items);
> - state (`case_import_row_state`: `error` / `ready` / `looking_up` / `found` / `not_found` / `unavailable` /
>   `not_covered` / `held_elsewhere` / `already_held` / `repeat_in_sheet` / `applied` / `skipped`);
> - lookup_id (→ case_entry_lookups RESTRICT, NULL) and found_case_id (→ cases RESTRICT, NULL);
> - confirm (boolean NOT NULL DEFAULT false; the row's court record ticked at apply);
> - entry_id (→ case_entries RESTRICT, NULL; the entry the apply saved);
> - created_at, updated_at.
>
> Checks and indexes: unique (import_id, row_no); CHECK `ck_case_entry_import_rows_applied` (`(state = 'applied') =
> (entry_id IS NOT NULL)`). Trigger `set_updated_at`. Never deleted.

0047 also adds the foreign key `case_entries.import_row_id → case_entry_import_rows` RESTRICT (with its index), the
`fetch_kind` value `entry_lookup` (queue ref `<import id>:<row no>`, request lane, priority 40) and two enum types,
`case_import_status` and `case_import_row_state`. `ref_permission`: `cases.enter_bulk` ("Enter Cases From a Sheet",
seed only, on for Department Administrators). Downgrade of 0047: refuses while any `case_entry_imports` row exists;
otherwise it drops the foreign key, the tables and the types; the `fetch_kind` value stays.

`cases.update_from_court` (design `data-collection-redesign`, round 4): Update Case From the Court, in Case Work; held by
default only by the Super Administrator; grantable; no table or column. The seed adds its `ref_permission` row and
the type-matrix rows (not granted for every type); the requests are audit rows `case.update_from_court_requested` and
`case.order_fetch_requested`, and the work is `fetch_queue` rows at the existing priority value 3 (`NOW_ONE`). No
migration (row 177); the case summary's `court_data` counts are read from existing `orders` and `order_pdf` rows.

### Authenticator app (design `totp-authenticator`, row 209, migration 0053)

An optional second sign-in method (decision 1): a login that switches the authenticator app on signs in with the app's
code only; every other login keeps the e-mailed code. The design names migration 0036; 0036 to 0052 were taken by
later rows, so it takes the next free number, 0053 (the design's own rule). Groups 0 and 1.

> **`ref_second_factor`** (reference; Group 0): code (PK, varchar 40), label varchar(120) NOT NULL, description text
> NULL, sort_order int NOT NULL default 0, is_active bool NOT NULL default true, created_at, updated_at. Seeded from
> `SecondFactor`: `email` ("E-mail Code", "A 6-digit code e-mailed to the login's address", 10) and `totp`
> ("Authenticator App", "A 6-digit code from an authenticator app on the person's phone", 20). Inserted by migration
> 0053 (`ON CONFLICT (code) DO NOTHING`) and the seed (labels on insert only). `otp_codes.method` → RESTRICT. A later
> SMS row adds `sms` (design `totp-authenticator`, decision 3).

> **`ref_ticket_kind`** (Group 0): + `authenticator_reset` ("Authenticator App Reset", "Reset a login's authenticator
> app after a lost phone; decided by the Super Administrator", sort 20), by migration 0053 and the seed.

> **`ref_permission`** (Group 0, seed only): + `admin.sign_in_security` ("Sign-In Security", "Choose which sign-in
> methods people may switch on (reserved to the Super Administrator).", module `admin`). Reserved like `admin.tickets`
> (`RESERVED_FUNCTIONS`): enabled for no type, never overridden; in the Administration group of `PERMISSION_GROUPS`.

> **`auth_settings`** (master, versioned; Group 1): id (uuid v7 PK), version integer NOT NULL UNIQUE, methods_enabled
> varchar(40)[] NOT NULL default '{}' (codes of optional methods in `ref_second_factor`; `email` is the base method,
> never listed), reason text NOT NULL (3–500), is_current boolean NOT NULL default false, valid_from timestamptz NOT
> NULL default now(), valid_to timestamptz NULL, created_at, updated_at, created_by, updated_by (→ users SET NULL).
> - CHECKs: `ck_auth_settings_current` (is_current = (valid_to IS NULL)); `ck_auth_settings_no_email` (NOT ('email' =
>   ANY(methods_enabled))); `ck_auth_settings_reason` (char_length(reason) BETWEEN 3 AND 500).
> - Index: partial unique `ix_auth_settings_current` (is_current) WHERE is_current.
> - Versioning: a save inserts a new version and closes the previous one. Values are never updated in place and rows
>   never deleted (as `scoring_settings`).
> - Validation: arrays cannot carry foreign keys, so the service validates each code against `ref_second_factor` and
>   the registry's available optional methods.
> - Defaults: an empty table means `{totp}`. Version 1 (`{totp}`, "Owner's decision of 30 Oct 2026") is inserted by
>   `aslms seed`.
> - Writer: only `services/second_factor.py` (decision 4). Switching a method off stops new set-ups only.
> - Grants: `aslms_app` SELECT / INSERT / UPDATE. `updated_at` trigger.

> **`user_authenticators`** (master; Group 1): id (uuid v7 PK), user_id (→ users RESTRICT; logins are never deleted),
> state (`authenticator_state` enum: `pending` / `active` / `ended`) NOT NULL, secret_ciphertext bytea NULL,
> secret_nonce bytea NULL (12 bytes), key_fingerprint char(8) NULL, algorithm varchar(10) NOT NULL default 'SHA1',
> digits smallint NOT NULL default 6, period_seconds smallint NOT NULL default 30, setup_expires_at timestamptz NULL,
> setup_attempts smallint NOT NULL default 0, confirmed_at timestamptz NULL, last_used_step bigint NULL, last_used_at
> timestamptz NULL, ended_at timestamptz NULL, end_reason (`authenticator_end_reason` enum: `abandoned` / `replaced` /
> `removed` / `reset_by_ticket` / `reset_by_cli`) NULL, ticket_id (→ admin_tickets RESTRICT) NULL, created_at,
> updated_at, created_by, updated_by (→ users SET NULL).
> - CHECKs:
>   - `ck_user_authenticators_secret`: (state = 'ended') equals each of secret_ciphertext IS NULL, secret_nonce IS
>     NULL and key_fingerprint IS NULL.
>   - `ck_user_authenticators_ended`: (state = 'ended') = (ended_at IS NOT NULL) AND (ended_at IS NULL) =
>     (end_reason IS NULL).
>   - `ck_user_authenticators_active`: state <> 'active' OR confirmed_at IS NOT NULL.
>   - `ck_user_authenticators_pending`: state <> 'pending' OR setup_expires_at IS NOT NULL.
>   - `ck_user_authenticators_ticket`: end_reason IS DISTINCT FROM 'reset_by_ticket' OR ticket_id IS NOT NULL.
>   - `ck_user_authenticators_params`: algorithm = 'SHA1' AND digits = 6 AND period_seconds = 30.
> - Indexes: partial uniques `ix_user_authenticators_one_active` (user_id) WHERE state = 'active' and
>   `ix_user_authenticators_one_pending` (user_id) WHERE state = 'pending'; plain `ix_user_authenticators_user_id`,
>   `ix_user_authenticators_ticket_id`.
> - A login with an `active` row signs in with the app only.
> - Secret: AES-256-GCM under `ASLMS_TOTP_KEY`, with associated data `aslms-totp:<id>`. It is wiped (NULL) when the
>   row ends.
> - Abandoned set-ups: a pending row past `setup_expires_at` is ended `abandoned` by the next setup and by the 5-minute
>   session sweep.
> - Never deleted (`aslms_app` SELECT / INSERT / UPDATE). `updated_at` trigger.
> - Writer: only `services/authenticators.py`.

> **`user_recovery_codes`** (derived; Group 1): id (uuid v7 PK), user_id (→ users RESTRICT), authenticator_id
> (→ user_authenticators RESTRICT), code_hash text NOT NULL (argon2id of the normalised 20-character code), created_at,
> ended_at timestamptz NULL, end_reason (`recovery_code_end_reason` enum: `used` / `replaced` / `authenticator_ended`)
> NULL, updated_at.
> - CHECK `ck_user_recovery_codes_ended`: (ended_at IS NULL) = (end_reason IS NULL).
> - Indexes: partial unique `ix_user_recovery_codes_live` (user_id) WHERE ended_at IS NULL; `ix_user_recovery_codes_user_id`,
>   `ix_user_recovery_codes_authenticator_id`.
> - Never deleted (`aslms_app` SELECT / INSERT / UPDATE). `updated_at` trigger.
> - The code itself is never stored, logged or audited (decision 11). Writer: only `services/authenticators.py`.

> **`otp_codes`** (derived) — one column, one change, one CHECK:
> - `method` varchar(40) NOT NULL default 'email' (→ `ref_second_factor` RESTRICT; index `ix_otp_codes_method`).
> - `code_hash` becomes NULL-able.
> - CHECK `ck_otp_codes_code_hash`: (method = 'totp') = (code_hash IS NULL).
> - A `totp` row is a sign-in or reset challenge with no sent code. The `id` is still the challenge id; `attempts`,
>   `expires_at` and `consumed_at` keep their meaning.
> - The resend wait and the hourly cap count only rows with `method <> 'totp'`.
> - The CASCADE to `users` is unchanged.

> **`user_sessions`** (derived) — one column: `signed_in_with` (`sign_in_proof` enum: `email_code` /
> `authenticator_code` / `recovery_code`) NULL (NULL for sessions opened before 0053). A session opened by a recovery
> code may replace the app without a current code (decision 12). `started_at` now reads "the code step (any method)".

> **`admin_tickets`** (transaction) — one CHECK and one index:
> - CHECK `ck_admin_tickets_authenticator_reset`: kind <> 'authenticator_reset' OR target_user_id IS NOT NULL.
> - Partial unique `ix_admin_tickets_one_open_authenticator_reset` (target_user_id) WHERE kind =
>   'authenticator_reset' AND status = 'open'.
> - Payload of the kind: `{user_id, reason}`. Result: `{authenticator_id, sessions_ended}`. `department_id` is the
>   target's primary-membership department, NULL for a State-tier login (the `ref_no` then on the State root code).

Enums, grants and downgrade: four new native enums `authenticator_state`, `authenticator_end_reason`,
`recovery_code_end_reason`, `sign_in_proof`. `aslms_app` gets SELECT / INSERT / UPDATE on `auth_settings`,
`user_authenticators` and `user_recovery_codes`; ALL to `aslms_owner`, SELECT to `aslms_readonly`. Every new FK is
RESTRICT, so the cascade list is unchanged. The downgrade refuses (raises) while any `user_authenticators` row, any
`otp_codes` row with `method = 'totp'` or any `authenticator_reset` ticket exists; otherwise it drops what 0053 added
and restores `code_hash NOT NULL`.

## Not carried over from the prototype's 56 tables
AI and knowledge-base tables (ai_jobs, research_*, document_chunks, chunk_embeddings, order_analyses,
order_directions, order_citations, issues, case_briefs, judgments_external, legal_instruments and
versions/sections), `assignments` (replaced by `recommendations` + `case_ownership`), `match_feedback`,
`court_outcomes`, `listing_reconciliations` (renamed), and the pgvector extension.
pgvector and two chunk tables return by the owner's case research plan of 12 Nov 2026 (design `research-index`,
migration 0042), for court information only. They are new tables, not the prototype's.
`order_sections` (design `order-sections`, owner's case research plan of 12 Nov 2026) is a new derived table, not the
prototype's `order_analyses` / `order_directions` / `order_citations`. Rules only, one row per order with the facts in
jsonb (migration 0038).
`research_case_vectors`, `ai_requests` and `case_summaries` (design `similar-and-summaries`, migration 0044) are new
tables, not the prototype's `case_briefs` or `ai_jobs`: a case vector is SQL arithmetic over held vectors (no model
call), a summary is a versioned, checked and audited AI output of court information only, and `ai_requests` is the
queue of people's requests. Migration 0044 creates the enum types `summary_subject` (`case`, `order`),
`summary_outcome` (`written`, `withheld`), `summary_trigger` (`claimed`, `new_order`, `source_changed`, `requested`,
`rewrite`), `ai_request_kind` (`case_summary`, `order_summary`) and `ai_request_state` (`waiting`, `running`, `done`,
`failed`); the case vectors reuse `research_retire_reason`. `job_runs.job` gains `ai_writer`, `source_failures.kind`
gains `ai_summary` (both free text), and `audit_log.action` gains `summary.requested`, `summary.written`,
`summary.rewrite_requested` and `assistant.similar_searched` (named in `AUDIT_ACTIONS`). `job_runs.counters` of job
`ai_writer` gains the key `case_waiting` (integer; design `summaries-no-court-wait`, row 326; JSON, no schema change);
from row 329 it is a gauge, the claimed cases held by the per-case wait at the row's time (design
`summaries-no-court-wait-followups`, decision 2).
`precedent_notes`, `precedent_note_versions` and `precedent_note_entries` (design `precedent-notes`, row 253,
migration 0048) are new tables: an officer's private precedent note on an issue, its versions (Write Again) and one
entry per court order read, written by the local chat model from that order's current reading only and checked
sentence by sentence. Migration 0048 creates the enum types `precedent_version_state` (`queued`, `searching`,
`writing`, `written`, `no_match`, `failed`) and `precedent_entry_state` (`written`, `withheld`, `not_relevant`,
`failed`, `stale`) and the trigger functions `aslms_precedent_note_touch` and `aslms_precedent_version_freeze`;
`order_kind` and `order_outcome` are reused. `audit_log.action` gains `precedent_note.requested` and
`precedent_note.written` (named in `AUDIT_ACTIONS`). An estimated 70 KB per 12-order version.

## As-built note: portal-ui-inbox-claim (row 102, 20 Oct 2026)
No migration and no table or column change. The visibility basis `transfer_in` is computed in `services/visibility.py` from `ownership_transfers` (status `requested`, receiving office): sight only, lost on decline or withdraw. `GET /inbox/mine` reads `case_ownerships`, `case_custody` and `ownership_transfers` read-only.

## As-built note: portal-ui-case-calendar (row 103, 20 Oct 2026)
No migration and no table or column change. `GET /me/calendar` (`services/calendar.py`, `my_calendar`) is read-only: it reads hearings from the case listings, custody rows (`action_due`: pending action other than `none` with a due date) and the next-date review queue (kind `confirm`), each ANDed with the server visibility rule. It writes nothing and is not audited.

## As-built note: portal-ui-dashboard-work (row 104, 21 Oct 2026)
No migration and no table or column change. `GET /dashboard/me` (`services/dashboard.py`) adds `headline`, `upcoming` and `attention`, all read-only: they read `case_custody`, `case_ownerships`, the case listings and the next-date review queue, each ANDed with the server visibility rule. They write nothing and are not audited.

## As-built note: order-sections (row 250, 15 Nov 2026, migration 0038)
`order_sections` (derived) is built as the table row in Group 6 says, by migration 0038: five enum types (`order_layout`, `order_outcome`, `order_section_flag`, `order_section_replace_reason`, and the existing `order_kind` reused), the partial unique index `ix_order_sections_current`, the trigger `order_sections_replace_once` (the 0035 pattern) and no DELETE grant. One deviation from the design's Data paragraph: `fk_order_sections_replaced_by_id_order_sections` is `DEFERRABLE INITIALLY DEFERRED`, because the old row names its successor in the update that frees the one-current-row slot, before the successor is inserted (design Deviation 8). `job_runs.job` gains `order_sections`; `source_failures.kind` gains `order_parse` (free text). `order_sections` is added to the derived list in `DB_STANDARD.md` section 0 (no version change).

## As-built note: storage-tidy-up (row 156, 26 Dec 2026, migrations 0049 and 0050)
As built by `storage-tidy-up` (migration 0049; revises 0048): `case_snapshots` gains `response_id` and `payload_key`,
`payload` becomes nullable (a Python None is SQL NULL: `JSONB(none_as_null=True)`), and two CHECKs are added; 0049
created them with doubled names (`ck_case_snapshots_ck_case_snapshots_payload_*`, the naming convention) and migration
0050 renames them to `ck_case_snapshots_payload_home` and `ck_case_snapshots_payload_key` (design Deviations 1). The trigger `napix_responses_frozen` (`aslms_forbid_change()` on
UPDATE of api, params_sha256, params, payload_sha256, payload, fetched_at) makes a stored answer unchangeable; only
`last_seen_at` moves. `cases.raw` and `orders.raw` are no longer written; they are emptied by `aslms ops storage-tidy`
where the value is verified inside a stored answer, and kept otherwise (each column carries a `COMMENT` saying so).
`causelist_entries.raw` of new rows holds only the parser fields without a typed column and any truncated original.
`ix_case_snapshots_case_id` and `ix_case_parties_name_normalised` are dropped. No compression or toast change (owner,
25 Oct 2026: no lz4 anywhere, no toast target). The downgrade restores every emptied value from `napix_responses` first.
No new grant, no new `ref_*` code; `job_runs.job` gains `storage-tidy` and `audit_log.action` gains
`system.storage_tidied` (named in `AUDIT_ACTIONS`).
