# Report: District Court client and search live check (row 293, `dc-client-live-check`)

Round 1 of 6 of design `docs/design/manual-case-entry.md` (approved by the owner on 5 Dec 2026), decision 56 with the
11th call of `napix-window-per-family` decision 2. Built on `feature/dc-client-live-check`. No migration, no table, no
application path that calls the District Court.

## What was built
- **`backend/aslms/integration/napix/dc.py`**, `NapixDistrictCourt(client, state_code)` on the shared `NapixClient`
  (one token, one encryption, one recorder, the District Court rate state of row 224): `state_master`,
  `district_master`, `court_complexes`, `court_list`, `case_type_master`, `case_by_cnr`, `current_status` (at most
  300 CNRs), `show_business`, `show_order`, `search_case_number` and `search_filing`. Paths exactly as the gateway stubs
  in `docs/specs/napix/dc/` (a test compares them), input strings in the order of the eCourts Open API Specification
  v1.3, wrapper keys read as observed (`court`, `cases{n}`, `casenos`, `casetype{n}`).
- **`client.py`**: an answer other than 200, 401, 404, 429 and 5xx with a `{"status": …}` body is decrypted before
  raising: 600 and 628 → `NapixNotFound`; 603–608, 619, 620, 623 → `NapixInputError`; any other status →
  `NapixProtocolError` naming it. The decrypted block is kept on the call; a body without a status stays a protocol
  error as before. The token-mismatch warning names the family. `NAPIX_STATUS` gains 619, 620 and 623 (604, 605 and
  606 were already there), with their meanings in `services/napix_reference.py`.
- **Settings** `NAPIX_DC_STATE_CODE` (18) and `NAPIX_DC_STATUS_BATCH` (250, from the batch the check showed), in
  `config.py` and `.env.example`; nothing reads them before round 4.
