# NAPIX coverage addendum to the schema (1 Oct 2026 — for approval before migration 0001)

Rule (owner, 1 Oct): **every piece of information the NAPIX APIs provide is stored.** Two layers guarantee it:

1. **Verbatim.** Every JSON response is kept as the court sent it, once, in the derived table `napix_responses` (one
   row per distinct answer). `case_snapshots` is the case's history of its dossier and Current Status blocks: each row
   names the answer (`response_id`) and, for a Current Status block, its key in it (`payload_key`). A snapshot keeps
   its own `payload` only when no stored answer holds the block. PDFs go to `documents` (content-addressed). Nothing
   can be missed, even a field nobody documented, and a later column can always be back-filled from the stored
   payloads. *(Amended 25 Oct 2026 by design storage-tidy-up, owner approval; the 1 Oct text named
   `case_snapshots.payload` as the home of the dossier and Current Status.)*
2. **Typed.** Every path in `docs/specs/napix_field_inventory.md` (generated from the live samples by
   `aslms napix-fields`) has a table.column below. A unit test (`test_napix_coverage.py`, written with migration
   0001) reads the inventory and this file's tables and fails on any path without a home.

Inventory as of 1 Oct: 17 samples of 13 APIs, 230 path rows (a disposed and a pending dossier). Paths that the
inventory shows only as empty blocks (`iafiling`, `objections`, `transfer`, `writinfo`) get tables from the
e-Committee specifications (HC Open API v1.0 §6.1.6; eCourts Open API v1.3 §5.2.6 for the two blocks the HC spec
does not describe), marked 📄 = documented, not yet seen with data; the verbatim layer covers them meanwhile.

Conventions as in `DB_STANDARD.md`: UUID v7 keys, `class=` on every table, RESTRICT, court identifiers stored
exactly as issued, NAPIX date strings (`yyyy-mm-dd`, `''` for none) parsed to `date` with the text kept in the
payload.

## A. New and changed tables (relative to `schema.md`)

