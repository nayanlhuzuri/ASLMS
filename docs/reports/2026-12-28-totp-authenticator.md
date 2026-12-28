# Row 209 totp-authenticator: integration report (28 Dec 2026)

Merge commit on `main`: 5c1e049 (squash of `feature/totp-authenticator`, four commits). Tag: `feature/totp-authenticator-done`.

## What changed
- Backend only: optional authenticator app as a second-factor method beside the e-mailed code, for every login.
  New services `totp.py`, `authenticators.py`, `second_factor.py`, domain `auth_methods.py`, routers `sign_in_security.py`
  and additions to `auth.py`, `tickets.py`, `users.py`; the `authenticator_reset` ticket kind; the function
  `admin.sign_in_security`; `aslms users authenticator-status`, `aslms ops totp-rekey`; `ASLMS_TOTP_KEY` in preflight
  and `.env.example`.
- Migration 0053 (apply with the `migrate` step after a `pre-migrate` backup, then `init`); `docs/schema/schema.md`,
  runbook section 37, decisions log, API reference regenerated (`docs/api/`, `frontend/openapi.json`, generated types).
- Frontend: only the generated types, labels and the sign-in form wording that follow the API; the screens are row 210.
- Tests added: unit (`test_totp`, `test_recovery_code`, `test_second_factor`, `test_ticket_kinds`) and database
  (`test_authenticator`, `test_authenticator_reset_tickets`, `test_sign_in_security`, `test_migration_0053`).

## Gates
- `ruff check .`: All checks passed.
- `pytest -q` (backend, branch tree): 6403 passed, 3 skipped, 0 failed, 1:56:13.
- `docker compose build`: succeeded (all images).
- Screen check (frontend changed): private network, `web` image built from the branch, temporary `tmpx-*` images and
  network, all removed afterwards; run `20261228-0639`: 336 routes and states, 1188 screenshots, 0 findings
  (1484 passed, 20 skipped). The shared stack was not touched.
- Design note status `approved`; decisions-log entry and backlog row present; `git status` clean apart from the
  owner's three files.
- CI on `main`: unknown. `gh auth status` reports the stored token invalid (keyring), so `gh run list` cannot be run.

## Merge note
`main` had moved by one documentation commit (41fb6e0, "Row 345 deployed") appending to the decisions log. The squash
conflicted only there; both appended sections were kept in order (row 345 deployed, then row 209 built). No code
differs from the tested branch tree. The merge diff against the branch is those 11 log lines.

## Review findings and how they were closed
All four are advisories, none fixed in this cycle; each became a backlog row:
1. Reset and switch-off leave a pending set-up live: row 352.
2. `confirm_setup` does not re-check the method switch: row 353.
3. `authenticator-status` counts only logins with an active primary membership: row 354.
4. Concurrent Sign-In Security saves can answer 500 on the version constraint: row 355.

## Deviations
None beyond the above. The portal screens, the owner's live check with a real phone and the guides are rows 210 and 351.

## Deploy
Migration 0053 needs the `migrate` step (backup first), then `init`; `ASLMS_TOTP_KEY` must be set in `.env` and a
sealed copy kept before the migration is relied on (runbook section 37). Not deployed by this cycle.

## Load status
`aslms queue-status` (run late, it took over two minutes): order_pdf done 414,539 and skipped 72; status_batch done 8,701, failed 1, skipped 11; masters done 246; dossier skipped 36 (tail of the table; the full table was not kept).