- **The probe** `backend/tools/dc_probe.py` (rewritten from row 222's): the built-in plan `round1`, one call at a time
  through `NapixDistrictCourt` with retries off, each attempt written to `napix_call_log` at once in its own session
  (the run stops if a row cannot be written), the real District Court counts in their own window (row 222's NULL
  one-off removed), both quota windows read before and after, and the Overview reading worked out. `--dry-run` makes no
  call.
- **`aslms napix-fields --dc`** builds `docs/specs/napix_dc_field_inventory.md` from `docs/specs/samples/dc/`.
- **The DC coverage addendum**, `docs/schema/napix_coverage.md` §F, finalised for the owner's approval, and
  `test_napix_coverage_dc` (every inventory path has a home there) with a test that the committed inventory matches
  the samples.

## The live check
Run on 6 Dec 2026, 09:16:14 to 09:16:20 IST, in a one-off container of the api image (`docker compose run --rm
--no-deps`, the branch's `aslms` package and the probe mounted read-only), with `NAPIX_ENABLED=true` on the command
line for that run only. No stack service was recreated. The budget was 11 calls and 11 were made, one at a time, with
no retry and no token request.

| # | Call | Answer | DC remaining |
|---|---|---|---|
| 1 | `dc-casetype-master`, `ASKM01` | 200, 93 types | 999 |
| 2 | `dc-case-number`, `ASKM01`, type 44, 49/2023 | 200, 1 row, `ASKM010024792023` | 998 |
| 11 | `overview/overview` | 200, the usual 7 keys, token verified | 997 |
| 3 | `dc-case-number`, type 46, 24/2019 | 200, 1 row, `ASKM010028022019` | 996 |
| 4 | `dc-case-number`, type 44, 9999999/2023 | HTTP 400, encrypted 628 → `NapixNotFound` | 995 |
| 5 | `dc-case-number`, type 0, 49/2023 | HTTP 400, encrypted 628 → `NapixNotFound` | 994 |
| 6 | `dc-filing-number`, type 44, 780/2023 | 200, 1 row, `ASKM010024792023` | 993 |
| 7 | `dc-filing-number`, type 46, 524/2019 | 200, 1 row, `ASKM010028022019` | 992 |
| 8 | `dc-filing-number`, type 44, 9999999/2023 | HTTP 400, encrypted 628 → `NapixNotFound` | 991 |
| 9 | `dc-current-status`, 3 CNRs | 200, `cases1`–`cases3` in the order sent | 990 |
| 10 | `dc-casetype-master`, `ASJR06` | 200, 79 types | 989 |

- **`napix_call_log`**: 11 rows (8 ok, 3 HTTP 400 with `napix_status` 628 and `NapixNotFound`), user and lane NULL.
  The 10 District Court rows carry their remaining count (999 to 989) in the District Court window; the Overview row
  (997) is in neither window. `napix_responses`: 7 District Court JSON answers. 27 `dc-*` rows in all now (17 of
  3 Nov with NULL counts, 10 of today).
- **High Court window unchanged.** Before and after: status `unknown`, the same four recent resets (latest 09:04:27
  IST), no anchor. The High Court remaining fell 293 → 287 over the run, all six calls the running workers' own
  `daily`-lane High Court calls. The District Court window went from no reading to remaining 989.
- **Samples** in `docs/specs/samples/dc/`: `dc_casetype_ASKM01_2026-12-06.json`, `dc_casetype_ASJR06_…`,
  `dc_case_number_ASKM01_44_49_2023_…`, `dc_case_number_ASKM01_46_24_2019_…`, `dc_filing_ASKM01_44_780_2023_…`,
  `dc_filing_ASKM01_46_524_2019_…`, `dc_current_status_batch_…`, and the run record `dc_probe_calls_2026-12-06.json`
  (each attempt with its rate headers as sent, header names only, the decrypted status of each failure, both windows
  before and after; no credential, token or request string). The Overview answer was not kept as a District Court
  sample (it is the High Court's sample already).

## Findings
1. **Search by Case Number and by Filing Number work** with the Annexure B shape: `establishment_name`,
   `casenos.case{n}` with `cino`, `type_name`, `pet_name`, `res_name` and `reg_no`, `reg_year` (case number) or
   `fil_no`, `fil_year` (filing). Both expected CNRs came back from both searches. No `case_type_id` in the rows.
2. **"No record" is HTTP 400 with an encrypted 628** for both searches, as for the caveat search on 3 Nov. The new
   client reads it as not found.
3. **Case type 0 is "no record" (628), not an input error (604).** The input-error form of an HTTP 400 was not
   produced live; the client's mapping of 6xx input codes rests on the specification and the unit tests.
4. **Case-type codes are per establishment.** `ASKM01` has 93 types and `ASJR06` 79; 60 codes are in both, and 11 of
   those name different types (`96` is Title Suit (R) at one and Commercial Appeal at the other). A District Court case
   type must be stored and looked up by court and code (the addendum says so). Every `type_name` is `short : full`.
5. **Current Status takes a batch**: three CNRs, three `cases{n}` rows in the order sent, in 1,086 ms. `case_type_id`
   is null in every row, so the dossier sets the case type. `NAPIX_DC_STATUS_BATCH` defaults to 250, the High Court
   value, because the ceiling is the same gateway's query-string limit (HTTP 414 above about 300, notes §7); only 3 were
   tried.
6. **Overview counts against the District Court allowance**: 998 before it, 997 on it, 996 after it, one call each.
   With the 998 of 3 Nov just after an Overview probe, that is two observations, and it also explains why the count
   of 3 Nov started at 998: today's first call read 999. Row 224 decision 2 says Overview then joins `dc` in
   `families.py`; that change was not made here (see Left undone).
7. **The search answers' `establishment_name`** is `District Judge and Addl. Dist. Judges`, not the court-complex
   master's `District and Sessions Judge` for the same `ASKM01`: it is shown as a confirmation and never matched as
   text.
8. **`ASJR06` answers normally**, so Majuli's CJM can be used under its Jorhat-prefixed code.
9. **`response_token` never matched** on a District Court answer (7 of 7 today, 14 of 14 on 3 Nov); Overview's did.
   The answers are kept with `token_verified = false`.

## Tests
- New: `backend/tests/unit/test_napix_dc.py` (paths against the stubs, input strings, answers as observed, the
  HTTP 400 status, undecryptable status, the kept token mismatch, status names, settings, the probe's plan, dry run,
  switch refusal and Overview reading) and in `backend/tests/unit/test_napix_coverage.py`
  `test_napix_coverage_dc`, `test_dc_inventory_is_current` and `test_dc_sample_names`.
- `ruff check .` clean, `ruff format` applied. The full `pytest -q` result is in the cycle's return.

## Left undone
- **Overview into the `dc` family** (row 224 decision 2): it touches row 224's windows, the Connection test's guard
  and their tests, outside row 293's scope. A one-line change in `integration/napix/families.py` with its tests, for
  the owner to place (with round 2, which adds the runner's District Court branch, or a row of its own).
- **The owner's approval of the DC coverage addendum** (§F) before migration 0045 (round 2).