| Table | Class | Change |
|---|---|---|
| `napix_responses` | derived | **new**: `api`, `params_sha256`, `params` (the plain input string's key=value pairs as jsonb, no secrets), `fetched_at`, `payload_sha256`, `payload jsonb`, `token_verified`, `job_run_id`; unique (api, params_sha256, payload_sha256). One row per distinct response; a repeat with the same payload only bumps `last_seen_at`. |
| `high_courts` | master | **new**: `napix_state_code int UNIQUE` (18), `name` ("Gauhati High Court"); from the state master, which lists High Courts, not States. |
| `courts` | master | + `high_court_id` (→ high_courts), `napix_bench_no` (the bench master's `bench_id` 1–4), `name` = `bench_name` ("Principal Seat at Guwahati"). `state_code` dropped in favour of `high_court_id`. |
| `districts` | master | + `high_court_id`, `ecourts_code` (`dist_code`), `ecourts_name` (`dist_name`, eCourts spelling), `kind` (`district` / `agency` for CBI, NIA, C/O 99 APO — entered by the administrator, not guessed). `name` and `lgd_code` stay the LGD values; the two are linked by the administrator or by exact-name match. |
| `case_types` | master | `type_name` keeps the full master string (`"WA : Writ Appeal"`); + `short_name` ("WA"), `full_name` ("Writ Appeal") split on the first `:`; `aliases` as before. |
| `acts` | master | unchanged (`national_act_code`, `name` = `actname`). |
| `benches` | master | `bench_id` = the cause-list / dossier bench id (2048, 2068…), `judge_names` = `judge_name`; + `bench_name` ("Division Bench"), `bench_type_code` (int) from the dossier; `first_seen`, `last_seen`. |
| `causelist_bench_days` | transaction | **new**: (`court_id`, `list_date`, `bench_id`, `judge_names_as_listed`), unique on the three keys — which benches sat on which day, as Cause List Bench reported it. |
| `causelists` | transaction | `napix_causelist_id` = `causelist_id`; + `list_type_text` (`cause_list_type` trimmed, verbatim), `bench_label` (`bench`); `list_type` enum derived from the text. |
| `cases` | transaction | + `filing_no int`, `filing_year int` (from `fil_no`, `fil_year`; `filing_no_text` kept), `filing_case_type_text` (`type_name_fil`), `date_judgement_pronounced`, `date_judgement_reserved`, `bench_name`, `bench_type_code`, `coram_designation` (`desgname`), `category_code` (the leading number of `category_details.category`), `filing_state_code`, `filing_district_code` (`document_details.*`), `police_st_code`, `goshwara_no`, `main_matter_text`, `court_est_name`; existing columns receive the rest (table C). |
| `case_parties` | transaction | unchanged shape; `pet_name` / `res_name` = party 1, `*_extra_party.party_no{n}` = parties n; `has_legal_heir` from `pet_legal_heir` / `res_legal_heir`. |
| `case_advocates` | transaction | unchanged (`pet_adv`, `res_adv` as listed; counsel codes parsed). |
| `case_acts` | transaction | unchanged (`acts[].actname`, `acts[].section`; `act_id` by name/code). |
| `orders` | transaction | + `order_details` ("ORDER" / "JUDGEMENT"), `order_judge_name`, `date_judgement_pronounced`, `date_judgement_reserved`; `kind` derived (`interimorder[]` → interim, `finalorder[]` → final, `order_details = JUDGEMENT` → judgment). |
| `case_hearings` | transaction | + `hearing_date` (the dossier's `hearing_date`, distinct from `business_date`), `causelist_type`, `judge_designation` (`desgname` from Show Business), `case_number_text`, `short_order_text` (`short_order_det`); `purpose` = `purpose_of_listing`, `bench_text` = `judge_name`, `business_text` = `business`. |
| `case_applications` | transaction | 📄 `iafiling[]` (HC spec §6.1.6, `sr_no{n}`): `ia_number`, `ia_pet_name` → `party_name`, `ia_pend_disp` → `status` (P/D), `date_of_filing` → `filing_date`; unique (case_id, ia_number). Empty in every sample so far. |
| `case_objections` | transaction | 📄 `objections` (HC spec §6.1.6) is **one flat block, not a list**: `objection1`, `objection2`, … plus `scrutiny_date`, `objections_compliance_by_date`, `obj_reciept_date` (sic). One row per `objection{n}`: `seq`, `objection`, `scrutiny_date`, `compliance_by_date`, `receipt_date`; unique (case_id, scrutiny_date, seq). Empty (`[]`) in every sample so far. |
| `case_transfers` | transaction | 📄 **new**: `transfer[]` (`sr_no{n}`; documented only in the eCourts/DC spec §5.2.6, returned empty by the HC backend): `transfer_date`, `from_court_no_desgname` → `from_court_text`, `to_court_no_desgname` → `to_court_text`; unique (case_id, transfer_date, to_court_text). Not to be confused with the portal's own `ownership_transfers`. |
| `case_writ_info` | transaction | 📄 **new**: `writinfo[]` (`sr_no{n}`; DC spec §5.2.6: cases filed in an appellate court): `appellate_case_number`, `appellate_authority`; unique (case_id, appellate_case_number). Returned empty by the HC backend so far. |
| `case_links` | transaction | 📄 `link_cases[]` (HC spec §6.1.6, `sr_no{n}`: `filing_number`, `case_number`) joins the existing table as kind `linked` with `filing_number_text`, `case_number_text` (the CNR of the linked case is not given; resolved by case number when known). `null` in the spec sample; absent from the live samples. |
| `case_lower_courts` | transaction | unchanged (`lower_court_*` → appellate, `trial_lower_court_*` → trial). |
| `case_links` | transaction | unchanged; `main_matter_cino` → kind main_matter (`main_matter` text kept on `cases.main_matter_text`). |
| `case_snapshots` | derived | the case's dossier and status history, sha256-deduplicated; the block lives in `napix_responses` (design storage-tidy-up). |
| `fetch_queue` | derived | **new** (load-and-refresh pipeline, approved 1 Oct): `kind` (`masters` / `causelist_day` / `dossier` / `status_batch` / `order_pdf`; `party_search` from 0017; `search_rows` from 0019, ref a `napix_responses.id`, no NAPIX call, design `safety-fixes`), `ref` (date, CNR, order key, batch id or response id), `priority` smallint, `status` (`pending` / `running` / `done` / `failed` / `skipped`), `attempts`, `not_before`, `started_at`, `finished_at`, `last_error`, `job_run_id`; unique (kind, ref). The resumable work list every worker pulls from; `running` rows older than the stale limit are re-queued. Rows are never deleted (DB_STANDARD §6; a `done` row is the queue's dedupe and the console's count; design storage-tidy-up, decision 12). |
| `cases` (refresh flags) | transaction | + `dossier_stale boolean default false` (set when a Current Status block differs from the stored dossier; cleared by the next dossier apply). `last_full_refresh_at` and `last_status_refresh_at` already exist and serve as `dossier_fetched_at` / `status_checked_at`. `orders.download_status` already carries `pending` / `stored` / `failed` / `not_available`. |

## B. Masters and cause lists — path by path

| API | Path | Table.column |
|---|---|---|
| state_master | `state[].state_code` | `high_courts.napix_state_code` |
| | `state[].state_name` | `high_courts.name` |
| district_master | `[].dist_code` | `districts.ecourts_code` |
| | `[].dist_name` | `districts.ecourts_name` |
| bench_master | `benches[].bench_id` | `courts.napix_bench_no` |
| | `benches[].bench_name` | `courts.name` |
| | `benches[].est_code` | `courts.est_code` |
| case_type_master | `[].case_type` | `case_types.case_type_code` |
| | `[].type_name` | `case_types.type_name` (+ `short_name`, `full_name`) |
| act_master | `[].national_act_code` | `acts.national_act_code` |
| | `[].actname` | `acts.name` |
| causelist_bench | `[].bench_id` | `benches.bench_id`; `causelist_bench_days.bench_id` |
| | `[].judge_name` | `benches.judge_names`; `causelist_bench_days.judge_names_as_listed` |
| causelist_details | `[].bench` | `causelists.bench_label` |
| | `[].bench_id` | `causelists.bench_id` |
| | `[].causelist_id` | `causelists.napix_causelist_id` |
| | `[].cause_list_type` | `causelists.list_type_text` → `list_type` |
| show_causelist | *(PDF)* | `documents` (kind causelist) → `causelists.document_id`; rows → `causelist_entries` (parser) |
| overview | `overview, version, contact, license, uri_scheme, consumes, produces` | `napix_responses.payload` only (service description, used by the data-health check) |

## C. Search by CNR (dossier) and Current Status — path by path

| Path (dossier / status) | Table.column |
|---|---|
| `cino` | `cases.cnr` |
| `est_code`, `court_est_name` | `cases.court_id` (by est_code); `cases.court_est_name` |
| `case_type_id` | `cases.case_type_id` (by `case_types.case_type_code`) |
| `type_name_reg`, status `type_name` | `cases.case_type_text` |
| `type_name_fil` | `cases.filing_case_type_text` (+ `filing_case_type_id` by short name) |
| `fil_no`, `fil_year` | `cases.filing_no`, `cases.filing_year`, `cases.filing_no_text` |
| `reg_no`, `reg_year` | `cases.reg_no`, `cases.reg_year`, `cases.case_no_text` |
| `date_of_filing` | `cases.filing_date` |
| `dt_regis` | `cases.registration_date` |
| `date_first_list` | `cases.date_first_list` |
| `date_last_list` | `cases.last_hearing_date` |
| `date_next_list` | `cases.next_hearing_date`; `next_dates` (source current_status) |
| `purpose_name` | `cases.next_purpose` |
| `pend_disp` | `cases.status` (P → pending, D → disposed) |
| `date_of_decision` | `cases.disposal_date` |
| `disposal_type`, status `disp_nature` | `cases.disposal_type`, `cases.disposal_nature` |
| `date_filing_disp` | `cases.date_filing_disp` |
| `date_judgement_pronounced`, `date_judgement_reserved` | `cases.date_judgement_pronounced`, `cases.date_judgement_reserved` |
| `short_order` | `cases.short_order` |
| `reason_for_rej` | `cases.reason_for_rej` |
| `bench_id` | `cases.bench_id` (→ `benches`) |
| `bench_name`, `bench_type` | `cases.bench_name`, `cases.bench_type_code`; also `benches.bench_name`, `benches.bench_type_code` |
| `coram` | `cases.coram` |
| `desgname` | `cases.coram_designation` |
| `judicial_branch` | `cases.judicial_branch` |
| `category_details.category` | `cases.category` (text), `cases.category_code` (leading number) |
| `document_details.case_state_code`, `document_details.case_dist_code` | `cases.filing_state_code`, `cases.filing_district_code` (→ `districts.ecourts_code`) |
| `state_name`, `dist_name` | `cases.state_id` (→ `states` by name), `cases.district_id` (→ `districts.ecourts_name`) |
| `fir_no`, `fir_year`, `police_station`, `police_st_code` | `cases.fir_no`, `cases.fir_year`, `cases.police_station`, `cases.police_st_code` |
| `uniform_code` | `cases.uniform_code` |
| `goshwara_no` (status) | `cases.goshwara_no` |
| `main_matter`, `main_matter_cino` | `cases.main_matter_text`; `case_links` (kind main_matter, `to_cnr`) |
| `pet_name`, `res_name` | `case_parties` (role, party_no 1); `cases.petitioner_summary`, `cases.respondent_summary` |
| `pet_extra_party.party_no{n}`, `res_extra_party.party_no{n}` | `case_parties` (role, party_no n, name) |
| `pet_legal_heir`, `res_legal_heir` | `case_parties.has_legal_heir` (per side) |
| `pet_adv`, `res_adv` | `case_advocates` (side, name_as_listed, counsel_code); `cases.pet_advocate`, `cases.res_advocate` |
| `acts[].actname`, `acts[].section` | `case_acts.act_name_as_listed`, `case_acts.section` (+ `act_id`) |
| `interimorder[]` / `finalorder[]`: `order_no`, `order_date`, `order_details`, `order_judge_name`, `date_judgement_pronounced`, `date_judgement_reserved` | `orders` (kind, order_no, order_date, order_details, order_judge_name, date_judgement_pronounced, date_judgement_reserved); the PDF from Show Order → `documents` → `orders.document_id` |
| `historyofcasehearing[]`: `business_date`, `hearing_date`, `judge_name`, `purpose_of_listing`, `causelist_type` | `case_hearings` (business_date, hearing_date, bench_text, purpose, causelist_type) |
| `iafiling[]` 📄: `ia_number`, `ia_pet_name`, `ia_pend_disp`, `date_of_filing` | `case_applications` (ia_number, party_name, status, filing_date) |
| `objections` 📄: `objection{n}`, `scrutiny_date`, `objections_compliance_by_date`, `obj_reciept_date` | `case_objections` (seq, objection, scrutiny_date, compliance_by_date, receipt_date) |
| `transfer[]` 📄: `transfer_date`, `from_court_no_desgname`, `to_court_no_desgname` | `case_transfers` (transfer_date, from_court_text, to_court_text) |
| `writinfo[]` 📄: `appellate_case_number`, `appellate_authority` | `case_writ_info` |
| `link_cases[]` 📄: `filing_number`, `case_number` | `case_links` (kind linked, filing_number_text, case_number_text) |
| `category_details.sub_category` 📄 | `cases.sub_category` |
| `historyofcasehearing[].desgname` (DC spec only), `pet_adv_cd`, `res_adv_cd`, `pet_adv_bar_reg`, `res_adv_bar_reg`, `court_no`, `processes[]` (DC spec only) | not returned by the HC backend (absent from the HC spec and from every HC sample); if one ever appears it lands in `napix_responses.payload` and the coverage test flags it for a column. |
| `lower_court_name`, `lower_court_caseno`, `lower_court_dec_dt` | `case_lower_courts` (level appellate: court_name, case_no_text, decision_date) |
| `trial_lower_court_name`, `trial_lower_court_caseno`, `trial_lower_court_dec_dt` | `case_lower_courts` (level trial) |
| *(whole dossier / status block)* | `napix_responses.payload` (the case's block named by `case_snapshots.response_id` / `case_snapshots.payload_key`) |

## D. Show Business and the searches — path by path

| API | Path | Table.column |
|---|---|---|
| show_business | `case_number` | `case_hearings.case_number_text` |
| | `business_date` | `case_hearings.business_date` (match key with the case) |
| | `business` | `case_hearings.business_text` |
| | `short_order_det` | `case_hearings.short_order_text` |
| | `desgname` | `case_hearings.judge_designation` |
| case_search, party_name, advocate_name, filing | `establishment_name` | `courts.name` (confirmation only) |
| | `casenos[].cino` | `cases.cnr` (the case is created or found; the dossier is fetched on first sight) |
| | `casenos[].pet_name`, `casenos[].res_name` | `cases.petitioner_summary`, `cases.respondent_summary` |
| | `casenos[].reg_no`, `casenos[].reg_year`, `casenos[].type_name`, `casenos[].case_type_id` | `cases.reg_no`, `cases.reg_year`, `cases.case_type_text`, `cases.case_type_id` |
| | `casenos[].police_st_code`, `casenos[].uniform_code` | `cases.police_st_code`, `cases.uniform_code` |
| filing | `casenos[].fil_no`, `casenos[].fil_year` | `cases.filing_no`, `cases.filing_year` (filled only where empty; the dossier is authoritative; probe P5, 18 Oct 2026) |
| *(every response)* | | `napix_responses.payload` |

## E. Still open

- **Show Cause List is one PDF per (bench, causelist_id)**, not the court-wide file the website publishes (probe of
  1 Oct: bench 2048's Lawazima for 2025-01-06 is 2 pages; the website Lawazima PDF for the same day is 6 pages and
  covers every registrar bench). `causelists` therefore holds one row per bench list from NAPIX and one row per
  court-wide file from the website; `causelist_entries` dedupe across the two by (list_date, cnr, sr_no) in the
  reconciliation table, and the gateway serves past dates (2025-01-06 and 2025-06-02 both answered), so NAPIX is
  the source for the historical load and the website PDFs are the fallback only.

- The four empty blocks are now typed from the specifications (📄 rows above; HC Open API v1.0 §6.1.6, eCourts
  Open API v1.3 §5.2.6). The coverage test treats an inventory path that is empty in every sample as covered when
  its block has a 📄 table. The three PDFs were reviewed on 1 Oct; copy them to `docs/specs/pdf/` so the repository
  carries them (they are not committed yet).
- The Subscriber Manual v1.5 adds nothing to the schema; it confirms the token URL, the one-hour token and the
  `100 calls per hour` default plan shown on the subscription screen (the live header says 1000: the plan the
  gateway applies is to be read from `X-RateLimit-Limit`, not assumed).
- Search by Advocate Name and by Filing Number sampled on 18 Oct 2026 (design `search-court-advocate-filing`);
  Act, Advocate Bar Reg, Neutral Citation and Caveat are not sampled (not in the plan's usage map); when one is
  added, its paths join this file first.
- The rate-limit window: the remaining count was 948 at 12:52 and 994 at 12:56, so the window is short (minutes),
  not daily; `RateLimiter.window_seconds` stays 60 until measured.
  *(12 Oct 2026: superseded; the window is one hour, reset at a fixed minute of the hour and detected from
  `X-RateLimit-Remaining`; see `docs/napix_integration_notes.md` §6 and design `napix-window`.)*

Approval of this addendum (sections A–D) is what migration 0001 is written from, together with `schema.md`.

- **Act master keys (found 1 Oct 2026 while syncing the live master):** `national_act_code` is not unique
  (375 codes carry two to four different act names) and `actname` repeats under several codes; the natural key
  of `acts` is the pair `(national_act_code, name)` (4,652 distinct pairs in 4,677 rows, 25 exact repeats).
  Migration 0002 replaces the two single-column unique constraints with the pair. Names are stored
  HTML-unescaped (`&#039;` → `'`); the verbatim response keeps the original. `case_acts.act_id` is resolved by
  name only when the name is unique in the master.


## F. District Court (`dc-*`): approved by the owner on 6 Dec 2026, before migration 0045

Design `manual-case-entry` (approved 5 Dec 2026), finalised in round 1 (backlog row 293 `dc-client-live-check`,
6 Dec 2026). The rule of this addendum holds for the District Court too: every answer is kept verbatim
(`napix_responses`, the dossier and status blocks named by `case_snapshots`, PDFs in `documents`), and every documented or
observed path has a typed home below. Sources: the samples of row 222 (3 Nov 2026) and of round 1 (6 Dec 2026) in
`docs/specs/samples/dc/`, inventoried by `aslms napix-fields --dc` in `docs/specs/napix_dc_field_inventory.md`, and
the eCourts Open API Specification v1.3 (§5.2, §5.5, §5.6, §5.7, §9, §10, Annexure B). 📄 = documented, not yet seen
with data. `test_napix_coverage_dc` (in `test_napix_coverage.py`) fails on any inventory path without a row here.
The columns named are those of migration 0045 (design, "Migration 0045 `courts_and_forums`"); they do not exist
before round 2, so the test checks the paths only, not the columns.

Round 1 findings that shaped the rows (notes §10.3): the case-type codes are per establishment (60 codes shared by
`ASKM01` and `ASJR06`, 11 of them naming different types), every `type_name` of the master is `short : full`, the
search answers' `establishment_name` (`District Judge and Addl. Dist. Judges`) is not the court-complex master's
`court_est_name` for the same `ASKM01` (`District and Sessions Judge`), and `case_type_id` is null in every Current
Status row (3 of 3) while the dossier gives it.

**F.1 Masters**

| API | Path | Table.column |
|---|---|---|
| state | `state[].state_code`, `state[].state_name` | `states.dc_state_code`, `states.name` (by exact name; only Assam, 18, is kept) |
| district | `district[].dist_code`, `district[].dist_name` | `courts.dc_dist_code`, `courts.dc_dist_name`; `districts.dc_dist_code`, `districts.dc_dist_name` on an exact-name match only |
| court_complex | `[].court_complex_name` | `courts.court_complex_name` |
| | `[].establishment{n}.est_code` | `courts.est_code`, `courts.ref_code` (the case-number code of a district court is its `est_code`) |
| | `[].establishment{n}.court_est_name` | `courts.name` |
| casetype | `[].case_type`, `[].type_name` | `case_types.case_type_code`, `case_types.type_name` per court (`case_types.court_id`; the codes are per establishment), + `case_types.short_name`, `case_types.full_name` split on the first ` : ` as for the High Court |

**F.2 Search by CNR (dossier) and Current Status**

| API | Path | Table.column |
|---|---|---|
| cnr, current_status | `cino` | `cases.cnr` |
| | `est_code` | `cases.court_id` (by `courts.est_code`) |
| | `court_est_name`, `establishment_name` | `cases.court_est_name` (the first non-empty) |
| | `state_code`, `state_name` | `cases.state_id` (by `states.dc_state_code`), `cases.state_name_as_listed` |
| | `district_code`, `dist_name` | `cases.district_id` (by `districts.dc_dist_code`), `cases.district_name_as_listed` |
| | `case_type_id` | `cases.case_type_id` (by court and `case_types.case_type_code`; null in every Current Status row, so the dossier sets it) |
| | `type_name` | `cases.case_type_text` |
| | `reg_no`, `reg_year` | `cases.reg_no`, `cases.reg_year`, `cases.case_no_text` |
| | `fil_no`, `fil_year` | `cases.filing_no`, `cases.filing_year`, `cases.filing_no_text` |
| | `date_of_filing`, `dt_regis`, `date_first_list`, `date_last_list`, `date_next_list` | `cases.filing_date`, `cases.registration_date`, `cases.date_first_list`, `cases.last_hearing_date`, `cases.next_hearing_date` (+ `next_dates` with source current_status) |
| | `purpose_name` | `cases.next_purpose` |
| | `pend_disp` | `cases.status` |
| | `date_of_decision` | `cases.disposal_date` |
| | `disp_name`, `disp_nature` | `cases.disposal_nature` (`disp_name` in the dossier, `disp_nature` in Current Status) |
| | `date_filing_disp`, `reason_for_rej`, `goshwara_no` | `cases.date_filing_disp`, `cases.reason_for_rej`, `cases.goshwara_no` (`0` read as absent) |
| | `ci_cri` | `cases.ci_cri` (new) |
| | `court_no` | `cases.court_no` (new; text: an int in the dossier, a string in Current Status) |
| | `desgname` | `cases.coram_designation` |
| | `hide_pet_name`, `hide_res_name`, `hide_partyname_est` | `cases.hide_pet_name`, `cases.hide_res_name`, `cases.hide_party_names` (new) |
| | `fir_no`, `fir_year`, `police_station`, `police_st_code`, `uniform_code` | `cases.fir_no`, `cases.fir_year`, `cases.police_station`, `cases.police_st_code`, `cases.uniform_code` |
| | `pet_name`, `res_name`, `pet_legal_heir`, `res_legal_heir` | `case_parties` (role, party_no, name, has_legal_heir); `cases.petitioner_summary`, `cases.respondent_summary` |
| | `pet_extra_party`, `res_extra_party`: `party_no{n}` | `case_parties` (role, party_no, name) |
| | `pet_adv`, `res_adv` | `case_advocates` (side, name_as_listed, counsel code parsed); `cases.pet_advocate`, `cases.res_advocate` |
| | `pet_adv_bar_reg`, `res_adv_bar_reg` | `case_advocates.bar_reg_no` (and `advocates.bar_reg_no` when non-empty) |
| | `pet_adv_cd`, `res_adv_cd` | `case_advocates.court_adv_code` (new; `'0'` read as absent) |
| | `pet_extra_adv`, `res_extra_adv` | `case_advocates` (one row per name, the side as the key) when ever non-null (seen only as null, not in the spec); the verbatim layer meanwhile |
| | `acts[]`: `actname`, `section` | `case_acts` |
| | `historyofcasehearing[]`: `business_date`, `hearing_date`, `purpose_of_listing`, `desgname` | `case_hearings` (business_date, hearing_date, purpose, judge_designation) |
| | `interimorder[]`, `finalorder[]`: `order_no`, `order_date`, `order_details`, `order_judge_name` | `orders` (source `napix`) |
| | `processes[]`: `process_id`, `process_date`, `process_title` | `case_processes` (new) |
| | `objections`: `scrutiny_date`, `objections_compliance_by_date`, `obj_reciept_date`, `objection{n}` 📄 | `case_objections` |
| | `iafiling` 📄 (`ia_number`, `ia_pet_name`, `ia_pend_disp`, `date_of_filing`) | `case_applications` |
| | `link_cases` 📄 (`filing_number`, `case_number`) | `case_links` (kind linked) |
| | `transfer` 📄 (`transfer_date`, `from_court_no_desgname`, `to_court_no_desgname`) | `case_transfers` |
| | `writinfo` 📄 (`appellate_case_number`, `appellate_authority`) | `case_writ_info` |
| | `lower_court_name`, `lower_court_caseno`, `lower_court_dec_dt` | `case_lower_courts` (level appellate; a case number `0` is none) |
| | `main_matter_cino` | `case_links` (kind main_matter, `to_cnr`; 16 spaces is none) |
| | *(whole block)* | `napix_responses.payload` (the case's block named by `case_snapshots.response_id` / `case_snapshots.payload_key`) |

**F.3 Show Business, Show Order and the searches**

| API | Path | Table.column |
|---|---|---|
| show_business | `case_number`, `business_date`, `business`, `short_order_det`, `desgname` | `case_hearings.case_number_text` (zero-padded), `case_hearings.business_date`, `case_hearings.business_text`, `case_hearings.short_order_text`, `case_hearings.judge_designation` |
| order | *(PDF)* | `documents` (kind order) → `orders.document_id` |
| case_number, filing | `establishment_name` | confirmation only (shown beside `courts.name`; the two differ, so never matched by text) |
| | `casenos[].cino`, `casenos[].type_name`, `casenos[].pet_name`, `casenos[].res_name` | `cases.cnr`, `cases.case_type_text`, `cases.petitioner_summary`, `cases.respondent_summary` (filled only where empty), or `case_entry_matches.summary` on a re-check |
| case_number | `casenos[].reg_no`, `casenos[].reg_year` | `cases.reg_no`, `cases.reg_year` (filled only where empty; the dossier is authoritative) |
| filing | `casenos[].fil_no`, `casenos[].fil_year` | `cases.filing_no`, `cases.filing_year` (filled only where empty) |
| *(every response)* | | `napix_responses.payload` |

**F.4 District Court APIs this feature does not call** (homes assigned now; the columns come with the design that
first calls them in production, as §E did for Act, Advocate Bar Reg and Caveat)

| API | Path | Table.column |
|---|---|---|
| court_list | `court[].court_no`, `court[].desgname`, `court[].judge_name` | a `court_rooms` master (court_id, court_no, desgname, judge_name) |
| causelist | `desgname` | `causelists` (court_id, list_date, court_no, `ci_cri`) |
| | `cases[].sr_no`, `cases[].case_number`, `cases[].cino`, `cases[].est_code` | `causelist_entries` (sr_no, case_no_text, cnr; the court by `est_code`) |
| | `cases[].cause_title`, `cases[].main_advocate_names`, `cases[].purpose_name`, `cases[].urgent` | `causelist_entries` new `cause_title`, `advocates_text`, `purpose_text`, `urgent` |
| | `cases[].police_st_name`, `cases[].fir_no`, `cases[].fir_year`, `cases[].uniform_code` | `causelist_entries` new `police_station_text`, `fir_no`, `fir_year`, `uniform_code` |
| | `cases[].time_slot` 📄, `cases[].ias` 📄 | `causelist_entries` new `time_slot`; `ias` with the applications |
| advocate_causelist | `establishment_name` | confirmation only |
| | `casenos[].cino`, `casenos[].type_name`, `casenos[].reg_no`, `casenos[].reg_year`, `casenos[].pet_name`, `casenos[].res_name` | as F.3 |
| caveat_name and the other caveat APIs | (only 628 seen) | with row 225 |

Approval of this section is what migration 0045 (round 2) is written from, together with the design's
"Migration 0045" paragraphs, which go into `schema.md` first.
