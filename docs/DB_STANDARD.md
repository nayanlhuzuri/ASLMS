# ASLMS Database Standard (v1.6, 6 Dec 2026 — approved for execution)

Binding standard for every table, column, key and identifier in ASLMS v2 (`backend/`). It is written against
the database that exists today: migrations `0001_phase1_core`, `0002_ownership_unit`, `0003_phase2_workflow`,
49 application tables in `public`, documented in `docs/schema/phase1.md`. Where this document and
`docs/schema/phase1.md` disagree, this document wins and the schema document is updated in the same commit.
Where this document and the Plan (`docs/Legal_Case_Monitoring_Portal_Plan.docx`) disagree, the Plan wins and
the conflict is logged in `docs/claude_ASLMS_design_decisions.md` before anything is built.

Version history: v1.0/v1.1 (29 Sep) were drafted against the September prototype's 56-table schema and are
superseded; v1.2 maps the same decisions onto the real inventory. v1.3 (25 Oct 2026) amends §3: a case number carries
the court's code (`courts.ref_code`) instead of `GOA`, and records the owner's one-time renumbering of the
existing case numbers (design `case-ref-court-prefix`); §3a is new.
v1.4 (23 Nov 2026) adds §13, vector data (pgvector), and the derived tables `research_chunks` and
`research_embeddings` to §0 (design `research-index`, approved by the owner on 23 Nov 2026).
v1.5 (5 Dec 2026) adds `research_case_vectors` and `case_summaries` to the derived row and `ai_requests` to the
transaction row of §0, and one sentence to §13 on aggregate vectors kept current in place (design
`similar-and-summaries`, decision 31, approved by the owner on 26 Nov 2026).
v1.6 (6 Dec 2026) amends §0 rule 2 for courts without a NAPIX family (forums kept by the Super Administrator) and §3
for the case-number codes of district courts (their `est_code`), the Supreme Court (`SCI`) and forums (design
`manual-case-entry`, decisions 23 to 25, approved by the owner on 5 Dec 2026; migration 0045).

Sources: PostgreSQL community conventions; RFC 9562 (UUID v7); RFC 3339 / ISO 8601; MeitY *Metadata and
Data Standards* (MDDS); Local Government Directory (LGD) codes; the eCourts CNR; eOffice file numbering as
used in the Assam Secretariat.

---

## 0. Table classes

Every table is one of four classes. The class is declared in the table's `COMMENT ON TABLE` as
`class=<reference|master|transaction|derived>` and as `__table_class__` on the model. It fixes who may write
the table and how it is filled. This is the master-table / transaction-table separation used across NIC and
State systems, under PostgreSQL naming (plain plural nouns; `ref_` prefix for code sets; no `_master` suffix —
decision closed with the owner, 29 Sep).

| Class | Tables today | Written by |
|---|---|---|
| **Reference** (`ref_*`) | new in this milestone (§7) | `aslms seed` (upsert on `code`); administrators edit labels only |
| **Master** | `offices`, `users`, `courts`, `benches`, `case_types`, `counsel_codes`, `office_name_patterns`, `office_keywords`, `office_watchlist`, `user_notification_preferences`; new: `designations`, `states`, `districts`, `acts`, `advocates` | administration screens (organisation masters) or the `master_sync` job (court masters) |
| **Transaction** | `cases`, `case_parties`, `case_advocates`, `case_hearings`, `case_acts`, `case_links`, `causelists`, `causelist_entries`, `causelist_reconciliations`, `recommendations`, `case_ownership`, `ownership_transfers`, `documents`, `document_text`, `orders`, `next_dates`, `alerts`, `requests`, `request_messages`, `case_stages`, `case_notes`, `case_note_attachments`, `custody`, `assistant_conversations`, `assistant_messages`, `ai_requests`, `precedent_notes`, `precedent_note_versions`, `precedent_note_entries`; new: `case_applications`, `case_lower_courts`, `case_objections` | users, the daily cycle, the scoring engine |
| **Derived / log** | `events`, `audit_log`, `custody_history`, `case_snapshots`, `case_office_scores`, `notifications`, `digests`, `otp_codes`, `refresh_tokens`, `job_runs`, `napix_call_log`, `source_failures`, `master_sync_runs`, `sourcetrace_ingestions`, `order_sections`, `insight_case_facts`, `research_chunks`, `research_embeddings`, `research_case_vectors`, `case_summaries` | system only; logs are INSERT-only, derived rows are regenerable |

Rules that follow from the class:
1. A transaction never stores a master value as free text once a master exists (`users.designation` →
   `designation_id`; `case_acts.act_name` → `act_id` with `act_name_as_listed` kept; `case_advocates.name` →
   `advocate_id` nullable with `name_as_listed` kept).
2. Court masters with a NAPIX family are synced, never typed (`master_sync`), keyed by the court's own code, never
   deleted on sync; rows absent upstream get `is_active=false`, `deactivated_at`. Rows without one (`courts` with
   `napix_family IS NULL`: the Supreme Court, tribunals and other forums, and their `case_types` with `source =
   admin`) are kept by the Super Administrator (`admin.courts`, audited) and the seed, have no `est_code` and are
   deactivated, never deleted (v1.6). A district court row always has the `dc` family: no one types a district court.
3. Organisation masters are versioned: `offices` and `designations` gain `valid_from` / `valid_to`.
4. Masters are deactivated, never deleted. The four `DELETE` endpoints in `api/routers/admin.py`
   (codes, patterns, keywords, watchlist) become deactivation.
5. Master rows carry their external identifier as a UNIQUE column: `lgd_code` on `states`/`districts`,
   `case_type_code` / `bench_id` / `est_code` on court masters, Secretariat `code` on `offices`.

## 1. Naming

Already followed by the current schema and kept: lower snake_case; plural table names; `id` primary key;
`<entity>_id` foreign keys with a role prefix when an entity is referenced twice (`from_office_id`,
`to_office_id`); `is_`/`has_` booleans; `_at` instants; `_date` for court dates; `_by` actors; constraint
names only from `NAMING_CONVENTION` in `db/base.py`. Additions: `ref_` prefix for code-set tables;
Postgres enum types stay named as today.

## 2. Primary keys

```
id uuid PRIMARY KEY DEFAULT uuid_generate_v7()
```
UUID v7 (RFC 9562), time-ordered. Generated by the SQL function `uuid_generate_v7()` (Appendix A) as the
server default — replacing `gen_random_uuid()` in `db/base.py::uuid_pk()` — and by `uuid6.uuid7()` when the
application needs the id before flush. Business identifiers (CNR, `est_code`, `code`, email) are UNIQUE
columns, never keys. `custody.case_id` and `document_text.document_id` stay as 1:1 primary keys (they are
the parent's id, not a new identity). Lookup tables use `code` as their key (§7).

Derived arrays of office ids carry no foreign key: PostgreSQL has none on array elements. The one case is
`insight_case_facts.named_title_department_ids` and `named_counsel_department_ids` (design `state-insights`,
decision 13): offices are never deleted (every FK to `offices` is RESTRICT; offices are deactivated), the builder
writes only Department-tier office ids, and a database test checks every stored id against `offices`.

## 3. Reference numbers (`ref_no`)

Records people quote carry `ref_no varchar(40) NOT NULL UNIQUE` in the Secretariat's pattern:

```
ASLMS/<OFFICE>/<TYPE>/<YYYY>/<NNNNNN>      e.g. ASLMS/GHC/CASE/2026/001842, ASLMS/EDU/NOTE/2026/000042
```
`OFFICE` is the code of the allocating office, from `offices.code`. For `TYPE = CASE` it is instead the
**court's code**, `courts.ref_code` of the case's court: `GHC` for the Gauhati High Court; for a district court
establishment its NAPIX `est_code` (`ASLMS/ASKM01/CASE/2026/000001`), written by the masters sync, the court's own
identifier, never one ASLMS makes up (an establishment whose code equals an office or another court's code is
skipped and reported); `SCI` for the Supreme Court of India (seed); for each forum the code the Super Administrator
gives it (2 to 10 capitals or digits, starting with a letter, not `GOA`, equal to no office or court code), which
cannot change once a case uses it (v1.6). The court's code is used however the
case is created: cause list, dossier, court search, watchlist, data load or department discovery. `TYPE`
comes from `ref_record_type`. There is one sequence per (code, type, year) in `ref_sequences` (Appendix C);
its column `office_code` holds the office code, or the court code for `CASE`. A `ref_no` is at most 40
characters. **A number is allocated once at insert and never changed: not on claim, transfer or merge.** The
only exception was the owner's one-time renumbering of 25 Oct 2026 (design `case-ref-court-prefix`). On
development data, `ASLMS/GOA/CASE/<YYYY>/<NNNNNN>` became `ASLMS/GHC/CASE/<YYYY>/<NNNNNN>` with the same year
and number. The API still accepts the old numbers (§3a). The API accepts a `ref_no` wherever it accepts an `id`
(`resolve_case_ref` accepts an `id`, a `ref_no`, an old `GOA` case number or a CNR).

| TYPE | table | allocating office |
|---|---|---|
| `CASE` | cases | the court's code (`courts.ref_code`) |
| `REQ` | requests | `from_office_id` |
| `NOTE` | case_notes | author's office |
| `DOC` | documents where `doc_group in (court_filing, internal)` | uploader's office |
| `TRF` | ownership_transfers | `from_office_id` |
| `NXT` | next_dates where `source = manual` | reviewer's office |
| `ALR` | alerts | `GOA` |
| `GRQ` | general_requests | the requester's department, `GOA` when none (design `general-requests`) |

An office code may not equal a court code (`services/offices.py`).

**§3a Old case numbers.** A case number of the form `ASLMS/GOA/CASE/<YYYY>/<NNNNNN>`, in the slash or dash form,
names the case `ASLMS/GHC/CASE/<YYYY>/<NNNNNN>`. Every `GOA` case number ever issued was a Gauhati High Court case.
No `GOA` case number is allocated again (CHECK `ck_cases_ref_no_court`).

Court identifiers (CNR, `case_no_text`, `order_no`, `napix_causelist_id`) are stored exactly as issued.

## 4. Timestamps

Unchanged from today: `timestamptz` in UTC, IST in the API; court dates as `date`; `created_at` everywhere,
`updated_at` on mutable tables. Addition: `updated_at` maintained by a `set_updated_at()` trigger
(Appendix B) on every mutable table, so direct SQL is covered.

## 5. Audit columns

The existing `ActorSnapshotMixin` (`actor_user_id`, `actor_name`, `actor_designation`, `actor_office_code`)
is the standard and stays. Additions: `created_by` / `updated_by` (FK `users.id`, `ON DELETE SET NULL`,
NULL for system writes) on every master and transaction table users can write that does not already carry an
actor snapshot. `audit_log` unchanged.

## 6. Deletion and retention

Rows of legal significance are never deleted: cases and all `case_*`, causelists and entries,
recommendations, ownership, transfers, documents, orders, next_dates, alerts, requests, stages, notes,
custody, events, audit.

* Every FK to those tables is `ON DELETE RESTRICT`. Today 41 FKs cascade (20 to `cases`, 7 to `users`,
  5 to `offices`, 2 each to `documents`, `courts`, `causelists`, 1 each to `requests`, `case_notes`,
  `assistant_conversations`, `alerts`). After this milestone CASCADE remains only on: `otp_codes`,
  `refresh_tokens`, `user_notification_preferences` (→ users), `notifications`, `digests` (→ alerts/users),
  `case_office_scores` (→ cases; recomputed), `causelist_reconciliations` (→ causelists), `document_text`
  (→ documents), `sourcetrace_ingestions` (→ documents), `assistant_messages` (→ conversations),
  `napix_call_log` (→ job_runs). `uuid_fk()` default changes from `CASCADE` to `RESTRICT`.
* Lifecycle is state, not deletion: `case_ownership.status`, `recommendations.status`, `requests.status`
  already do this; add `archived_at` to `documents`, `closed_at` to `cases` (set on disposal + owner
  closure), `withdrawn_at` where a user can retract.
* `services/cases.py` line ~411 (`session.query(CaseParty)…delete()`) becomes an upsert on
  `(case_id, role, party_no)`; rows absent from the new dossier get `is_current=false`.
* Retention beyond the operational window (proposal: 10 years after closure; policy owner to confirm) is a
  move to `archive.*`, never DELETE. `napix_call_log` pruning (already planned) is the one exception and is
  a log, not a record.

## 7. Code sets: what becomes a lookup table

The schema uses 55 Postgres enum types. They stay for machine states. Eight sets that users see as labels,
filter on, or that an administrator may need to extend without a release become `ref_*` tables:

| today (enum) | becomes | why |
|---|---|---|
| `user_role` | `ref_role` | labels on screens, per-role descriptions |
| `office_kind` | `ref_office_kind` | Secretariat may add kinds (board, corporation) |
| `case_stage` (17 values) | `ref_case_stage` (+ `sort_order`, `phase`) | departments see the lifecycle as an ordered list |
| `request_kind` | `ref_request_kind` | extensible |
| `note_kind` | `ref_note_kind` | extensible |
| `doc_type` (13 values) | `ref_doc_type` (+ `doc_group`) | the filing vocabulary grows |
| `alert_kind` | `ref_alert_kind` (+ default severity, label) | admin-tunable |
| `event_type` | `ref_event_type` (+ timeline label, icon key) | timeline labels live in data, not code |

plus `ref_record_type` (§3). Shape:
```
ref_<set> (code varchar(40) PK, label varchar(120) NOT NULL, description text, sort_order int NOT NULL DEFAULT 0,
           is_active bool NOT NULL DEFAULT true, created_at, updated_at)
```
Business columns become `varchar(40) NOT NULL REFERENCES ref_<set>(code)`. The Python enums are kept as
constants (their values are the codes) so type hints and tests are unchanged; `seed` upserts one row per
member. The remaining 47 enum types (statuses, sources, channels, scan states…) stay native.

A reference-data migration writes its audit rows and events through `aslms/db/migration_audit.py`, so that a
re-application after a downgrade is recorded once and raises its events again.

## 8. Roles and grants

| Role | Use | Rights |
|---|---|---|
| `aslms_owner` | migrations | all |
| `aslms_app` | API, workers | SELECT/INSERT/UPDATE on master and transaction tables; INSERT only on logs; DELETE only on the §6 cascade list; no DDL |
| `aslms_readonly` | Grafana, reports, State-tier dashboards | SELECT |

The existing `aslms_forbid_change()` append-only triggers stay. `docker-compose*.yml`, `infra/` and
`.env.example` gain `DATABASE_URL` for `aslms_app` and `ASLMS_MIGRATE_URL` for the owner.

## 9. Schemas — deferred (revised recommendation)

v1.1 proposed PostgreSQL schemas per bounded context. With a live Next.js portal, Grafana dashboards,
pgbouncer and 70 tests all addressing `public`, the move costs more than it returns now. Decision: stay in
`public`, carry the class in `COMMENT ON TABLE` (§0), and revisit schemas when the District Court (Phase 3)
tables land. Only `archive` is created, on first use.

## 10. NAPIX dossier coverage (what is added)

`napix_responses.payload` keeps every answer verbatim, referenced from `case_snapshots` (amended 25 Oct 2026, design storage-tidy-up), so nothing is lost. Already modelled:
`case_hearings`, `case_acts`, `case_links`, `case_parties`, `case_advocates`, `orders`, `case_types`,
`benches`, `category`, `judicial_branch`, `coram`. Added by this milestone:

| NAPIX block / field | Table or column (new) | Unique key |
|---|---|---|
| `iafiling{}` | `case_applications` (ia_number, party_name, status, filing_date) | (case_id, ia_number) |
| `lower_court_*`, `trial_lower_court_*` | `case_lower_courts` (level appellate\|trial, court_name, case_no_text, decision_date) | (case_id, level) |
| `objections{}` | `case_objections` (objection, scrutiny_date, compliance_by_date, receipt_date) | (case_id, scrutiny_date) |
| `acts{}` → master | `acts` (national_act_code UNIQUE, name); `case_acts.act_id` | |
| `state_name`, `dist_name` | `states`, `districts` (LGD-coded); `cases.state_id`, `cases.district_id` | |
| `date_first_list`, `type_name_fil`, `disposal_type`, `short_order`, `date_filing_disp`, `reason_for_rej`, `sub_category`, `fir_no`, `fir_year`, `police_station` | columns on `cases` (`filing_case_type_id` FK; `police_station` text until the DC master exists) | |
| `pet_legal_heir`, `res_legal_heir` | `case_parties.has_legal_heir` | |

`integration/napix/hc.py` (typed calls) and `services/cases.py` (dossier apply) map the blocks; a recorded
sample dossier in `tests/fixtures/` drives the test.

## 11. Conformance plan (Milestone "DB-1"), one commit per step

The database is emptied (`docker compose down -v`); the owner confirmed the 49,568 cases / 126,036 entries
are test data. Migrations 0001–0003 are **replaced** by a single new `0001_core` (fresh history, as the
repository did on 25 Sep), because rewriting keys and enums on three stacked migrations is more error-prone
than regenerating once. `docs/schema/phase1.md` is renamed `docs/schema/schema.md` and updated to match.

1. `db/base.py`: `uuid_pk()` → `uuid_generate_v7()`; `uuid_fk()` default `RESTRICT`; `RefNoMixin`,
   `CreatedByMixin`, `MasterMixin` (`is_active`, `deactivated_at`, `valid_from`, `valid_to`),
   `__table_class__`. `pyproject.toml`: add `uuid6`.
2. `domain/reference.py`: the nine `ref_*` tables and `ref_sequences`; `services/refno.py::allocate_ref_no`.
   `domain/org.py`: `designations`. `domain/cases.py`: `states`, `districts`, `acts`, `advocates`,
   `case_applications`, `case_lower_courts`, `case_objections`, new `cases` columns, `ref_no`.
3. Swap the eight enum columns for `ref_*` FKs; `ref_no` on the §3 tables; `closed_at` / `archived_at` /
   `withdrawn_at`; `has_legal_heir`; `is_current` on parties/advocates.
4. Regenerate `alembic/versions/0001_core.py` (delete 0001–0003); add `uuid_generate_v7()`,
   `set_updated_at()` + triggers, the existing append-only triggers, roles and grants, `COMMENT ON TABLE`
   for every table. `alembic upgrade head` → `downgrade base` → `upgrade head`.
5. `seed`: upsert `ref_*` from the enums; `designations`; Assam `states`/`districts` from LGD; `demo_seed`
   updated.
6. **Rewire** (§12) — the working code.
7. Tests (§12) and docs: `docs/schema/schema.md`, `README.md`, `CLAUDE.md` (current-state block),
   `docs/operations.md` (roles, `DATABASE_URL`), decisions log entry.

## 12. Rewiring checklist and acceptance gate

### 12.1 Code that must change

| File | Change |
|---|---|
| `services/cases.py` | `resolve_case_ref(id\|ref_no\|cnr)`; party replace → upsert + `is_current`; dossier apply fills the §10 tables and columns; case creation allocates `ref_no` (`GOA`, `CASE`) |
| `services/causelists.py`, `jobs/tasks.py` (daily cycle) | cases created from entries get `ref_no`; nothing else changes |
| `services/ownership.py` | transfers get `ref_no` (`TRF`); no deletes |
| `services/workflow.py`, `services/notes.py` | requests → `REQ`, notes → `NOTE`; `case_stage` / `request_kind` / `note_kind` written as codes (values unchanged) |
| `services/documents.py` | uploads in `court_filing` / `internal` get `ref_no` (`DOC`); `archived_at` instead of any delete |
| `services/alerts.py`, `services/notifications.py` | alerts get `ref_no` (`ALR`); `alert_kind` via `ref_alert_kind` |
| `services/admin.py`, `api/routers/admin.py` | the four `DELETE` endpoints deactivate (`is_active=false`, `deactivated_at`) and return the row; `designations` CRUD; `ref_*` label editing |
| `services/events.py`, `services/dashboard.py`, `services/reports.py` | `event_type` codes unchanged; timeline labels read from `ref_event_type` |
| `api/deps.py`, `api/routers/cases.py`, `api/present.py`, `api/schemas.py` | `{case_ref}` path parameter resolves id / ref_no / CNR; every case, request, note, document, transfer, alert response includes `ref_no` |
| `integration/napix/hc.py` | typed mapping of `iafiling`, `lower_court_*`, `objections`, legal-heir flags, the new scalars |
| `integration/napix/masters.py`, `jobs/schedules.py` | `master_sync` also fills `states`, `districts`, `acts` (act master API) |
| `frontend/` | show `ref_no` on case header, inbox rows, request and note cards; search accepts `ref_no`; admin "delete" buttons become "deactivate" |
| `infra/grafana/`, `infra/backup/` | dashboards unchanged (still `public`); backup script adds the two roles |
| `tests/` | update the existing tests for renamed columns and RESTRICT semantics; new: `test_refno.py` (format; per office/type/year; two concurrent sessions get distinct numbers), `test_restrict.py` (deleting a case with a note raises `IntegrityError`; deactivating a counsel code keeps its scores), `test_dossier_tables.py` (recorded dossier → all §10 tables; idempotent on re-apply; party upsert keeps history), `test_ref_tables.py` (every enum member has a row after seed; a code not in `ref_*` is rejected) |

### 12.2 Acceptance gate (all, in order; paste the outputs of 4, 5, 7 and 8)

1. `docker compose down -v && docker compose up -d postgres redis`.
2. `alembic upgrade head` → `alembic downgrade base` → `alembic upgrade head`.
3. `aslms seed` twice; the second run inserts 0 rows. `ref_*` row counts equal the enum sizes.
4. `SELECT tc.table_name, rc.delete_rule FROM information_schema.referential_constraints rc JOIN
   information_schema.table_constraints tc USING (constraint_name) WHERE rc.delete_rule='CASCADE' ORDER BY 1`
   lists only the §6 cascade tables.
5. **Baseline reproduction.** Before step 1, record how the current test data was produced (`aslms backfill`
   over which local PDFs and dates, or `demo_seed`) and the counts: cases, causelist_entries, recommendations
   by band, unclaimed-pool size. After the rebuild, run the same ingestion; every count must match
   (49,568 cases / 126,036 entries if the same range is used). Any drift is a regression to explain, not a
   new baseline.
6. Every case has a `ref_no` matching `^ASLMS/GOA/CASE/\d{4}/\d{6}$`, unique, gap-free within the run.
7. Re-run step 5's ingestion; every table's row count is unchanged (idempotency).
8. `pytest -q` green (the existing 70 plus the new files); `ruff check aslms` clean; `npm run build` in
   `frontend/` succeeds.
9. API smoke as `aslms_app`: sign-in, `GET /api/cases/{ref_no}`, `GET /api/cases/{cnr}`, inbox, claim,
   a request, a note, an upload; then `DELETE` on a mapping code returns the deactivated row and the
   database still holds it.
10. `\dt+` shows a `class=` comment on every table; `psql` as `aslms_app` cannot `DELETE FROM cases`.

Only after 1–10: tag `v0.3.0-db-standard`, append the decisions log, resume the Plan's build order.

## 13. Vector data (pgvector)

Added by v1.4 (design `research-index`, migration 0042).

- Vectors are derived data only. They are made from court information only (court orders as read by
  `order_sections`, and court-public case fields), never from notes, file remarks, internal documents or drafts.
- They are made by the local Ollama model through `backend/aslms/integration/ollama/` and stored by PostgreSQL's
  `vector` extension (pgvector, pinned in `infra/postgres/Dockerfile` and in CI, the same build).
- The column is `halfvec` without typmod, with a `dims` column and CHECK `vector_dims(embedding) = dims`. One HNSW
  partial expression index exists per dimension in use (`halfvec_cosine_ops`, `m = 16`, `ef_construction = 64`).
- Every vector records the model's name, digest and key, and the SHA-256 of the exact input. A changed model is a new
  key, never an overwrite. Vectors are never deleted; they are retired.
- An aggregate vector computed in SQL from current vectors, with no model call, may be kept current in place; it
  records the fingerprint of its inputs and is retired, never deleted, when its model key or case ends (v1.5,
  `research_case_vectors`, design `similar-and-summaries`).
- Vectors are bound as text literals. The backend holds no vector or model library.
- Search settings are `SET LOCAL` only (PgBouncer).
- A table keyed by a content hash may join another by that hash without a foreign key, when it also carries a
  RESTRICT foreign key to the row it was first made for (`research_embeddings.first_chunk_id`).

---

## Appendix A — `uuid_generate_v7()` (PostgreSQL 16)

```sql
CREATE OR REPLACE FUNCTION uuid_generate_v7() RETURNS uuid
LANGUAGE sql VOLATILE PARALLEL SAFE AS $$
  SELECT encode(
    set_bit(set_bit(
      overlay(uuid_send(gen_random_uuid())
              placing substring(int8send((extract(epoch from clock_timestamp())*1000)::bigint) from 3)
              from 1 for 6),
      52, 1), 53, 1), 'hex')::uuid;
$$;
```
PostgreSQL 18: replace the body with native `uuidv7()`.

## Appendix B — `set_updated_at()`

```sql
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN NEW.updated_at = now(); RETURN NEW; END $$;
CREATE TRIGGER <table>_updated_at BEFORE UPDATE ON <table> FOR EACH ROW EXECUTE FUNCTION set_updated_at();
```

## Appendix C — reference-number allocation

```sql
CREATE TABLE ref_sequences (
  office_code varchar(20) NOT NULL,
  record_type varchar(10) NOT NULL REFERENCES ref_record_type(code),
  year        smallint    NOT NULL,
  last_value  integer     NOT NULL DEFAULT 0,
  PRIMARY KEY (office_code, record_type, year)
);
```
```python
def allocate_ref_no(session: Session, office_code: str, record_type: str, when: datetime | None = None) -> str:
    year = (when or now_ist()).year
    n = session.execute(text("""
        INSERT INTO ref_sequences (office_code, record_type, year, last_value) VALUES (:o, :t, :y, 1)
        ON CONFLICT (office_code, record_type, year)
        DO UPDATE SET last_value = ref_sequences.last_value + 1
        RETURNING last_value"""), {"o": office_code, "t": record_type, "y": year}).scalar_one()
    return f"ASLMS/{office_code}/{record_type}/{year}/{n:06d}"
```
The `INSERT … ON CONFLICT … RETURNING` form locks one sequence row, so concurrent allocations serialise
there and never on the business table. Gaps are allowed (a rolled-back transaction consumes a number);
duplicates are not.
