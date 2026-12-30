# ASLMS operations runbook

How to install, run, upgrade, back up and restore the ASLMS pilot. Written for the design
[deployment-checklist](design/deployment-checklist.md) (Part A, backlog row 16). DB_STANDARD §11 step 7 names this
file. Monitoring (Part B, row 77) is section 17; PgBouncer (Part C, row 78) is section 18; the repository and CI
(design [github-and-ci](design/github-and-ci.md)) are section 19.

Never write the NAPIX master switch into a file. The owner sets it in the shell for the run that needs it
(`docs/napix_integration_notes.md`). Never print or paste a secret from `.env`.

## 1. What runs

One Docker Compose stack on one host. The same files serve the owner's machine and a State Data Centre VM.

| Service | Image | Role | Published |
|---|---|---|---|
| `proxy` | `nginx:1.28-alpine` | TLS, the host-name check, body limits, per-address throttling, `X-Forwarded-For` | 443 and 80 (80 only redirects) |
| `web` | built from `frontend/` | the portal (Next.js backend-for-frontend), one process | none |
| `api` | built from `backend/` | the HTTP API, as `aslms_app`; also the precedent note runner, an asyncio task of the api process (section 32) | none |
| `worker` | built from `backend/` | the NAPIX load-and-refresh queue (`aslms queue-worker`, slot `main`: every kind), as `aslms_app` | none |
| `worker2` | built from `backend/` | the second worker slot (`aslms queue-worker --slot second`: every NAPIX kind except Current Status batches, so order PDFs and short calls keep moving while `worker` waits on Current Status; design `rolling-case-refresh`), as `aslms_app` | none |
| `scheduler` | built from `backend/` | Celery beat and its jobs (including the Insights readings, section 26), as `aslms_app` | none |
| `ai-writer` | built from `backend/` | the summary writer, `aslms ai-writer run`, as `aslms_app` through PgBouncer; one AI summary at a time through the local model, idle while `SUMMARIES_ENABLED` is false (section 33) | none |
| `init` | built from `backend/` | preflight, the migration guard, role passwords, seed; then exits | none |
| `backup` | built from `backend/` | dumps, the store mirror, retention, the weekly restore check | none |
| `migrate` | built from `backend/` | profile `ops`: the explicit upgrade (and `aslms ops restore`) | none |
| `postgres` | `aslms/postgres:16.15-pgvector0.8.7`, built from `infra/postgres` (PostgreSQL 16.15 with pgvector 0.8.7 for the research index, section 28) | the database; a restore needs this image | none |
| `pgbouncer` | built from `infra/pgbouncer/` (Alpine 3.23.3, PgBouncer 1.25.1 pinned; 1.22+ required) | connection pooling in transaction mode for `api`, `worker`, `worker2`, `scheduler` and `ai-writer` (section 18) | none |
| `redis` | `redis:7.4.10-alpine` | the NAPIX token and Celery messages; password, memory only | none |
| `clamav` | `clamav/clamav:1.5.4` | virus scan of every upload | none |
| `prometheus` | `prom/prometheus:v3.7.2` | profile `monitoring`: scrapes, keeps 30 days, evaluates the alert rules | `127.0.0.1:9090` |
| `alertmanager` | `prom/alertmanager:v0.29.0` | profile `monitoring`: mails the alerts to `OPS_ALERT_EMAIL` | `127.0.0.1:9093` |
| `grafana` | `grafana/grafana:12.2.1` | profile `monitoring`: the dashboards; Prometheus is its only data source | `127.0.0.1:3001` |
| `flower` | `mher/flower:2.0.1` | profile `monitoring`: the Celery tasks of the scheduler | `127.0.0.1:5555` |
| `postgres-exporter` | `quay.io/prometheuscommunity/postgres-exporter:v0.18.1` | profile `monitoring`: database statistics, as `aslms_readonly` | none |
| `redis-exporter` | `oliver006/redis_exporter:v1.78.0` | profile `monitoring`: Redis and the Celery queue length | none |
| `pgbouncer-exporter` | `quay.io/prometheuscommunity/pgbouncer-exporter:v0.12.1` | profile `monitoring`: PgBouncer's pools, from its console as `aslms_readonly` | none |
| `ops-exporter` | built from `backend/` | profile `monitoring`: `aslms ops metrics`, the ASLMS operations gauges, as `aslms_readonly` | none |
| `node-exporter`, `cadvisor` | `prom/node-exporter:v1.10.2`, `gcr.io/cadvisor/cadvisor:v0.52.1` | profile `monitoring-host`: host and container metrics on a Linux VM | none |

Networks:
- `default`: postgres, pgbouncer, redis, clamav and the backend services.
- `portal`: api and web. It has a fixed subnet, and the api trusts `X-Forwarded-For` only from `WEB_IP`.
- `edge`: web and proxy. The proxy cannot reach api, postgres or redis.

Volumes:
- `pgdata_v3`: the database. On Docker Desktop it lives inside the Docker VM disk, which a Docker reset erases. The
  backups therefore go to a host folder.
- `clamdb_v3`: ClamAV signatures.
- `prometheus_v3`, `alertmanager_v3`, `grafana_v3`: monitoring history, silences and Grafana's own settings. Losing
  them loses no ASLMS data.
- Bind mounts: `./data` (the document store `data/store` and the cause-list PDFs), `BACKUP_DIR` (default
  `./backups`) and `infra/proxy/certs`.

Every container's logs are rotated (`json-file`, 20 MB × 5). The backend image runs as uid 10001. Every service has
`no-new-privileges`, and the application services drop every Linux capability.

## 2. Host requirements

- **CPU and memory:** 4 cores. Give Docker at least 8 GB: Postgres 1-2 GB, ClamAV about 1.5 GB (more during a
  signature reload), the rest for the API, the workers and the portal. With less memory, lower the `PG_*` values
  (section 9).
- **Disk:** the database is about 2 GB and grows with the load. The order store grows to tens of GB. Backups need
  roughly twice both. Plan 200 GB free, SSD. `BACKUP_DIR` belongs on a second physical disk.
- **Egress allowlist (SDC):**
  - the NAPIX gateway host from `NAPIX_BASE_URL` (HTTPS);
  - the mail relay (SMTP or the Mailtrap sending API);
  - the ClamAV database servers, unless the mirror or offline mode is used (section 12);
  - image registries at build time only, or none with `docker save` / `docker load` (section 8).
- **Inbound:** 443 and 80 to the proxy only, from the office network.

## 3. First installation

1. Install Docker (Docker Desktop on Windows, Docker Engine with the compose plugin on Linux) and clone the
   repository.
2. Copy `.env.example` to `.env` and fill it in:
   - `APP_ENV=prod`, exactly, in lower case: only `dev`, `test` and `prod` are accepted, and any other value
     (`production`, `Prod`) stops every service;
   - `COMPOSE_FILE=compose.yml`. The development override must not be used on the pilot;
   - generate each secret separately with `openssl rand -hex 32` (or
     `python -c "import secrets;print(secrets.token_hex(32))"`): `POSTGRES_PASSWORD`, `ASLMS_APP_PASSWORD`,
     `ASLMS_READONLY_PASSWORD`, `REDIS_PASSWORD`, `ASLMS_JWT_SECRET`, `GRAFANA_ADMIN_PASSWORD` and the password of
     `FLOWER_BASIC_AUTH` (`ops:<password>`). Every value must be different;
   - `COMPOSE_PROFILES=monitoring` and `OPS_ALERT_EMAIL` (section 17);
   - `PORTAL_BASE_URL=https://<host name or fixed address on the office network>`;
   - the mail service (section 13), `ASLMS_SUPERADMIN_EMAIL` and `ASLMS_SUPERADMIN_PASSWORD`;
   - the NAPIX credentials (never the switch);
   - `BACKUP_DIR` on the second disk, for example `E:/aslms-backups`.
3. Make the certificate. Use one from NIC or the SDC if there is one: copy it to
   `infra/proxy/certs/fullchain.pem` (with the chain) and `privkey.pem`. On a closed network, make an internal CA
   (on Linux, first `mkdir -p infra/proxy/certs && sudo chown 10001:10001 infra/proxy/certs`):

   ```
   docker compose run --rm --no-deps -v ./infra/proxy/certs:/certs init aslms ops make-cert --host <name> --ip <address> --out /certs
   ```

   Install `infra/proxy/certs/ca.crt` once on each pilot PC (Windows: open it, Install Certificate, Local Machine,
   "Trusted Root Certification Authorities"). Then **move `ca.key` off the host** to safe storage. It can sign
   certificates that every pilot PC trusts. The server certificate is valid for 825 days.
4. On a Linux host, give the containers' user the data folders: `sudo chown -R 10001:10001 data <BACKUP_DIR>`.
   Docker Desktop needs nothing.
5. `docker compose up -d`. `init` runs preflight. On a fresh database it migrates to head, sets the role passwords and
   seeds; then every service starts. Watch it with `docker compose ps` and `docker compose logs init`.
6. The super admin signs in at `https://<host>/` with the e-mailed code and changes the password. Then clear
   `ASLMS_SUPERADMIN_PASSWORD` in `.env` (preflight warns while it is set) and run `docker compose up -d` again,
   carrying the switch as it is now (`NAPIX_ENABLED=true docker compose up -d` when court data is on; section 11).
7. Check: `docker compose exec backup aslms ops backup` writes the first backup;
   `docker compose exec backup aslms ops restore-check` passes; `aslms documents scan-check` passes inside `api`.

## 4. Database roles and URLs

| Role | Used by | Rights |
|---|---|---|
| `aslms` (`POSTGRES_USER`) | `init`, `migrate`, `backup` only | the cluster superuser: migrations, seed, role passwords, dumps |
| `aslms_owner` | owns the schema objects (migration 0001) | DDL |
| `aslms_app` | `api`, `worker`, `worker2`, `scheduler`, through `pgbouncer` | DB_STANDARD §8 grants; no delete of legal records |
| `aslms_readonly` | the postgres exporter and the ops exporter (Part B); the pgbouncer exporter on PgBouncer's console (Part C) | SELECT, and member of `pg_monitor` for the statistics views (migration 0020) |

- In production (`APP_ENV=prod`), the api, the worker and the scheduler refuse to start if their connection is a
  superuser (decision 5). Their `POSTGRES_PASSWORD` and `ASLMS_MIGRATE_URL` are blanked by Compose.
- `DATABASE_URL_SYNC` is the application's URL. Compose builds it for each service from the passwords. For `api`,
  `worker` and `scheduler` it points at `pgbouncer:6432`; `init`, `migrate`, `backup` and the exporters connect to
  `postgres:5432` directly (section 18).
  `ASLMS_MIGRATE_URL` is the owner's URL, for the host-run `alembic` and `aslms db-roles` in development.
- `aslms db-roles` (also `aslms ops role-passwords`) sets the `aslms_app` and `aslms_readonly` passwords from `.env`
  at every `init` run, so a changed password reaches the database at the next start. Each password is sent as a
  SCRAM-SHA-256 verifier computed in the process (libpq's `PQencryptPasswordConn`, the algorithm named), so the plain
  text never reaches the server, its logs or `pg_stat_activity` (design pre-pilot-hardening, decision 5). Check:
  `docker compose exec postgres psql -U aslms -d aslms -Atc "select rolname, left(rolpassword, 14) from pg_authid
  where rolname in ('aslms_app','aslms_readonly')"` shows `SCRAM-SHA-256$` for both.

## 5. Secret rotation

- **`ASLMS_JWT_SECRET`:** change it in `.env`, then `docker compose up -d`. Everyone is signed out.
- **`ASLMS_APP_PASSWORD` / `ASLMS_READONLY_PASSWORD`:** change it in `.env`, then `docker compose up -d`. `init`
  applies it before the application services restart. `pgbouncer` is recreated with the new value after `init`
  (its user list is written at start).
- **`REDIS_PASSWORD`:** change it in `.env`, then `docker compose up -d`. Redis restarts empty, which is safe: the
  token is fetched again and beat repeats its jobs.
- **`POSTGRES_PASSWORD`:** it applies only when a cluster is first created. First run, in psql:
  `docker compose exec postgres psql -U aslms -d aslms -c "ALTER ROLE aslms PASSWORD '<new>'"`. Then change `.env`
  and `docker compose up -d`.
- **NAPIX credentials and mail secrets:** change them in `.env`, then `docker compose up -d`.
- **`GRAFANA_ADMIN_PASSWORD`:** Grafana applies it only when its volume is first created. Change it in `.env`, then
  `docker compose exec grafana grafana cli admin reset-admin-password '<new>'`.
- **`FLOWER_BASIC_AUTH`:** change it in `.env`, then `docker compose up -d flower`.
- **`ASLMS_TOTP_KEY`** (design totp-authenticator, decision 10; it encrypts the authenticator app secrets): never just
  replace it, or every login with the app is locked out until reset. Move the current value to
  `ASLMS_TOTP_KEY_PREVIOUS`, set a new `ASLMS_TOTP_KEY` (generate it with
  `python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`), recreate
  `api worker worker2 scheduler` with the court-data switch on, then `docker compose exec api aslms ops totp-rekey`
  (a dry run: how many rows are under the old key) and `docker compose exec api aslms ops totp-rekey --apply`
  (audited `auth.totp_rekeyed`). When the dry run shows 0 rows under an older key, clear `ASLMS_TOTP_KEY_PREVIOUS` and
  recreate the services again. Keep a sealed offline copy of the current key (with the backup media's key, not with
  the backups): if it is lost, every login with the app needs an Authenticator App Reset ticket, and the Super
  Administrator's own login needs `aslms users reset-authenticator`.

## 6. Upgrading (decision 12)

`docker compose up` no longer migrates an existing database. When a build needs a newer schema, `init` exits with
code 3 and the message "The database is at X; this build needs Y". Nothing else starts. The procedure:

1. `git pull` (or copy the new release), then `docker compose build` **and** `docker compose --profile ops build migrate`.
   A plain `docker compose build` skips services in a profile, so without the second command the upgrade runs an
   old `migrate` image that knows neither the new migration nor new functions (it happened on 22 Oct 2026; row 133).
2. `docker compose stop api worker worker2 scheduler web ai-writer pgbouncer`. The `ai-writer` holds an `aslms_app`
   session like the other app services, and PgBouncer keeps its own `aslms_app` server connections open after the
   clients stop, so both are stopped too.
3. `docker compose --profile ops run --rm migrate`. It runs preflight and refuses while an `aslms_app` session is
   connected. It writes a `pre-migrate` backup and checks it with `pg_restore --list`, then runs
   `alembic upgrade head` and seed, and writes the audit row `system.migrated`.
4. Start with the court-data switch carried, as section 11 and section 33 do: `NAPIX_ENABLED=<as now> docker compose up
   -d`. A start without it brings `api`, `worker` and `worker2` back with court data off.
5. Check that the backup service is up: `docker compose ps backup` (the container `aslms-backup-1`). It had been stopped
   from 25 Oct to 7 Dec 2026 without anyone seeing it; a deploy that stops or recreates the stack must end with it
   running, then `docker compose exec backup aslms ops backup-status` (decision of 7 Dec 2026).

**Two migrations with the same parent are joined by a merge migration, never renumbered.** When two branches each add a migration on the same parent and one is applied first, the other is kept exactly as built and a new no-op migration names both as `down_revision`. 0033 joins 0031 (session timeout) and 0032 (local Case Assistant); `alembic heads` shows one head, and `migrate` applies whichever of the two is missing, then 0033.

If `init` exits with code 4 ("The database is newer than this build"), the code is older than the database: deploy
the matching build, never downgrade by hand.

**A downgrade of a reference-data migration is a restore, not `alembic downgrade`** (design followups-oct, decision
19). Migrations such as 0016, 0018 and 0022 change rows (codes, access defaults) and write audit rows and events
about them. Audit is append-only: an `alembic downgrade` followed by a new upgrade writes those audit rows again, and
0022 then adds no second `access_changed` event while writing a second `access.rule_changed` row, which cannot be
undone. To go back before such a migration, restore the `pre-migrate` backup that `migrate` wrote (section 10). The
next reference-data migrations write through `aslms/db/migration_audit.py`, which records a downgrade and writes each
audit row once per application.

**`migrate` refuses an image built from other code** (design followups-oct, decision 26). Compose mounts `./backend`
read-only into `migrate` at `/src`. Before any backup or connection check, `aslms ops migrate` hashes the code it runs
(the `aslms` package and `/app/migrations`) and compares it with `/src/aslms` and `/src/migrations` (`__pycache__` and
`*.pyc` skipped). On a difference it stops with exit 5 and names both newest migrations, for example: "migrate: this
image was built from other code than ./backend (image migrations up to 0022, ./backend up to 0023; aslms package
differs). Build it: `docker compose build && docker compose --profile ops build migrate`, then run migrate again."
There is no override. When there is no source tree (a pilot loaded with `docker load`), it prints "migrate: no source
tree to compare; this image's newest migration is 00NN" and continues. `aslms ops restore` is not gated. Since row 98
(design dependency-locks, decision 12) it also compares the dependency lock the image installed from
(`/app/requirements/image.txt`) with `./backend/requirements/image.txt`: a difference, or an image built before the
lock (which has no such file), adds "dependency lock differs" to the same exit-5 message.

**The images install exactly the lock** (design dependency-locks; section 23). The backend Dockerfile installs
`requirements/image.txt` (hash-checked, wheels only) and nothing else, then runs `pip check` and an import of what
each service starts from; a broken or undeclared dependency stops `docker compose build` and the running images stay
as they were. A lock refresh is deployed by this same procedure (or, without a migration, by the build and the
recreate of the app services): no extra step.

**The document store must be writable by uid 10001** (design pre-pilot-hardening, decision 3). `init` runs
`aslms ops store-check` right after preflight: it creates `/data/store` when missing and writes and removes a probe
file in the store and in every first-level folder. On success the log shows `store-check: /data/store writable
(N folders)`. A store created before the backend ran as uid 10001 is owned by root, and order PDFs would fail with
`PermissionError`; the check then stops the start (exit 1 at every `APP_ENV`), names how many folders failed and the
first one, and prints the remedy. Run it once, then `docker compose up -d`:
- on a Linux host: `sudo chown -R 10001:10001 ./data/store`;
- on Docker Desktop for Windows, where `chown` is refused on bind mounts:
  `docker compose run --rm --no-deps -u root --entrypoint sh worker -c "chmod -R a+rwX /data/store"`.

Only `/data/store` is written by the application; the cause-list folder is only read.

## 7. Backups (decision 13)

The `backup` service writes a backup at minute 30 of every `BACKUP_INTERVAL_HOURS` hours, IST (00:30, 06:30, 12:30
and 18:30 by default). Under `BACKUP_DIR`:

- `db/aslms-<date-time>[-tag].dump`: `pg_dump -Fc` of the whole database, taken in one snapshot with the counts;
- `db/roles-<…>.sql`: `pg_dumpall --roles-only`. It holds password hashes, so keep it as secret as `.env`;
- `db/manifest-<…>.json`: revision, versions, size and sha256, row counts, store files;
- `store/`: an add-only mirror of the document store. Each copied file is checked against its sha256 name;
- `status/last.json`, `status/last-success.json` and `status/restore-check.json`.

Each run also writes a `job_runs` row (`backup`), so the data-health screen shows the last backup.

- By hand: `docker compose exec backup aslms ops backup [--tag before-something]`.
- Status: `docker compose exec backup aslms ops backup-status`.

**Retention** prunes dump sets only, never the store mirror. It keeps everything from the last 48 hours, the first
set of each day for 14 days, each Sunday for 8 weeks, each 1st of the month for 12 months, and the last 5
`pre-migrate` sets (`BACKUP_KEEP_*`). Measure the first dump's size and adjust.

**Off-machine copy:** every week, copy `BACKUP_DIR` to an encrypted external drive (BitLocker To Go) and keep it away
from the machine. At the SDC, use their backup service. The worst-case loss is about 6 hours of user work. If less
is needed, WAL archiving with point-in-time recovery is a follow-up.

## 8. Images and an offline host (decision 21)

Every image is pinned (`compose.yml`, the two Dockerfiles), and so is everything inside the ASLMS images: the backend
installs only the hashed lock export `backend/requirements/image.txt` and the portal only `frontend/package-lock.json`
through `npm ci` (section 23). The backup image's `pg_dump` is PostgreSQL 16, matching
the server's major version; keep them together. To supply a host without registry access:

```
docker compose build
docker save -o aslms-images.tar postgres:16.15 redis:7.4.10-alpine nginx:1.28-alpine clamav/clamav:1.5.4 \
  aslms-init aslms-api aslms-worker aslms-worker2 aslms-scheduler aslms-web aslms-backup aslms-migrate \
  aslms-pgbouncer aslms-ops-exporter
# with the monitoring profile, also its pinned images from compose.yml (prometheus, alertmanager, grafana, flower,
# the exporters, node-exporter and cadvisor)
# on the target
docker load -i aslms-images.tar
```

Image updates follow the upgrade procedure (section 6).

## 9. Postgres settings (decision 15)

The `postgres` command sets these values from `.env`. The defaults assume 8 GB given to Docker and SSD storage:
`PG_SHARED_BUFFERS` (1GB, about 25 % of Docker's memory), `PG_EFFECTIVE_CACHE_SIZE` (4GB, 50-75 %), `PG_WORK_MEM`
(16MB), `PG_MAINTENANCE_WORK_MEM` (256MB) and `PG_MAX_CONNECTIONS` (100). WAL, checkpoint, planner and logging values
are fixed: statements over 2 s and lock waits are logged. `shm_size` is 1 GB. `archive_mode` stays off.

## 10. Restore check and disaster restore (decision 14)

**Restore check:** it runs every Sunday at 04:30 IST, and by hand with
`docker compose exec backup aslms ops restore-check [--dump <file>]`. It restores the latest dump into the scratch
database `aslms_restore_check` (no other name is accepted). It compares the revision and the manifest's row counts,
checks 50 random documents against the store mirror (file present, sha256 matches), drops the scratch database, and
writes a `job_runs` row and `status/restore-check.json`. Free disk of about twice the database size is needed.

**Disaster restore** (a new or wiped host):

1. Install as in section 3 with the same `.env` (or the same secrets), but do not start the stack. Run
   `docker compose up -d postgres` only.
2. Make sure no application service runs: `docker compose stop api worker worker2 scheduler web pgbouncer backup`.
3. Restore:

   ```
   docker compose --profile ops run --rm migrate aslms ops restore \
     --dump /backups/db/aslms-<…>.dump --roles /backups/db/roles-<…>.sql \
     --confirm-overwrite aslms --store-from /backups/store
   ```

   It refuses while an `aslms_app` session is connected. It restores the roles, recreates the database from the dump,
   copies the store back from the mirror (add-only), and writes the audit row `system.restored`.
4. `docker compose up -d`. `init` sees the database at head and sets the role passwords from `.env`.
5. Check: the super admin signs in. `docker compose exec api aslms ops load-report` matches the manifest's counts.
   The data-health screen loads.

The integrator rehearses this once in a separate Compose project (`-p aslms-restoretest`) and records the time from
empty to signed in in the decisions log.

## 11. The NAPIX switch and the load

- NAPIX calls happen only while the master switch is on. The owner sets it in the shell for the run, never in
  `.env`, `compose.yml` or code. Compose passes it to the `worker` (background fetching) and to the `api` (the
  portal's own court calls: court search, fetch from court, the data-load fetch, System health's Test now), so one
  `NAPIX_ENABLED=true docker compose up -d` turns both on, and a start without it leaves both off.
- The quota window (design `napix-window`, changed by `napix-window-per-family`): the worker detects each hourly reset
  from the call log and sleeps until the expected reset plus the margin; while a reset is late or the timing is unknown
  it makes one **probe**, the High Court Bench Master (`hc-bench-master-api/bench`, lane NULL, a `queue-run` or
  `queue-run-second` job), at most every 180 s. Overview is no longer the probe: since 3 Nov 2026 its readings are not
  readings of the High Court allowance. The High Court (`hc-…`) and District Court (`dc-…`) APIs have separate
  windows; `aslms data-health` and `aslms system-health` print a line for each, and the metric
  `aslms_napix_window_remaining` carries a `family` label (`hc`, `dc`). The District Court window stays `unknown` until a
  precise District Court reset is seen. `NAPIX_DC_SEARCH_FLOOR` (default 50) is the District Court search floor.
- Pause and resume the backdated load on the portal's Data collection screen (or `aslms data-load pause --reason ...` /
  `resume`). Do not stop the worker for that.
- Case details before order PDFs (owner, 24 Oct 2026; backlog row 142): once after that change merges, run
  `docker compose exec api aslms data-load pdfs-after-details` (a dry run that prints the counts), then the same with
  `--apply`. It is safe while the worker runs (it skips rows the worker holds and repeats its pass until nothing
  moves; if it reports rows left, run it again later). Let it finish: do not kill it hard, because a hard kill leaves
  the rows already moved with no audit row and its `job_runs` row `running`.
- `job_runs` rows left `running` by a restart are marked failed (`interrupted`) when the worker, the scheduler and
  the backup service start (decision 18). Never run `aslms queue-run` by hand during a restart. For an old stuck row:
  `docker compose exec api aslms ops repair-jobs --older-than 6h [--job NAME] [--dry-run]`.
- System health request console (design `system-health-inspector`, row 123): opening `/system` makes no court call
  and no token request. A card opens the console; Send makes one live call under the Test now guards; "Check token" is
  one audited token request, at most once per `HEALTH_TOKEN_CHECK_MIN_SECONDS` (600). The NAPIX PDFs are served from
  `NAPIX_DOCS_DIR` (`/app/napix-docs`, a read-only mount of `docs/specs/pdf` on the `api`); `docker compose exec api ls
  /app/napix-docs` lists three files. The owner-run live check (at most 6 requests, the master switch on for that run
  only, set in the shell) is in the design note's Verification, step 5.
- System Health in page tabs (design `system-health-tabs`, row 325): `/system` opens Overview; the High Court cards
  and the console are on `/system/high-court`, the District Court cards on `/system/district-court`, the service checks
  on `/system/services` and the call log on `/system/calls`. A District Court card opens the same console: its Send is
  one live District Court call that spends the District Court allowance (not the High Court's) and is refused below
  `NAPIX_DC_SEARCH_FLOOR` calls left.

## 12. ClamAV (decision 17)

- **internet** (default): `freshclam` in the container downloads signatures. At the SDC this needs one egress rule.
- **mirror:** add `compose.clamav-mirror.yml` to `COMPOSE_FILE`. Copy `infra/clamav/freshclam.conf.example` to
  `infra/clamav/freshclam.conf` and set `PrivateMirror` to the internal mirror, which `cvdupdate` fills on a
  connected machine.
- **offline:** add `compose.clamav-offline.yml` to `COMPOSE_FILE`. Copy `main.cvd`, `daily.cvd` and `bytecode.cvd`
  from a `cvdupdate` folder with `sh infra/clamav/import-signatures.sh <folder>`. Repeat at least weekly.
- On the first start, the signature download takes minutes. Until the health check passes, uploads answer 503
  `scanner_unavailable`.
- ClamAV needs about 1.5 GB of memory, more during a reload.
- Check with `docker compose exec api aslms documents scan-check` (EICAR).

## 13. Mail

Every sign-in needs an e-mailed code, so mail must work. Preflight refuses, in prod, the console backend, an
unconfigured backend and the Mailtrap sandbox (it never delivers). Use the State's government relay (`SMTP_*`,
backlog row 27) or Mailtrap's sending service with a verified domain. Test with
`docker compose exec api aslms alerts test-mail --to <address>`.

## 14. Routine checks

- **Daily:** the Grafana "ASLMS overview" dashboard and any firing alert (section 17); the data-health screen
  (queue, jobs, mail, the last `backup` job); `aslms ops backup-status`; the host clock is synchronised (section 37).
- **Weekly:** the restore check passed (`status/restore-check.json`); disk space of the host and of `BACKUP_DIR`;
  the off-machine copy.
- **Monthly:** certificate expiry
  (`openssl x509 -enddate -noout -in infra/proxy/certs/fullchain.pem`); image updates (section 8, then section 6).

## 15. Troubleshooting

- **`init` exits with a preflight error:** the message names the variable (never the value). Fix `.env` and run
  `docker compose up -d` again, carrying the switch (section 11).
- **`preflight fatal: no_local_model: onnxruntime found in ...`** (design followups-oct, decision 25): a dependency
  brought an onnxruntime (a neural-network runtime) into the image, or the installed PyMuPDF carries one. ASLMS runs
  no local model (all AI goes through SourceTrace), so the start is refused at every `APP_ENV`. Pin the dependency
  back (PyMuPDF stays `>=1.24,<2`) and rebuild. PyMuPDF 1.28.2 carries none (measured 24 Oct 2026); an
  "onnxruntime ... telemetry" line in a terminal while no container log holds one
  (`docker compose logs --no-color api worker worker2 scheduler | grep -c onnxruntime` prints 0) comes from a host process.
- **`migrate` exits 5, "this image was built from other code than ./backend":** build both images (section 6, step 1)
  and run it again.
- **`init` exits 3, "database behind head":** run the upgrade procedure (section 6).
- **`init` exits 4, "database newer than this build":** deploy the matching build.
- **Uploads answer 503:** ClamAV is not ready (`docker compose ps clamav`, `docker compose logs clamav`). See
  section 12.
- **Sign-in answers 429 `throttled`:** many sign-ins from one address. Wait a minute. If a whole office is refused
  every morning, raise `PROXY_SESSION_RATE` / `PROXY_SESSION_BURST` and restart the proxy.
- **People are signed out after 30 minutes, or after 12 hours** (design session-timeout): that is the session rule,
  enforced by the API. `SESSION_IDLE_MINUTES` (2-240), `SESSION_WARNING_SECONDS` (30-600, less than the idle time)
  and `SESSION_MAX_HOURS` (1-24) set it; change `.env`, then `docker compose up -d api scheduler` (with the court-data
  switch as always). The scheduler's `sessions-sweep` (every 5 minutes) writes the idle and limit ends to
  `user_sessions` with one `auth.signed_out_idle` / `auth.session_limit` audit row each;
  `docker compose exec api aslms sessions sweep --dry-run` shows what it would end now, and without `--dry-run` runs it.
- **A person's authenticator codes are always refused** (design totp-authenticator): first the clock. The app and
  the server must agree within 30 seconds either side; check `timedatectl` on the host (section 37) and the phone's
  automatic time. The `drift` in each `auth.login` audit row (-1, 0 or +1 steps of 30 s) shows a clock drifting before
  it fails. Then the key: `docker compose exec api aslms ops preflight` names `ASLMS_TOTP_KEY` when it is missing or
  malformed (set-up and sign-in then answer 503 `authenticator_unavailable`); a key changed without the rotation
  steps of section 5 makes every stored secret unreadable. A code is accepted once: a second sign-in inside the same
  30 seconds answers "This code was already used; wait for the next one." A person who lost the phone uses the
  recovery code, or asks their Department Administrator for an Authenticator App Reset ticket;
  `aslms users authenticator-status --email <e-mail>` shows the login's state (never a secret).
- **Upload refused 413 `too_large`:** the file is over `UPLOAD_MAX_BYTES`. The proxy and the API use the same limit.
- **A job shows `running` for hours:** `aslms ops repair-jobs --dry-run`, then without `--dry-run`.
- **Disk full:** check `BACKUP_DIR` (lower `BACKUP_KEEP_*`, never delete the store mirror), the store, and Docker's
  own disk (`docker system df`).
- **The proxy restarts:** `docker compose logs proxy`. A missing `fullchain.pem` / `privkey.pem` is named there.

## 16. Development

**Staying in step with the lock** (section 23). After any change to `backend/uv.lock` (a pull, a merge, a branch
switch), run `python tools/deps.py sync` in `backend/` with the `.venv`'s Python: it installs exactly
`requirements/dev.txt` (hash-checked), the project in editable mode, and removes anything the lock does not name;
`python tools/deps.py sync --check` only lists the differences. `pytest -q` fails `test_installed_versions_match_the_lock`
on a stale `.venv` and names the command. For the portal, run `npm ci` in `frontend/` (never `npm install` to stay in
step); `npm install <pkg>@<version>` is only for a deliberate upgrade that commits the changed `package-lock.json`.

A developer's `.env` keeps `APP_ENV=dev`, `COMPOSE_PATH_SEPARATOR=:` and `COMPOSE_FILE=compose.yml:compose.dev.yml` (Docker on Windows separates the files with `;` unless `COMPOSE_PATH_SEPARATOR=:` is set). The override publishes postgres (`127.0.0.1:5433`), api
(`127.0.0.1:8000`, with `/docs`) and web (`http://localhost:3000`) on loopback only. The proxy starts only with
`--profile proxy`. Redis is never published: run host-side commands that need it through
`docker compose exec api …`. The database tests use `ASLMS_TEST_DATABASE_URL`, by default
`postgresql+psycopg://aslms:aslms@127.0.0.1:5433/aslms_test`: the server, the credentials and a base name. Each
`pytest` session creates its own database on that server, `<base>_<UTC yyyymmddHHMMSS>_<6 hex>` (for example
`aslms_test_20261020101500_a1b2c3`), migrates it to head and drops it at the end, so two sessions at once never
touch each other's data. A killed run leaves its database behind; the next run drops it after 24 hours (only names
of exactly that form, and only when nobody is connected). Changes to cluster-wide state (the three roles,
`pg_monitor`) are serialised by an advisory lock in the `postgres` database: the first migration and every test
marked `migration_cycle` take it. The URL's user needs `CREATEDB` (the Compose superuser `aslms` has it). Three
test-only variables, never application settings and never read from `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `ASLMS_TEST_DB_PER_RUN` | `1` | `0` uses the named database as before (wipe, downgrade, upgrade), for debugging with `psql`; a name without `test` is refused, so a mistyped URL can never wipe `aslms`. |
| `ASLMS_TEST_KEEP_DB` | `0` | `1` keeps the run database at the end and prints its name; drop it by hand afterwards. |
| `ASLMS_TEST_REQUIRE_DB` | `0` | `1` makes an unreachable server a failure instead of a skip (CI sets it). |

**The browser screen check (`uicheck`) never runs through Compose on the shared stack.** `docker compose --profile uicheck run --rm uicheck` starts `web` through `depends_on`, and with it `api`; without `NAPIX_ENABLED=true` in that shell the api is recreated with court searches off (on 28 Oct 2026 this went unnoticed from 03:21 to 07:19). Run it on a private network against images under temporary tags instead: build `frontend/` as `tmpX-web` and `frontend/e2e/Dockerfile` (build argument `PLAYWRIGHT_VERSION`) as `tmpX-uicheck`; `docker network create tmpX-net`; start `tmpX-web` on it with the network alias `web` (`API_BASE_URL=http://api:8000`, `PORTAL_BASE_URL=http://web:3000`, `COOKIE_SECURE=false`; every API answer comes from the fixtures, so no api is needed); run `tmpX-uicheck` on the same network with an output folder mounted at `/out`; then remove the container, the network and both images. Each run folder also holds `layout-probe.js`, a read-only snippet (same checks as the screen check, writes and sends nothing) to paste into the browser console of a signed-in page (row 187). If a Compose `up` is ever needed, carry the switch and check it in api and worker afterwards (section 11).

The old shared `aslms_test` database is no longer used and may be dropped once by hand
(`docker compose exec postgres dropdb -U aslms aslms_test`). Use `127.0.0.1`, not `localhost`: on Windows
`localhost` resolves to `::1` first, nothing listens there, and every new connection waits seconds before falling
back to IPv4, which makes the database tests crawl. After the cluster password changes, set that variable
in the shell that runs `pytest`. Compose checks the variables of every service, profiles included, so a developer's
`.env` also needs `ASLMS_READONLY_PASSWORD`, `GRAFANA_ADMIN_PASSWORD` and `FLOWER_BASIC_AUTH`, even with
`COMPOSE_PROFILES` blank (preflight only warns in development).

## 17. Monitoring

Design deployment-checklist, Part B (row 77, decisions 22-28). The plan (§8.2) wants system monitoring from the pilot
stage, so the pilot's `.env` sets `COMPOSE_PROFILES=monitoring`, and with `APP_ENV=prod` preflight refuses a stack
without it.

**What runs.** `prometheus`, `alertmanager`, `grafana`, `flower`, `postgres-exporter`, `redis-exporter`,
`pgbouncer-exporter` (Part C) and `ops-exporter` (section 1). Prometheus scrapes every 30 seconds (the ops exporter every 60) and keeps
`PROMETHEUS_RETENTION` (30 days). The screens are published on the host's loopback only and are never served through
the proxy:

| Screen | Address | Sign-in |
|---|---|---|
| Grafana | `http://127.0.0.1:3001` | `admin` / `GRAFANA_ADMIN_PASSWORD` |
| Prometheus | `http://127.0.0.1:9090` | none (loopback only) |
| Alertmanager | `http://127.0.0.1:9093` | none (loopback only) |
| Flower | `http://127.0.0.1:5555` | `FLOWER_BASIC_AUTH` |

At the SDC, open them through an SSH tunnel, for example
`ssh -L 3001:127.0.0.1:3001 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 -L 5555:127.0.0.1:5555 <user>@<vm>`.

**Where the figures come from.**
- `ops-exporter` runs `aslms ops metrics --port 9108` as `aslms_readonly`: the queue by lane, kind and status and its
  oldest runnable row; each job's last success, running rows and the oldest running row; the queue worker's last pass
  (its liveness: the worker is not a Celery worker, so Flower does not see it); NAPIX calls in the last hour, each
  detected window's remaining calls (label `family`: `hc`, `dc`; the Grafana panel reads `hc`) and the master switch as the worker sees it; open source failures; e-mail
  notifications and the oldest queued; SourceTrace documents; the last backup and restore check (from
  `BACKUP_DIR/status`, read-only); free disk space of `/data` and `/backups`; ClamAV's state and signature date; the
  portal probe through the proxy, `web` and `api`; the certificate's expiry. Every database read runs read-only under a
  10-second statement timeout, and readings are cached for 60 seconds. No label carries case data.
  `docker compose exec ops-exporter aslms ops metrics --once` prints one reading.
- The api serves request counts and durations by route template on port 9100 inside the Compose network.
- `postgres-exporter` (as `aslms_readonly`, a member of `pg_monitor`) and `redis-exporter`.
- `pgbouncer-exporter` reads `SHOW POOLS`, `SHOW STATS` and the like from PgBouncer's `pgbouncer` console as
  `aslms_readonly`, a stats user there (section 18).
- Grafana's only data source is Prometheus. It never queries the database: `aslms_readonly` can read every table.

**Dashboards** (folder ASLMS, provisioned from `infra/grafana/dashboards`; edits in the UI are not kept):
"ASLMS overview", "PostgreSQL", "Redis and Celery". Change a dashboard by editing its JSON file.

**Alert rules** are in `infra/prometheus/rules.yml`, with unit tests in `rules.test.yml`. After any change run:

```
docker run --rm -v "$PWD/infra/prometheus:/p:ro" --entrypoint promtool prom/prometheus:v3.7.2 test rules /p/rules.test.yml
docker compose restart prometheus
```

Alertmanager mails the alerts to `OPS_ALERT_EMAIL` through the `SMTP_*` relay of section 13 (`SMTP_HOST`,
`SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`). Without `SMTP_HOST` or `OPS_ALERT_EMAIL`
the alerts are shown in Grafana and Alertmanager only, and preflight warns. Critical alerts repeat every hour,
warnings every 4 hours. To silence an alert during planned work, use Alertmanager's "New silence".

**What to do for each alert.**
- **ServiceDown** (a scrape target, the database behind the postgres exporter, or PgBouncer behind its exporter,
  down for 5 minutes):
  `docker compose ps`, then `docker compose logs <service>`; `docker compose up -d` restarts it. If `postgres` is
  down, nothing works: check disk space and `docker compose logs postgres` first.
- **PortalDown** (the portal does not answer through the proxy): check `proxy`, `web` and `api` with
  `docker compose ps`; `docker compose logs proxy` names a missing certificate (section 15).
- **RedisDown** (Redis does not answer for 5 minutes): `docker compose logs redis`, then `docker compose up -d redis`. A restart loses nothing durable.
- **ClamAVDown** (uploads answer 503): section 12; `docker compose logs clamav`. After a restart the signature load
  takes minutes.
- **ClamAVSignaturesOld** (older than 3 days): `freshclam` cannot reach its source. Check the egress rule, the mirror,
  or import the offline signatures (section 12).
- **PostgresConnectionsHigh** (over 80 % of `max_connections`): look for a stuck client in
  `docker compose exec postgres psql -U aslms -d aslms -c "select usename, state, count(*) from pg_stat_activity group by 1, 2"`;
  raise `PG_MAX_CONNECTIONS` only after finding the cause.
- **PgBouncerClientsWaiting** (application clients queued for a PgBouncer server connection for 5 minutes): the pool
  is exhausted or Postgres is slow. Section 18: `SHOW POOLS` shows `cl_waiting` and `sv_active`; look for long
  transactions in `pg_stat_activity` (a slow report or a stuck worker). Raise `PGBOUNCER_DEFAULT_POOL_SIZE` (and keep
  it well under `PG_MAX_CONNECTIONS`) only after finding the cause, then `docker compose up -d pgbouncer`.
- **CertExpiring** (under 21 days): renew the certificate (section 3, step 3) and `docker compose restart proxy`.
- **DiskLow** (under 15 % or 10 GB free on `/data` or `/backups`): section 15, "Disk full". Never delete the store
  mirror or the order store.
- **WorkerStalled** (no queue worker activity, a pass start or a claimed row, for 2 hours while rows are runnable;
  `aslms_worker_alive_timestamp`, so a long load pass that keeps claiming rows does not fire it): `docker compose
  logs worker`, then
  `docker compose restart worker` (its interrupted rows are repaired at start, section 11).
- **WorkerSlotStalled** (one worker slot shows no sign, a pass start or a NAPIX call of its own passes, for 2 hours
  while rows are runnable; `aslms_worker_slot_alive_timestamp{slot="main"|"second"}`): `docker compose logs worker`
  (slot `main`) or `docker compose logs worker2` (slot `second`), then restart that service with the court-data switch
  carried; each slot repairs only its own interrupted passes (`queue-run`, `queue-run-second`).
- **JobStuck** (a job `running` for more than 6 hours): `aslms ops repair-jobs --dry-run`, then section 11.
- **JobLate** (a scheduled job has not succeeded in time: notifications and the alert scan 30 minutes, text extraction
  and the next-dates reader 1 hour, the dedupe sweep and digests 26 hours): `docker compose logs scheduler`; Flower
  shows the failing task; the data-health screen shows the job's last error.
- **BackupMissing** (no successful backup for 13 hours): `docker compose logs backup`,
  `docker compose exec backup aslms ops backup-status`; run `docker compose exec backup aslms ops backup` by hand
  once the cause is fixed (section 7).
- **RestoreCheckMissing** (none for 8 days): `docker compose exec backup aslms ops restore-check` (section 10).
- **NapixErrorsHigh** (more than 100 failed NAPIX calls in an hour): the data-health screen's NAPIX block and
  `/admin/napix/calls` show the error family. Pause the load (section 11) if the gateway is failing; never change the
  switch from a file.
- **MailFailing** (more than 10 failed e-mails in an hour, or the oldest queued over 30 minutes): sign-in codes may not
  arrive. `docker compose exec api aslms alerts test-mail --to <address>` and section 13.

**Test the alert path** (Verification, Part B): with mail configured, `docker compose stop clamav`; within about
10 minutes ClamAVDown fires and the e-mail arrives; then `docker compose up -d clamav`.

**Optional host metrics** (decision 28). On a Linux VM at the SDC, `COMPOSE_PROFILES=monitoring,monitoring-host` adds
`node-exporter` and `cadvisor` (cadvisor reads the Docker socket and runs privileged). They are not used on Docker
Desktop, where they would describe Docker's VM; there, disk space comes from the ops exporter.

## 18. PgBouncer

Design deployment-checklist, Part C (row 78, decision 29). `api`, `worker`, `worker2`, `scheduler` and `ai-writer`
reach Postgres through `pgbouncer:6432` inside the Compose network; the port is never published, not even in
development.

**Settings** (written by `infra/pgbouncer/entrypoint.sh` at start into the container's tmpfs):
- `pool_mode = transaction`: a server connection serves a client for one transaction only;
- `max_client_conn = 200`, `default_pool_size = 20` (`PGBOUNCER_MAX_CLIENT_CONN`, `PGBOUNCER_DEFAULT_POOL_SIZE` in
  `.env`; keep the pool well under `PG_MAX_CONNECTIONS`, which also serves `init`, `backup` and the exporters);
- `max_prepared_statements = 200` (`PGBOUNCER_MAX_PREPARED_STATEMENTS`): psycopg 3 prepares statements at the
  protocol level, and PgBouncer 1.22+ (psycopg's documented minimum) tracks them per server connection;
- `server_reset_query` empty; `auth_type = hba` with SCRAM-SHA-256 on every line. `aslms_app` may reach the
  database; `aslms_readonly` only the `pgbouncer` console, as a stats user (`SHOW` only). Nobody is an admin user, so
  `PAUSE`, `RELOAD` and `SHUTDOWN` are refused on the console. The user list holds the two passwords from `.env`,
  mode 600, in the tmpfs.

**Versions** (design pre-pilot-hardening, decisions 6 and 7):
- PgBouncer is pinned exactly in `infra/pgbouncer/Dockerfile` (`pgbouncer=1.25.1-r0` on Alpine 3.23.3, with
  `postgresql16-client=16.15-r0` for the healthcheck). When Alpine republishes the package the build fails: change
  the pin on purpose, to a version 1.22 or later. The pilot gets built images through `docker save` / `docker load`
  (section 8), so a built image does not depend on the mirror.
- libpq 17 or later: psycopg closes prepared statements with the protocol message `Close`, which PgBouncer tracks,
  only on libpq 17+ (older ones send SQL `DEALLOCATE`, which it does not). Preflight stops the start at every
  `APP_ENV` when libpq is older (`preflight fatal: libpq: ...`: rebuild the image). Check:
  `docker compose exec api python -c "import psycopg; print(psycopg.pq.version())"` (180006 or higher today).

**Healthcheck** (decision 8): `infra/pgbouncer/healthcheck.sh` logs in through the pool as `aslms_app` and runs
`SELECT 1`, so "healthy" means the application can log in; a wrong `ASLMS_APP_PASSWORD` or an unreachable Postgres
turns it unhealthy, and `api`, `worker` and `scheduler` do not start. The password reaches psql only as `PGPASSWORD`
inside the container. `docker inspect --format '{{json .State.Health.Log}}' aslms-pgbouncer-1` shows psql's output
(`1`, or its error line, such as "password authentication failed for user aslms_app").

**Who connects directly** to `postgres:5432`: `init`, `migrate` and `backup` (DDL, `pg_dump`, role passwords, the
session checks) and the postgres and ops exporters (a view that does not depend on the pool). Host-run `pytest`,
`alembic` and `psql` in development also go to `127.0.0.1:5433` directly.

**What the application may not do.** Transaction pooling hands each transaction to any server connection. The code
uses only transaction-scoped features: `SET LOCAL statement_timeout` (reports, dashboards, the audit search, the data
health screen) and `pg_advisory_xact_lock` (the court-number dedupe). A session `SET`, `SET ROLE`, a session
advisory lock, `LISTEN`, a temporary table, `set_config(..., false)` or a cursor `WITH HOLD` would leak to the next
client or be lost, and so would `RESET`, `DISCARD` or SQL-level `PREPARE` / `DEALLOCATE`;
`backend/tests/unit/test_pgbouncer.py` scans `backend/aslms` (every SQL statement start in every string, and the
unambiguous patterns in every line) and fails on any of them.

**Upgrades and restores.** PgBouncer keeps `aslms_app` server connections open for a while after its clients stop,
and `migrate` and `ops restore` refuse while any `aslms_app` session is connected. Stop it with the application
services (sections 6 and 10). `docker compose up -d` starts it again after `init` (carrying the switch, section 11).

**Checks.**

```
# the pools (cl_active, cl_waiting, sv_active, sv_idle, maxwait), as the stats user; psql asks for ASLMS_READONLY_PASSWORD
docker compose exec api psql -h pgbouncer -p 6432 -U aslms_readonly pgbouncer -c "SHOW POOLS"
# the application's server connections come from pgbouncer
docker compose exec postgres psql -U aslms -d aslms -c "select usename, client_addr, state from pg_stat_activity where usename = 'aslms_app'"
```

`docker compose logs pgbouncer` shows refused logins and pool errors.

### Connection budget

Design followups-oct, decisions 1 to 5 (row 137). A portal request that calls NAPIX (court search, fetch from court,
the data-load fetch, the connectivity check, System health's Test now, Send and Check token) keeps one connection,
inside an open transaction, for the whole NAPIX wait. Two rules keep that from starving everything else:
- **Apart writes have their own small engine.** The NAPIX call rows and the apart audit rows of those requests are
  written through a pool of `DB_APART_POOL_SIZE` connections (default 3, no overflow, `DB_APART_POOL_TIMEOUT_SECONDS`
  10), never the request's pool, so a writer never waits behind a request that holds a connection across NAPIX.
- **At most `NAPIX_REQUEST_SLOTS` requests per api process wait on NAPIX at once** (default 6). A request gives its
  connection back before it waits for a slot and waits up to `NAPIX_REQUEST_WAIT_SECONDS` (default 20) holding none;
  when no slot frees it answers 503 `napix_busy` ("Court searches are busy; try again in a few seconds.",
  `Retry-After: 15`), writes nothing and is not counted against the person's hourly searches. Inside the slot the
  guard runs again.

The main pool of each process is 5 connections plus 10 overflow with a 30 s wait, set in `db/session.py`.

**The formula**, checked by `aslms ops preflight` (finding `connection_budget`; an error at `APP_ENV=prod`, a warning
otherwise):

```
NAPIX_REQUEST_SLOTS + 2 workers + 1 scheduler + DB_APART_POOL_SIZE + 4 (reserve for short page transactions)
    <= PGBOUNCER_DEFAULT_POOL_SIZE                         (defaults: 6 + 2 + 1 + 3 + 4 = 16 <= 20)
```

- More uvicorn processes multiply the api terms (slots and the apart pool) by the number of processes.
- Raise PgBouncer's pool (and keep it under `PG_MAX_CONNECTIONS`) **before** raising the slots.
- Up to 40 synchronous requests share Starlette's thread pool. A burst of more than 34 simultaneous searches would
  hold threads while waiting; the per-person hourly limit and the pilot's user count make that unlikely.

**The local model's writers** (row 324, the connection budget point of row 308). The `ai-writer` (section 33) and the
precedent note runner in the `api` process (section 32) are not terms of the formula, which is kept as coded. Both use
short transactions and give the connection back before every model call: the writer reads a subject's sources in a
read-only transaction that ends before the call and stores the result in a new short one (`services/summaries.py`,
`write`), and the runner opens a session only for each claim, search, order read, entry insert and heartbeat, never
across `connector.write` (`services/precedent_runner.py`). Each therefore holds at most one server connection at a
time, briefly, inside the reserve of 4. The busiest real use with the defaults is 17 of 20 (the formula's 16 and the
`ai-writer`'s one). Counting the `ai-writer` in the preflight sum would be a code change of its own (owner's choice).

**Load check** (read-only, writes no row), next to the running stack:

```
docker compose exec api aslms ops pool-check --holders 9 --pages 20 --apart 200 --seconds 30
```

It builds the api's engines from the same settings, holds `--holders` transactions open in `pg_sleep` (default
`NAPIX_REQUEST_SLOTS + 3`: the two worker slots and the scheduler), runs `--pages` page transactions per second and `--apart` apart writes, and prints JSON
(apart wait p50 and maximum, page wait maximum, timeouts). It exits 1 when an apart wait exceeds 1 s or any timeout
occurs.

**Deferring PgBouncer** (owner check 7): to run without it, the three services' `DATABASE_URL_SYNC` would point at
`postgres:5432` again. That is a recorded deviation in the design, never a quiet edit of `compose.yml`.

## 19. Repository and CI

Design [github-and-ci](design/github-and-ci.md) (backlog row 15).

**The remote.** A private GitHub repository, `nayanlhuzuri/aslms`, on the owner's personal account, where it stays.
Private because the repository holds personal data from public court records (see below) and the e-Committee
specification PDFs, whose licence for redistribution is unknown. Forking is off; collaborators are named people only.
The remote and the repository's settings are the owner's: the guard hook refuses `git remote add` / `set-url` /
`remove`, `git config remote.*`, `gh repo create|delete|edit|rename|archive`, `gh secret` and `gh api` from the
assistant.

**The first push** (owner, backlog row `github-first-push`), on the owner's machine with a clean `main`:
1. Create the private repository `nayanlhuzuri/aslms`, empty (no README, licence or `.gitignore`). Apply the
   settings and rulesets below that the plan offers.
2. `python backend/tools/repo_policy.py history`: clean.
3. A full-history gitleaks scan with the repository's configuration: clean.
   ```
   docker run --rm -v "$PWD:/repo" -e GIT_CONFIG_COUNT=1 -e GIT_CONFIG_KEY_0=safe.directory -e GIT_CONFIG_VALUE_0='*' \
     ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f \
     git /repo --config /repo/.gitleaks.toml --redact --no-banner
   ```
4. `git remote add origin <url>`, `git push -u origin main`, `git push origin "refs/tags/feature/*"`. The old local
   `feature/*`, `design/*` and `worktree-agent-*` branches are not pushed: their work is on `main` as squash commits.
5. Watch the first `CI` run: every job green. Record its address and duration in the decisions log. A red job
   becomes a fix row.
6. `gh auth login` on the machine that runs cycles (the token stays in the Windows credential store, never in the
   repository or `.env`). `/team-status` then shows CI, and the integrator can check `main` before merging.

**What never reaches the remote, and why.** Enforced three times: `.gitignore`, `backend/tools/repo_policy.py`
(`tree`, `range A..B`, `history`; it prints the path, the line and the rule, never the value) and gitleaks
(`.gitleaks.toml`, every allowlist entry commented).
- `.env` and `.env.*` in any folder (only `.env.example` is tracked, with every secret empty); keys and
  certificates (`*.pem`, `*.key`, `*.p12`, `*.pfx`); `backups/`, `*.dump`, `roles-*.sql`; `data/` (the document
  store and cause-list PDFs; `frontend/src/**/data/` is source); `infra/proxy/certs/`, `infra/clamav/freshclam.conf`;
  `docs/specs/napix/hc/samples/` (unreviewed `aslms napix-check` output); `.claude/settings.local.json`,
  `.claude/worktrees/`; Postman environments; the old document folders.
- A non-empty secret in an example env file; the NAPIX switch on in configuration; a private-key block; a literal
  NAPIX credential; a file over 20 MB.
- `docs/specs/samples/` and `backend/tests/fixtures/causelists/` stay: the tests depend on them. They hold no token,
  key, client id or personal contact, but they do hold **personal data from public court records** (party, advocate
  and judge names, case numbers, CNRs, order and cause-list PDFs). That is acceptable in a private repository with
  named collaborators only. Making the repository public needs a separate redaction item first.
- Three old development defaults are in the history of `.env.example` (`POSTGRES_PASSWORD`, `ASLMS_APP_PASSWORD`,
  `ASLMS_READONLY_PASSWORD`); preflight refuses all three in production, and `repo_policy.py` lists them, commit by
  commit, in its history allowlist.

**No secrets in GitHub, ever.** No repository or environment secret is created: never a NAPIX credential, a mail
token, a JWT secret or a SourceTrace key. CI runs with the NAPIX switch off and empty credentials (a step fails the
job otherwise), the console mail backend and SourceTrace off. The test database password `aslms-ci` belongs to a
throwaway service container. The `compose` job generates its Compose values with `openssl rand`, masks them and
writes no `.env`; only `web` is started.

**What each CI job checks** (`.github/workflows/ci.yml`; on pull requests into `main`, pushes to `main` and by hand):

| Job | Checks | A red run means |
|---|---|---|
| `changes` | Whether anything outside the docs-only list changed (design notes, reports, audits, team docs, backlog, decisions log, `README.md`, `CLAUDE.md`, top-level `docs/*.docx`). | Rarely red; a git error. |
| `policy` | `repo_policy.py tree` and `range` (or `history` on a first push); gitleaks on the pushed commits; actionlint. | A forbidden file or value was committed (stop: see below), or a workflow error. |
| `backend` | ruff check, ruff format, pytest against a `postgres:16.15` service with `ASLMS_TEST_REQUIRE_DB=1`, installed exactly from the lock (`backend/requirements/dev.txt`, hash-checked, wheels only, then `pip check`) on Python 3.12.15 (the image's), and the step "Lock up to date" (`python backend/tools/deps.py check`). The JUnit report is an artifact (7 days). | A lint or test failure; open the JUnit artifact or the step log. "Lock up to date" red: `pyproject.toml` changed without `python tools/deps.py lock`, or an export was edited by hand; the step names the file and the fix (section 23). |
| `frontend` | Node 22.23.3 (the image's), `npm ci`, lint, typecheck, test, build, and `gen:api` leaving no diff. | A portal failure, or `openapi.json` and `schema.d.ts` out of step. |
| `compose` | `docker compose config`, every image built (profiles included; the backend images with `pip check` and the import smoke), `web` started, `portal_smoke.py`, `promtool test rules`. The web log is an artifact on failure. | An image does not build, a page does not render, or an alert rule test fails. |
| `ci-ok` | Every job passed or was skipped. | Look at the job that failed. |

A docs-only push runs `changes`, `policy` and `ci-ok` only. A red run on `main` stops the integrator's next merge.

**The weekly secret scan** (`.github/workflows/secret-scan.yml`, Sunday 21:00 UTC = Monday 02:30 IST, and by hand):
gitleaks and `repo_policy.py history` over the whole history. A failure e-mails the owner through GitHub. **On a
true finding: stop.** No agent "fixes" it. The owner rotates the key at its source first, then decides whether to
rewrite history (which needs every clone re-made).

**The pre-push hook** (optional): `git config core.hooksPath .githooks` once. `.githooks/pre-push` then runs
`repo_policy.py range` on the outgoing commits, and gitleaks when it is on `PATH`; a finding refuses the push.

**Pushes by the team.** The team merges locally; the integrator then runs exactly `git push origin main` and
`git push origin refs/tags/feature/<slug>-done`, fast-forward only. A refused push is reported, never forced; the
owner pushes later. The guard hook refuses `--force`, `-f`, `--force-with-lease`, `--mirror`, `--all`, `--delete`,
a `+` or `:` refspec and any remote other than `origin`. The narrow permissions in `.claude/settings.json` (allow
the two push forms and `gh run list` / `gh run view`; deny the force forms) are set by the owner.

**Rulesets and settings** (if the plan offers them for a private repository; on GitHub Free the guard hook and
gitleaks carry the load and the owner is the only person with write access):
- a ruleset on `main`: block force pushes and deletion, require linear history; pull requests and status checks are
  not required (a squash commit made locally has no checks yet);
- a tag ruleset on `feature/*-done`: block update and deletion;
- Actions limited to GitHub-made actions and `docker/*`; the default workflow token read-only; "Allow GitHub Actions
  to create and approve pull requests" off; Dependabot alerts on (`.github/dependabot.yml` updates the action pins
  monthly); forking off; GitHub secret scanning and push protection on if the plan offers them.

**The minutes budget.** A full run is about 25–35 billed minutes (backend about 15, frontend about 6, compose about
10, policy 1; about 15 minutes on the clock), a docs-only push about 2. Roughly 35–45 minutes per cycle: GitHub
Free's 2,000 private minutes a month cover about 45–60 cycles (check the account's billing page). Artifacts are kept
7 days.

## 20. The local Case Assistant model (Ollama)

Design `assistant-ollama` (owner, 27 Oct 2026). SourceTrace stays the intended AI (row 36); until it is available the
Case Assistant may be answered by a local model served by Ollama, with `ASSISTANT_MODE=ollama`. No cloud model is
allowed: the model runs on the ASLMS host or on a server the Government controls, and no court text leaves Government
infrastructure. No model, model runtime or model library runs inside ASLMS's own processes (`no_local_model`); the
only model is the Ollama server named by `ASSISTANT_OLLAMA_URL`.

**Install.** Install Ollama 0.40 or later on the host (or the chosen Government server) and pull the model:
`ollama pull qwen3.5:4b` (or the model named by `ASSISTANT_OLLAMA_MODEL`). Optionally, run it inside Compose with
profile `ollama` (`ASSISTANT_OLLAMA_URL=http://ollama:11434`, then `docker compose exec ollama ollama pull
qwen3.5:4b`), and only on a machine with an NVIDIA GPU add `compose.ollama-gpu.yml` to `COMPOSE_FILE`.

**Where it listens.** Ollama must listen only where the api can reach it and nobody else can:
- Windows or macOS with Docker Desktop: Ollama's default `127.0.0.1:11434` on the host is reached by the containers
  as `host.docker.internal` (the default address; `extra_hosts` on `api` and `init`);
- Linux: set `OLLAMA_HOST=172.17.0.1:11434` (the Docker bridge) in the Ollama service, never `0.0.0.0` on a host with
  a public address;
- a separate Government server: listen on the private network only, with the firewall open to the ASLMS host only.
In prod, `aslms ops preflight` refuses an address that resolves outside loopback, private (RFC 1918, fc00::/7) or
link-local addresses; a model name or tag holding `cloud`, an address on ollama.com, user information or a query is
the fatal `no_cloud_model` at every `APP_ENV`.

**Settings on the Ollama server.** `OLLAMA_NUM_PARALLEL` equal to `ASSISTANT_OLLAMA_SLOTS` (1); `OLLAMA_KEEP_ALIVE=-1`
when it runs in Compose. **Never run `ollama signin`** (it links the server to Ollama's cloud) and **never set
`OLLAMA_DEBUG`**: it logs prompts, and a prompt can hold a case's notes and remarks.

**Keeping it loaded.** `ASSISTANT_OLLAMA_KEEP_ALIVE=-1` keeps the model in memory (about 3.7 GB of GPU memory for
`qwen3.5:4b`). The api starts a load in the background at start, and opening the Assistant starts one when the model is
held but not loaded; meanwhile questions answer 503 `assistant_loading` (about two minutes on a first load). Load it by
hand with `docker compose exec api aslms assistant warm`; `aslms assistant status` shows the engine. The System health
screen's "Case Assistant Model" card (ollama mode only) shows the version, model, loaded, on GPU and kept-loaded-until,
never the address.

**Changing the model.** Pull the new model on the Ollama server, set `ASSISTANT_OLLAMA_MODEL` in `.env`, then restart
the api with the court-data switch carried: `NAPIX_ENABLED=<as now> docker compose up -d api`. Then run `aslms
assistant warm`.

**On CPU only.** Without a GPU a 4B model answers in tens of seconds and may pass `ASSISTANT_OLLAMA_TIMEOUT_SECONDS`
(30 s): questions then fail with "No answer came within …". The pilot needs a GPU host or a GPU server at the State
Data Centre (owner check 14).

**The internal-records rule.** By default the model reads court information only: court orders, the court filings the
officer may open, and case details and hearings. On a case's Assistant tab an officer may press "Include This Case's
Internal Records"; from then on, in that conversation only, the model also reads that case's saved notes, file
movement with remarks, pending actions and department documents that the officer may open on the case page. Drafts
are never read, another case's records are never read, and the switch is recorded in the audit log
(`assistant.internal_included`). It cannot be switched off within the conversation; a court-only conversation is a
new one. SourceTrace's rule is unchanged: it never receives notes or internal documents.

**Earlier answers and the repeat check** (design `assistant-polish`, row 198). With each question the model gets the
last `ASSISTANT_OLLAMA_HISTORY_TURNS` (2) earlier questions of the conversation as a short context list.
`ASSISTANT_OLLAMA_HISTORY_ANSWERS` says what of their answers goes with them: `none` (the default: questions only),
`short` (each answer's first sentence, at most 160 characters) or `full` (whole answers as chat turns, the round-1
behaviour, which made the model repeat itself; kept only to compare). Answers that found nothing are never sent back.
Each answer records the setting used (`model_info.history_answers`) and how much it repeats the previous answer
(`model_info.overlap_prev`, also on the `assistant.answered` audit row). To measure it:
- from what is stored, with no model call: `docker compose exec api aslms assistant repeat-check --user <e-mail>
  --conversation <id> [--conversation <id> ...]` (the user's own conversations only);
- live, on one case: `docker compose exec api aslms assistant repeat-check --user <e-mail> --case "<case number>"
  [--questions <file>]` asks a fixed set of 8 questions (or the file's, one per line, at most 20) in a new
  conversation as that user; they are stored, audited and counted against that user's 30 questions an hour.

It prints, per answer, the outcome, who answered (`case_record` for a quick fact), the word count and the repeat
score, never a question or an answer, then the median and the maximum. It exits 0 (PASS) when no model answer repeats
0.50 or more of an earlier one, 1 (FAIL) otherwise; it is refused with `APP_ENV=prod`. For a comparison run, set
`ASSISTANT_OLLAMA_HISTORY_ANSWERS=full` for that one command (`docker compose exec -e
ASSISTANT_OLLAMA_HISTORY_ANSWERS=full api aslms assistant repeat-check ...`).

**Quick facts.** On a case's Assistant tab (This case), six questions are answered straight from the case's court
record with no model: next hearing, parties, advocates, status, last order date and bench. They are recognised only
when the whole question is one of the fixed English forms (for example "when is the next date", "who are the
parties"), or two of them joined by "and"; anything else goes to the model. They work in every mode and even while the
model is loading, are marked "From the Case Record", cite the case's Case Details, and count as a question in the
hourly limit. `aslms assistant ask "when is the next date" --user <e-mail> --case "<case number>"` shows one.

**My Work** (design `assistant-ollama-work`, row 189, migration 0037). The case page's Assistant tab is about that
one case; the menu's Assistant page has the tabs My Work, My Cases and All Court Orders (`/assistant?tab=my-work`).
My Work answers twelve fixed questions about the officer's own work (pending actions, files with them or sent by them,
hearings, tomorrow's listings, due dates, unread alerts, new orders, what needs attention, the cases they or their
department claimed, the cases waiting to be claimed) from the existing screens' services, run with the officer's own
rights. ASLMS writes the answer: the count first, then at most `ASSISTANT_WORK_ROWS` (25, 5 to 25) rows with links and
"Open the Full List". The model only chooses which list, with one short chat call carrying the twelve choices as
tools (`num_ctx` 4096, at most 10 s); it never words the answer. When the model is loading, busy (a 5 s wait for the
slot) or down, or its choice is not valid, a fixed keyword table chooses at once, so My Work never answers 503
`assistant_loading`, `assistant_unavailable` or `assistant_busy`; in preview mode the keyword table alone chooses. My
Work is offered only in ollama and preview modes (sourcetrace: 422 `scope_unavailable`). Each answer records the list
chosen and how (`model_info.chosen_by`: `model`, `keyword` or `none`, with `choice_fallback`), and the
`assistant.answered` audit row carries `work_question`, `work_params`, `chosen_by`, `choice_fallback` and the counts,
never text. To try one as a user (refused with `APP_ENV=prod`): `docker compose exec api aslms assistant ask --user
<e-mail> --my-work "how many cases were claimed by me?"` prints the chosen question, its settings, `chosen_by`,
`choice_fallback`, the count sentence and the rows' case numbers. `aslms assistant check` prints six counts (the sixth,
`work_rows_out_of_rule`, counts My Work rows outside a My Work conversation or holding a field outside their
question's allow-list); all must be 0.

**Switching back.** Set `ASSISTANT_MODE=off` (or later `sourcetrace`, once row 36 is built) and restart the api with
the court-data switch carried. Stored local-model answers stay readable; the migration 0032 downgrade refuses while
any exists, and the migration 0037 downgrade while any My Work conversation exists (a restore is needed, section 6).

## 21. The next hearing shown directly from orders

Row 199 (`next-date-direct`, migration 0034). Each case keeps one next hearing on `cases.next_hearing_*`, written only
by the server's `next_hearing.refresh`; the 5-minute `aslms.next_dates_read` job also does the daily rollovers and the
backfill of up to 5,000 never-computed cases a run (counters `hearing_refreshed` and rollovers in its `job_runs` row).
No court call is made.

**On deploy** (after the merge, with the court-data switch carried on every `up`):
1. `docker compose run --rm migrate` (0034), then `init` (seeds the functions Report Wrong Next Date and Correct
   Misread Next Date and their matrix rows), then `docker compose build`.
2. `docker compose exec api aslms next-dates direct` is a dry run: it prints the old suggestions that become shown
   directly, the enter items added, the manual dates to supersede and the conflicts, and writes nothing. Then
   `docker compose exec api aslms next-dates direct --apply` (one audit row `next_dates.direct_apply`).
3. `docker compose exec api aslms next-dates hearing-refresh --all` computes every case at once (otherwise the job
   backfills in about an hour). `aslms next-dates status` shows the next hearings by basis and the flagged count.

No new setting or environment variable. The Super Administrator's bell shows a reported wrong date; the function
defaults are in Administration, User Types, under Alerts.

**Running the two repair commands** (row 203, `next-date-direct-followups`): run `aslms next-dates direct --apply`
and `aslms next-dates hearing-refresh --all` in a quiet window with the worker and scheduler stopped
(`docker compose stop worker worker2 scheduler`; afterwards start them again with the court-data switch carried, as for every
`up`), as on 29 Oct 2026. Each page of 1,000 cases is committed on its own (and `direct --apply` commits its first
step before the refresh), so a page holds its case locks for that page only and a stop or failure keeps the pages
already written; running the command again completes an interrupted run (a refreshed case refreshes to the same
value, and a second `--apply` finds nothing). The closing audit row (`next_dates.direct_apply`,
`next_dates.hearing_refresh`) is written at the end. `direct` counts an enter item only when its review event is
written (the dry run only when it does not exist yet), so the dry run and `--apply` agree. Before an image with a
changed ranking goes `up`, `docker compose run --rm --no-deps api aslms next-dates hearing-refresh --all --dry-run`
(writes nothing, calls no court service) shows `would_change` and the counts by basis.

## 22. Cause-list days nobody asked for

Row 200 (`causelist-day-gap-sweep`, no migration). A day of the collection period (the earliest cause-list day asked
for by the backdated load or the daily cycle, to yesterday) that has no cause-list row in any lane is a day "not asked
for"; it happens when the backdated load ends before the daily cycle's first run, or the machine is off for days.

- **Nightly sweep, 04:15 IST** (`causelist-gap-sweep` beat entry): queues every such day. A day within the last
  `CAUSELIST_CATCHUP_DAYS` days (default 7, 0 to 31) goes to the daily lane (priority 22; yesterday at 20), an older
  one to the load lane at the load's priority (41-46), so it runs in the calls left above the rate reserve and waits
  while the load is paused. Done, no-list, waiting and failed days are never touched (failed days keep their retry
  ladder and the Retry buttons on Problems and Fixes). One `job_runs` row `causelist-gap-sweep` a night; no audit row.
- **Catch-up after an outage**: each time the `scheduler` starts it queues the missing days from today −
  `CAUSELIST_CATCHUP_DAYS` to tomorrow at once (so today's and tomorrow's lists do not wait for 18:30), and the 06:30
  and 18:30 runs also fill the window's older missing days. A `job_runs` row `lists-catchup` is written only when a day
  was queued.
- **See it**: the Overview's Cause Lists tile says "Days Not Asked For: n" with the dates, and `docker compose exec api
  aslms data-load status` prints "Days not asked for: ..." after the cause-list line. The Automatic Collection
  schedule shows the 04:15 entry with its last run.
- **By hand**: `docker compose exec api aslms data-load gaps` is a dry run (the period, the days in ranges and the lane
  each would take; writes nothing); `--apply` runs the sweep now, with its `job_runs` row and one audit row
  `data_load.gaps_queued`. None of these calls the court; the worker fetches the rows as usual when the court-data
  switch is on.

Check after a deploy: `select job, status, counters from job_runs where job in ('lists-catchup','causelist-gap-sweep')
order by started_at desc limit 5`.

## 23. Dependencies and the lock

Design [dependency-locks](design/dependency-locks.md) (backlog row 98). Before it the image resolved open `>=` ranges at
every build while CI tested a hand-made freeze, and on 3 Nov 2026 a newly released kombu stopped the scheduler.

**The files** (all in `backend/`, all committed):
- `uv.lock`: the one lock, made by uv for Linux and Windows and every Python the project allows (`requires-python
  >=3.11`), with the sha256 of every distribution file. Never edited by hand.
- `requirements/image.txt`: the runtime dependencies, the `redis` extra and the `build` group (setuptools), exported
  from the lock with every hash. The Dockerfile installs it and keeps it at `/app/requirements/image.txt`, which
  `migrate` compares (section 6).
- `requirements/dev.txt`: the same plus the `dev` extra (pytest, ruff, PyYAML, uv). CI and the `.venv` install it.
  `image.txt` is inside it at the same versions (tested), so CI tests exactly the versions the images run.
- `tools/deps.py`: the one command for the lock and the `.venv`. It is not in the image. It runs uv as `python -m uv`;
  uv is pinned through the lock itself (the `dev` extra) and is never in a running image.

**Refreshing the lock** is always `python tools/deps.py lock` in `backend/`, then committing `uv.lock` and both exports:
- after adding or changing a requirement in `pyproject.toml`: `python tools/deps.py lock` (every other pin is kept);
- to upgrade one package: `python tools/deps.py lock --upgrade-package NAME` (repeatable);
- to upgrade everything: `python tools/deps.py lock --upgrade`.

Then `python tools/deps.py sync` and `pytest -q`. `python tools/deps.py check` shows whether the lock matches
`pyproject.toml` and both exports match the lock; CI runs it as "Lock up to date".

**How a refresh is tested.** A refresh is an ordinary commit and gets the full CI run: `backend` installs the new
`dev.txt` and runs ruff, the lock check and pytest; `compose` builds every backend image from the new `image.txt` with
`pip check` and the import smoke (`aslms.cli.main`, `aslms.api.main`, `aslms.jobs.celery_app`,
`kombu.transport.redis`, `uvicorn.loops.uvloop`, `openpyxl`, `defusedxml`). Deploying it is the normal rebuild (section 6). There is no
automatic update: Dependabot watches the action pins only.

**Platforms.** The lock covers `sys_platform == 'linux'` and `'win32'` only and requires a wheel for Linux x86_64 and
Windows AMD64, so a refresh that picks a version without one fails at `deps.py lock`, not at a build. Installs use
`--only-binary :all:`: nothing is built from source. Platform packages carry markers (`uvloop` on Linux only,
`colorama` on Windows only) and pip picks the platform's wheel by hash. The image and CI run Python 3.12.15; the
owner's `.venv` runs 3.13.

**The `.venv`.** `python tools/deps.py sync` installs `requirements/dev.txt` with plain pip (no uv needed; the first
sync brings uv in), the project with `--no-deps --no-build-isolation -e .`, uninstalls every distribution the lock
does not name for this platform (never `pip` or `aslms`) and runs `pip check`. A half-removed package folder
(`~name` in `site-packages`) cannot be uninstalled; it is named so that it can be deleted by hand.

**The portal** is locked already: `frontend/package-lock.json` with integrity hashes and every platform's optional
packages, installed by `npm ci` in the Dockerfile and in CI alike (`npm ci` refuses a `package.json` that disagrees
with the lock). The browser-check image does the same with `frontend/e2e/package-lock.json`.

## 24. Importing offices from the workbook

Design [offices-import](design/offices-import.md) (backlog row 257, migration 0036). The owner's workbook lists the
departments of the Assam State Portal, the offices under them, the department heads, the first Department
Administrators and any office heads. `aslms offices import` checks it and then creates everything in one audited run,
acting as the Super Administrator. It never reads a password: each new login gets an e-mail to set its own.

**Keep the workbook out of the repository.** It holds officers' names, e-mails and mobiles. It lives in
`Claude outputs/` (excluded from git), `*.xlsx`, `*.xlsm` and `*.xls` are ignored, and the repository policy refuses
any spreadsheet path (rule `spreadsheet`). The command reads the file from standard input, so it is never copied into
a container; it prints problems by sheet, row, column and office code with e-mails masked (`a***@assam.gov.in`), and
never prints a name or a mobile number.

1. **Back up first:** `docker compose exec backup aslms ops backup --tag before-offices-import`.
2. **Dry run** (writes nothing, no audit row):
   `docker compose exec -T api aslms offices import - < "Claude outputs/ASLMS_Offices_From_State_Portal.xlsx"`.
   It lists the errors (they block the import for the whole file), the notices (they do not), the rows left out
   (Include? = No) or waiting (To Decide, or under a department that waits), the plan, and a **fingerprint** of 12
   hex characters. Send the listing to the owner; fix the workbook and run the dry run again until it has no errors.
   - Every row needs its own code, even one left out or waiting (`duplicate_code_in_file`).
   - A designation turned off in Administration → Designations is refused for a new head, administrator or office
     head (`designation_inactive`); turn it on or type another.
3. **Apply, after the owner approves that listing:**
   `docker compose exec -T api aslms offices import - --apply --expect <fingerprint> < "Claude outputs/ASLMS_Offices_From_State_Portal.xlsx"`.
   If the workbook or the database changed since that dry run the fingerprint differs and nothing is written (exit 3):
   run the dry run again. Everything is created in one transaction, so a failure leaves nothing half imported.
4. **Check:** the Audit Log filtered on the user agent the command prints (`aslms offices import <run id>`) shows the
   whole run with one "Offices Imported" row (`office_import.applied`). Running the same dry run again says
   "nothing to change".

**Exit codes:** 0 done (or a dry run with no errors), 1 errors in the workbook, 2 a bad file (not an .xlsx, over 5 MB,
a sheet or a column heading missing), 3 the fingerprint does not match, 4 mail is not ready, 5 no Super Administrator.

**Welcome e-mails.** After the commit each new login gets "Your ASLMS Sign-In Is Ready": the offices and user types it
holds and the steps (Forgot password? at `PORTAL_BASE_URL/forgot`, the 6-digit code, a password of their own; the
profile and mobile at the first sign-in). The mail holds no password, code or link token. Each attempt is audited
(`user.welcome_sent`). `--apply` refuses before any write when mail is not ready (exit 4); `--no-welcome` skips the
mails on purpose. In development the mails go to Mailpit. To send again:
`docker compose exec api aslms users welcome --pending` (every login created without a password that has not set one
and has no welcome sent) or `--email ADDRESS`.

**What the import never does:** replace an existing department's head or administrator (a notice; use Head Change or
the swap), change an existing login's name, mobile, designation or password, move an office or change its kind or
code. An existing office matched by code is renamed to the workbook's name. A department with all five Head cells
empty is created with **No Head Yet** (shown on the office tree and page); name the head later by a Head Change
request or by running the import again with the Head cells filled in. The same person cannot be both head and
administrator of one department. Codes are 2 to 17 characters. A designation not in ASLMS is added, with its code
listed in the dry run.

## 25. Court orders read into their parts (row 250)

Design `docs/design/order-sections.md`, migration 0038 (table `order_sections`, derived, never deleted). The scheduler's
`order-sections` job (every 5 minutes at minute 3, task `aslms.order_sections_read`) reads newly extracted court orders
by rules, `ORDER_SECTIONS_BATCH` (default 500, 1 to 5000) a run, and writes a `job_runs` row `order_sections`. It makes
no court call, no SourceTrace call and no model call, and takes no `fetch_queue` row.

**Row 264 `order-sections-review-advisories` (no migration; the parser is at version 2).** Each 5-minute run now reads
new orders and readings below the parser version only. One **full check** a day, in the first run at or after 01:30 IST,
looks for changed documents, changed texts (found by the SHA-256 of the stored text), texts gone, and retries the orders
whose reading failed; it also closes an open `order_parse` failure whose text has gone. `aslms orders parse --full` runs
a full check at once: use it after any manual re-extraction. An order that keeps failing writes one log line a day. The
`job_runs` counters `version_clear`, `full_check_on`, `full_check`, `full_check_found` and `failures_resolved` show the
gates. The data-health block always answers: a part that runs past `ORDER_SECTIONS_STATUS_TIMEOUT_SECONDS` (default 10,
1 to 60) is left out and named in `timed_out`. If row 250 is not yet deployed, the two deploy together (migration 0038
with the `migrate` step, then one backfill at version 2); otherwise recreate the app services
(`--no-deps --force-recreate api worker worker2 scheduler web`, the court-data switch carried) and run
`docker compose exec api aslms orders parse --backfill` once, which reads every order again at version 2 (about one to
two hours, no court call; the version 1 rows stay as replaced). Afterwards `aslms orders status` shows `parser_version` 2,
`waiting` 0, and the integrator records the table size and the times of the design's decision 14 in
`docs/design/order-sections.md`, "Measurements". The Orders tab names why an order has no reading: Not Read Yet,
Scanned, Not Read, Text Could Not Be Read, Not Read Into Parts.

**On deploy** (after the merge, with the court-data switch carried on every `up`; the owner holds this deploy for a
late-night window):
1. `docker compose run --rm migrate` (0038), then `docker compose build`; the app services are recreated as for any
   deploy. `aslms ops preflight` passes.
2. `docker compose exec api aslms orders parse --dry-run --limit 3000` prints the counts by layout and form, the flags
   and citations by reporter, and the time; it writes nothing. On 3,000 dev orders: 98.0% template, no failure.
3. The one-time catch-up: `docker compose exec api aslms orders parse --backfill`. It is resumable (stopped and started
   again it carries on), commits one batch at a time and pauses between batches (`--pause-ms`, default 200); an estimate
   of one to two hours for about 259,432 orders. It ends when only orders that keep failing are left, each listed in
   `source_failures` (kind `order_parse`); those come last and never keep newer orders out of the 5-minute job.
4. `docker compose exec api aslms orders status` (the same block as the data-health screen): `read` equals the orders
   with text, `waiting` 0, `failed` 0 or each failure listed, `distinct_bodies` well below `read`.
   `aslms orders show <order id | CNR|order_no|YYYY-MM-DD> [--text]` prints one order's spans, paragraphs with pages,
   facts and live checks; `aslms orders checks [--check NAME]` lists the identifier mismatches.
5. No court call is made: the `napix_call_log` count does not change during the backfill.

**Checks on screen.** Data Collection, Problems and Fixes, Data Gaps, "Order Reading Checks" lists the differences
between the printed CNR, case number and date and what is held (identifiers only, no order text); nothing is fixed
there. The case page's Orders tab shows "What the Order Says". The owner's sample of 20 orders (5 interim, 5 final,
5 judgments, 5 registrar or off-template) is compared with the PDFs in the browser (design Verification 8); a wrong
reading is a defect for a follow-up row, never a data change.

**Roll-back.** A reading is derived data and can be rebuilt; the migration's downgrade drops the table. There is no
new `.env` key beyond `ORDER_SECTIONS_BATCH`.

## 26. State Insights readings (row 258)

Design `docs/design/state-insights.md`, round 1 (backend), migration 0039: the groupings (`insight_groups`,
`insight_subject_categories`, `insight_case_type_groups`), the per-case readings (`insight_case_facts`, derived, never
deleted) and the printed department names (`office_title_names`). The Insights page itself is round 2 (row 259); the
API answers already (`/insights`, `/insights/cases`, `/insights/export`, `/admin/insights/*`, `/admin/title-names`).
Nothing here calls NAPIX, SourceTrace or a model; the readings are rules over the stored party names, printed counsel
codes and the cause-title spans row 250 keeps.

**Jobs** (in the existing `scheduler`, no new service or connection slot; both in the start-up repair):
- `insights-refresh` every 10 minutes at minute 4 (task `aslms.insights_refresh`, also dispatched after a counsel-code
  or cause-title-name save): at most `INSIGHTS_REFRESH_BATCH` (default 5,000) cases whose readings are missing or stale,
  then the department attribution again when a mapping or an office changed. One run at a time (a transaction advisory
  lock); `job_runs` `insights-refresh`.
- `insights-rebuild` at 04:45 IST (task `aslms.insights_rebuild`): every live case rebuilt in batches, each its own
  transaction, then new categories inserted Not Grouped; `job_runs` `insights-rebuild`.

**Settings** (none secret; in `.env.example`): `INSIGHTS_STATEMENT_TIMEOUT_SECONDS` (30; past it the API answers 503
`insights_timeout`), `INSIGHTS_EXPORT_TIMEOUT_SECONDS` (90), `INSIGHTS_XLSX_MAX_ROWS` (100,000),
`INSIGHTS_PDF_MAX_ROWS` (2,000), `INSIGHTS_REFRESH_BATCH` (5,000), `INSIGHTS_DIRTY_LOOKBACK_MINUTES` (60, 0 to 1,440:
how far a reading's watermark may fall behind its build while another transaction of the application is open; row 267).
Row 267 raises the reader version to 2, so the first build after it re-reads every case (no migration).

**Functions** (seed rows at `init`): `insights.state` (State Oversight by default), `insights.department` (Department
Head and Department Administrator by default) and `admin.insights_groups` (reserved: the Super Administrator alone,
never granted). The State view needs a State-wide membership.

**After the merge** (the integrator):
1. Apply 0039 with the `migrate` step (it inserts the 20 kinds of case, the 15 subject groups, the 235 categories and the
   case-type lines; no audit row), then `init` (the seed adds the three functions and their type defaults), then
   `docker compose build`. Every `up` carries the court-data switch.
2. `docker compose exec api aslms insights refresh --all` once: it prints the counts and the seconds (the design expects
   under 2 minutes on the dev data). Without it, the 10-minute job catches up 5,000 cases a run.
3. `docker compose exec api aslms insights status`: every live case has a row, `waiting` 0, the State bases counted,
   `categories_not_grouped` 0. `aslms insights groups check` lists any category or case type not grouped;
   `aslms insights groups export` prints the groupings as JSON.

**The rescore mark and the drain** (row 273, design `cause-title-signal-review-advisories`, migration 0041). A build
or a re-derivation that changes the departments a row names (or, while it names any, its titled order, phrases or each
phrase's department position `title_phrase_department_pos`) sets the row's mark `insight_case_facts.named_changed_at`
in the same statement. Every matching-engine pass clears the mark of the case it scored. The drain
(`insights_facts.rescore_marked`, 500 cases a transaction, one drain at a time) scores the cases still marked: the
`insights-refresh` task runs it after every run, even when another refresh held the lock; `insights-rebuild` runs it at
its end; `aslms insights refresh` (with or without `--all`) runs it unless `--no-rescore` is given, which prints the
cases left marked instead. A failed rebuild leaves the marks of its committed batches to the next drain. A case whose
scoring fails is recorded in `source_failures` (kind `scoring`) and its mark cleared, so it cannot loop.

**Data health.** `GET /admin/data-health` carries the block `insights` (live cases, rows built, cases waiting and the
oldest waiting since, the reader version, the State bases, categories not grouped, unmapped cause-title names,
`named_rescore_waiting` (the live cases still marked for the drain; back to 0 within one `insights-refresh` run), the
last runs). It is isolated under `ORDER_SECTIONS_STATUS_TIMEOUT_SECONDS`; a slow block is left out, never a 500.
`aslms insights status` prints the same counts.

**Roll-back.** The readings are derived and re-buildable. The downgrade of 0039 refuses while a cause-title name exists
or a grouping was edited by a person (restore a backup instead, section 6); otherwise it drops the five tables.

## 27. The cause-title recommendation signal (rows 260 and 273)

Design `docs/design/state-insights.md`, round 3 (decisions 36 to 40), migration 0040, and its review advisories (row
273, design `docs/design/cause-title-signal-review-advisories.md`), migration 0041. The matching engine gains a seventh
signal, `named_in_title`: each department the Insights readings name in the cause title of the case's latest order or
among the respondents gets at most one signal at the cause-title weight (default 0.600, kept by the service inside the
possible band), with the phrase, its source and a reason shown in Case Claim. Engine version 3. It never assigns a
case; every claim guard stays. No new setting, job, service or connection slot; no NAPIX call.

**No double counting** (row 273). The engine reads the departments and each phrase's department position from the fact
row, never a map. A phrase given by a respondent party row that a keyword or name pattern of the same department
already scored is withheld; a phrase printed only in the cause title counts only when no respondent evidence at all is
scored for that department. One department's match never withholds another department's signal. The dry run counts
the withheld pairs as `named_withheld`.

**What changes in the jobs.** `insights-refresh`, `insights-rebuild` and `aslms insights refresh` mark the rows whose
cause-title input changed (counter `named_changed`), and the drain rescores the marked cases after the run commits
(section 26; `rescored` in the task's and the CLI's result). The 15-minute `rescore-dirty` job is unchanged; its passes
clear the marks of the cases they score. A cause-title-name save reaches the engine through the Insights refresh it
already dispatches.

**`aslms rescore --all --dry-run`** (or `--case REF --dry-run`) runs the engine over every case and writes nothing (no
score, recommendation, event, audit or `job_runs` row, and no mark cleared): it prints the new engine rows by band
(`new`), by the signal kinds they carry (`new_by_kind`), those that reach their band only with the cause-title signal
(`new_only_with_named`), the open rows whose band would change (`band_changed`, `band_changed_by_named`), the signals
withheld as already scored (`named_withheld`) and the rows that would expire.

**After the merge** (the integrator, rows 260 and 273 together in one night window; decision 40: the owner sees the
count before the signal goes live). Every `up` carries the court-data switch.
0. `docker compose build` from the clean worktree of `main`, before anything else: `migrate` refuses an image built from
   other code, and the dry run needs the new image.
1. The `pre-migrate` backup, then the `migrate` step applying 0040 and 0041. 0040 adds `weight_named_in_title`, closes
   the current settings version and inserts the next with 0.600 and the other values copied, with one
   `scoring_settings.update` audit row (actor `migration 0040`) and one `config_changed` event. 0041 adds the two
   columns of `insight_case_facts` (no data step, no rewrite). `alembic current` shows `0041`.
2. With the `scheduler` and both workers stopped (the new settings version makes `rescore-dirty` rescore every case
   within 15 minutes of the scheduler starting): `docker compose run --rm --no-deps api aslms insights refresh
   --no-rescore`. The new attribution version makes it derive every row again (positions filled, no text read) and
   mark the rows naming a department; nothing is scored. Record `rederived`, `named_changed` and the time taken. Check
   that `SELECT count(*) FROM insight_case_facts WHERE cardinality(title_phrases) > 0 AND
   cardinality(title_phrase_department_pos) = 0` is 0 and `SELECT count(*) FROM case_office_scores WHERE
   engine_version LIKE '3.%'` is 0.
3. The dry run, in a one-off container of the new image: `docker compose run --rm --no-deps api aslms rescore --all
   --dry-run`. Record `new.medium`, `new_by_kind.medium.named_in_title`, `new_only_with_named`, `band_changed_by_named`
   and `named_withheld` in `docs/design/state-insights.md` and show them to the owner.
4. On the owner's go-ahead, bring the services back with the court-data switch and `--no-deps --force-recreate api
   worker worker2 scheduler web` (no build at this step). `rescore-dirty` rescores every case (or run `docker compose
   exec api aslms rescore --all` at once), and the 10-minute refresh drains what the rescore left marked. If the owner
   wants a different weight first, the Super Administrator saves it on Department Mapping, Scoring, before step 4.
5. Checks: `SELECT count(*) FROM case_ownership WHERE actor_name = 'matching'` is 0 (the engine writes no ownership);
   `SELECT count(*) FROM case_office_scores WHERE engine_version NOT LIKE '3.%'` is 0 once the rescore finished;
   `aslms insights status` shows `named_rescore_waiting` 0 within one `insights-refresh` run after the rescore.

**Roll-back.** The weight cannot switch the signal off: the service keeps it inside the possible band (decision 37).
To go back, deploy an image of the previous engine (version 2), downgrade 0041 (it drops the two columns, the check and
the index) before 0040 (it drops the column and its checks, keeps the inserted settings version and writes its own
audit row); then `aslms rescore --all`.

## 28. The research index: meaning search for the Case Assistant (row 251)

Design `docs/design/research-index.md`, migration 0042. Court orders (as read by row 250) and court-public case facts are
cut into chunks, turned into vectors by a local embedding model (`embeddinggemma:300m` on the same Ollama as the chat
model) and stored in PostgreSQL by pgvector. The Assistant's All Court Orders, My Cases and related-orders searches merge a
words list and a meaning list, and every local-model answer is checked sentence by sentence before it is shown. The index
is derived data: it can be rebuilt, never holds notes, remarks, internal documents or drafts, and makes no court call and
no `fetch_queue` row. `RESEARCH_INDEX_ENABLED` is `false` by default; with it false the Assistant answers as before.

**The image.** `postgres` is built from `infra/postgres/Dockerfile` (`postgres:16.15` plus the pinned PGDG pgvector
0.8.7, build `0.8.7-1.pgdg13+1`, installed from PGDG's signed archive `apt-archive.postgresql.org` since PGDG withdrew it from the live repository on 11 Dec 2026) as `aslms/postgres:16.15-pgvector0.8.7`. The data volume and the server version are
unchanged, so the cluster starts on the same volume. CI installs the same pin; a test refuses a difference, and the build
fails if the pin would change the server package. A dump of this database needs this image to restore elsewhere.
`docker compose build postgres` after the merge.

**After the merge** (the integrator; every `up` carries the court-data switch; the portal is down while `postgres` is
recreated).
1. Build from a clean worktree of `main`; the `pre-migrate` backup; stop the app services; recreate `postgres` on the same
   volume; run the `migrate` step (0042 creates the extension as the cluster superuser). Check `SELECT extversion FROM
   pg_extension WHERE extname = 'vector'` gives 0.8.7, `\d+ research_embeddings` shows `ix_research_embeddings_hnsw_768`,
   and `aslms_app` cannot DELETE from either table.
2. Pull the model on the Ollama host: `ollama pull embeddinggemma:300m`. Add the `RESEARCH_*` settings of
   `.env.example`. Recreate `api worker worker2 scheduler web` with `--no-deps --force-recreate`.
3. With the switch off, cut the chunks: `docker compose run -d --rm api aslms research-index run --chunks-only
   --backfill`. About 336,000 order chunks and one sheet per case are expected; `aslms research-index status` shows 0
   vectors. Record the time.
4. Set `RESEARCH_INDEX_ENABLED=true` (and `ASSISTANT_MODE=ollama`; preflight warns otherwise), recreate the app services,
   and start the backfill outside them: `docker compose run -d --rm api aslms research-index run --backfill`. It commits
   every batch, can be stopped and started again where it stopped, pauses `--pause-ms` (200) between batches and waits
   (up to 120 s a batch) while a person's question is being answered. Order: judgments, final orders, substantive interim
   orders, case sheets, then procedural bodies. The design estimates about 29 hours on CPU at the model test's rate; record
   the rate on the GPU. The 5-minute `research-index` job then keeps new orders embedded within minutes.
5. Record the table and index sizes (`pg_total_relation_size`) and the coverage shown by `aslms research-index status`, the
   data-health block `research_index` and the System Health check Research Index Model.

**Commands.** `aslms research-index status`; `run [--backfill] [--chunks-only] [--limit N] [--pause-ms N]`;
`rebuild --chunks --yes` or `rebuild --embeddings --yes` (audited as `research_index.rebuilt`; after `--chunks` run the
backfill or wait for the 01:45 reconcile, which cuts every set again); `search "question" [--scope research|my_cases]
[--explain] [--login]` (read-only, prints the two lists and the fused order, sends nothing to the chat model).

**Settings** (`.env.example`): `RESEARCH_INDEX_ENABLED`, `RESEARCH_EMBED_MODEL`, `RESEARCH_EMBED_KEEP_ALIVE`,
`RESEARCH_EMBED_ON_CPU` (true keeps the embedding model off a GPU that cannot hold both models), `RESEARCH_EMBED_BATCH`,
`RESEARCH_JOB_SECONDS`, `RESEARCH_QUERY_EMBED_SECONDS`, `RESEARCH_CANDIDATES`, `RESEARCH_EXACT_MAX`, `RESEARCH_EF_SEARCH`.

**Changing the model.** Pull the new tag, set `RESEARCH_EMBED_MODEL`, recreate the app services. The new name or a changed
digest is a new key: the old vectors are ignored at once and questions are answered by the words list until the job (or a
backfill) has written the new key's vectors; then `aslms research-index rebuild --embeddings --yes` retires the old
key's vectors. A model of another dimension also needs a migration adding its HNSW index.

**Failures and what to read.** An input the model refuses as too long is retried alone, then recorded in
`source_failures` (kind `research_embed`) and retried by the 01:45 reconcile; an unreachable model stops the job with
`model_unready` and is not a failure. Data-health `research_index` gives counts only, in isolated parts that report
`timed_out`. Log lines carry counts and times, never text or the question.

**Roll-back.** Set `RESEARCH_INDEX_ENABLED=false`: the Assistant is words only again. Downgrade 0042 drops the two
tables, the two `order_sections` indexes and the extension; a re-upgrade means a new backfill. A question with filters is
refused (400 `filters_unavailable`) while the switch is off.

## 29. General requests (row 287)

Any signed-in officer can raise a general request. It goes to the Department Administrator, who resolves it or forwards
it to the Super Administrator; the Super Administrator resolves it or sends it back with a remark. Every step is on a
track the requester sees. No court call, no model and no change to any case.

**Deploy.** Apply migration 0043 with the `migrate` step (five tables, the `GRQ` number, the alert kind and the
`request_attachment` document type; the downgrade refuses while a request exists), then `init` so the seed adds the
functions `requests.handle` (on for Department Administrators) and `admin.requests` (the Super Administrator alone).
Recreate `api worker worker2 scheduler` with `--no-deps --force-recreate` and the court-data switch on.

**Settings.** `GENERAL_REQUEST_REOPEN_DAYS` (default 14: a resolved request may be reopened for this long, then closes
itself) and `GENERAL_REQUEST_HEAD_ALERT_DAYS` (default 30: one alert to the department's Head of Department; the request
does not move). Both have defaults, so `.env` needs no change.

**The daily job.** `general-requests-daily` runs at 05:20 IST: it closes resolved requests past the reopen window, then
sends the 30-day head alerts, and writes a `job_runs` row with both counts.

**Commands.** `aslms general-requests close-resolved [--dry-run]`, `aslms general-requests head-alerts [--dry-run]` and
`aslms general-requests list --waiting [--department CODE]` (the open requests).

**Roll-back.** Downgrade 0043 only while no request exists. Until the portal round (row 288) the screens are not built;
the API serves requests under `/requests` and `/admin/requests`.

## 30. Cases entered by hand: re-checks and District Court refresh (row 296)

A case entered by hand for a High Court seat or an Assam district court that the court did not know (or could not be
checked) is checked again: daily for its first 30 days, then weekly. When the court's record turns up, by the re-check
or in the court data ASLMS collects, the case holder is alerted ("Court Record Found") and decides: This Is Our Case
links it (same ASLMS number, notes, movement trail and documents), Not Our Case rejects it. Nothing is linked or
assigned automatically. Found District Court cases are kept up to date like High Court cases, in the District Court
allowance.

**Deploy.** No migration. Rebuild, then recreate `api worker worker2 scheduler` with `--no-deps --force-recreate` and
the court-data switch on. Then `docker compose exec api aslms case-entries recheck --dry-run` lists what the next
05:40 run would queue per court family.

**Settings** (defaults, so `.env` needs no change): `ENTRY_LOOKUP_TTL_MINUTES` (30: how long the answer of an
officer's look-up may be saved; Save and Claim checks it again after that), `ENTRY_RECHECK_DAILY_DAYS` (30) and
`ENTRY_RECHECK_WEEKLY_DAYS` (7), the daily caps `ENTRY_RECHECK_DAILY_MAX_HC` (200) and `ENTRY_RECHECK_DAILY_MAX_DC`
(500), and `ROLLING_REFRESH_DAILY_MAX_DC` (300; 0 switches the District Court branch of the 22:00 refresh off).
`NAPIX_DC_STATUS_BATCH` (250) sets the CNRs per District Court Current Status call. Two District Court settings these
look-ups rely on: `NAPIX_DC_STATE_CODE` (18, Assam's code in the District Court state master) and
`NAPIX_DC_SEARCH_FLOOR` (50: an officer's District Court look-up is refused with "try again shortly", and the case may
be saved as a manual entry, when fewer District Court calls than this are left in the hour).

**The jobs.** `entry-recheck` (05:40 IST) queues the due re-checks, the oldest first, within the caps; each is one court
search made by the worker in its family's allowance. `hearing-update-reminders` (07:30 IST) raises "Enter What
Happened" for a case entered by hand whose hearing date passed with nothing entered; no court call. Both write a
`job_runs` row. The 20:00 status check and the 22:00 refresh now also take found District Court cases, through the
District Court client; District Court work waits while the District Court allowance is below its reserve, and never
uses the High Court's.

**Commands.** `aslms case-entries status` (entries by state and court family, re-checks due, court records waiting
for their holder), `aslms case-entries recheck [--dry-run]` (the 05:40 run by hand) and `aslms case-entries recheck
--entry REF` (one case now).

**Roll-back.** Redeploy the previous image. It has no 05:40 job, and re-check rows already on the queue fail there as a
kind it does not handle (cancel them from the queue). District Court lookups are held again in that image.

## 31. Cases entered from a sheet (row 298)

A Department Administrator (function `cases.enter_bulk`, "Enter Cases From a Sheet", with `cases.enter` in the same
department) enters a department's case register from an Excel sheet at Case Inbox, Enter From a Sheet
(`/case-entries/imports`). Three steps, each audited: **Check** (the sheet is scanned by ClamAV, read in memory and
never stored; no court call), **Check the Court Records** (one queued lookup per row, kind `entry_lookup`, lane
`request`, priority 40, within the hourly caps and the court family's allowance) and **Apply** with the plan's
12-character fingerprint (each row saved is the applying officer's own claim; a row held by another department is
never claimed; one `case_import.applied` audit row).

**Deploy.** Migration 0047: the `pre-migrate` backup, the `migrate` step, then `init` (the seed gives
`cases.enter_bulk` to Department Administrators), then rebuild and recreate `api worker worker2 scheduler web` with
`--no-deps --force-recreate` and the court-data switch on.

**Settings** (defaults, so `.env` needs no change): `CASE_IMPORT_MAX_ROWS` (500), `CASE_IMPORT_MAX_BYTES` (5,242,880),
`CASE_IMPORT_LOOKUPS_PER_HOUR_HC` (150) and `CASE_IMPORT_LOOKUPS_PER_HOUR_DC` (400): a sheet's lookups are spread over
the hours at these caps when they are queued (`not_before`). With the court-data switch off, Check the Court Records
marks the rows Court Not Reachable at once and queues nothing; they are saved as manual entries and re-checked later
(section 30).

**The job.** `case-imports-abandon` (03:50 IST) closes a sheet not applied within 7 days (status `abandoned`, audit
`case_import.abandoned`); nothing it entered is touched, because it entered nothing. No court call.

**Command.** `aslms case-entries import FILE --as EMAIL [--office CODE]` checks a sheet (a re-run with the same file
for the same department reads the open sheet again); `--lookups` queues Check the Court Records; `--apply --expect FP
[--confirm all_exact|none|3,7,12]` applies it. Exit codes (`cli/case_entries.py`): 1 the sheet still has look-ups
waiting or rows not checked, a step the workflow refuses, or `--apply` with no open check for the sheet; 2 the sheet
was refused (infected, too large, unreadable, the scanner unavailable) or bad input (no active login by that e-mail);
3 the fingerprint changed (review again); 4 the login may not.

**Roll-back.** Downgrading 0047 refuses while any sheet exists; restore the `pre-migrate` backup instead (section 6).
An older image has no `entry_lookup` handler: cancel such rows from the queue.

## 32. Precedent notes (row 253)

An officer states an issue in the Assistant and ASLMS writes a private, cited note from the court orders found by the
meaning-and-words search of section 28, one local-model call per order, every sentence checked on the server. Round 1
(row 253, the backend, deployed 15 Dec 2026) and round 2 (row 285, the screens, deployed 18 Dec 2026) are in service
with `PRECEDENT_NOTES_ENABLED=false` until the owner's live check (row 317).

**Switches and settings (`.env`, no secret).** `PRECEDENT_NOTES_ENABLED` (default false; the master switch of the
runner and of new notes; saved notes stay readable), `PRECEDENT_NOTE_CASES` (12), `PRECEDENT_NOTE_SECONDS` (300),
`PRECEDENT_CALL_SECONDS` (60), `PRECEDENT_ENTRY_TOKENS` (600), `PRECEDENT_ORDER_CHARS` (12000),
`PRECEDENT_NOTES_PER_DAY` (10 per officer per IST date) and `PRECEDENT_QUEUE_MAX` (5 waiting in all). Notes are written
only with `ASSISTANT_MODE=ollama` and `RESEARCH_INDEX_ENABLED=true`; `aslms ops preflight` warns otherwise and refuses an
order size that does not fit `ASSISTANT_OLLAMA_NUM_CTX`.

**Deploy.** `pre-migrate` backup, the `migrate` step (0048: three tables), `docker compose build`, then the app services
recreated with `--no-deps --force-recreate` and the court-data switch on. Leave `PRECEDENT_NOTES_ENABLED=false` until the
live check in the design note's Verification.

**The runner** is an asyncio task in the `api` process (no Celery task, no `job_runs` row, no court call). It writes one
version at a time and gives way to people's Assistant questions. A restart while a note is written ends the version
within about two minutes as `written` with `cut_short` and `interrupted`, or `failed`; Write Again makes a new version.

**Reading it.** `aslms precedent-notes status`, `search` and `check` and the `precedent_notes` block of `GET /admin/data-health`
(queue, recent versions, cut short, medians; counts only). Audit rows `precedent_note.requested` and
`precedent_note.written` carry counts, never the issue or the text.

**The checks (row 330).** From row 330 each field's marks are tidied first (`[S2, S3]` read as two marks; an unreadable
bracket such as `[S2-S3]` or `[S2: p. 4]` removed, its own words kept), and a cited sentence whose name, date, number,
case number or quote its own sources lack is given up to two more sources of the same order that hold it (never for an
uncited sentence or an outcome word; the holding's first sentence still decides the entry). Each field's `checks` gain
`marks_removed`, `supplemented`, `sources_added` and `added`; the version's sums and the `precedent_note.written` audit
row gain the three counts. The prompt is version 2 (every source a name, date or number comes from, one marker per
source, names as the source spells them). Notes already written are not changed.

**Roll-back.** Downgrading 0048 refuses while any note exists; restore the `pre-migrate` backup instead (section 6).

## 33. The summary writer (`ai-writer`) (rows 252, 326, 329 and 330)

The Compose service `ai-writer` (`aslms ai-writer run`) writes the AI case and order summaries with the local model,
one subject at a time, only while `SUMMARIES_ENABLED=true` and `ASSISTANT_MODE=ollama`. It makes no court call and no
row in the court fetch queue (design `summaries-no-court-wait`).

**What it waits for.**
- A person first: it starts a subject only when no Case Assistant question holds a slot and none was asked in the last
  `SUMMARY_IDLE_SECONDS` (60), and no precedent note is being written; a summary under way is cancelled within about
  0.5 s when a question or a precedent note starts (counted `yielded`, taken again later, not a failure).
- One subject at a time: the Redis lock `aslms:ai:writer` (5 minutes, renewed) also covers `aslms summaries write`.
- Background writing only (claimed cases, their judgments and final orders, failures, rewrites): a subject whose case
  has a new order still waiting for its PDF, text or reading is left out by the queue's own queries, at most
  `SUMMARY_WAIT_HOURS` (24) from the order's arrival; after that the order is left out as `no_text`. From row 329 the
  wait is applied in SQL before the queue's limit, so after the 22:00 nightly refresh the held cases never fill the
  writer's window and every subject that is not held goes on. A person's request and `aslms summaries write` never
  wait for it: they are written at once from the orders already read, and the order still being read is listed as
  "Its text has not been read yet" (`not_read_yet`); the summary then shows Out of Date and is refreshed (in the
  background for a claimed case, on the next opening otherwise). If the order is still unread after the wait, the same
  version answers "No text could be read from the order" (`no_text`) on every read; the stored version is not
  changed and no model call is made for it.

**What it does not wait for.** The court work: the request and daily lanes, the nightly refresh, the backdated load
and the order PDF downloads all run beside it (owner, 18 Dec 2026). The court workers do not use the GPU.

**Counters.** One `job_runs` row `ai_writer` every 15 minutes: `written`, `withheld`, `skipped`, `yielded`, `failed`,
`waiting` (an order summary whose order is not yet read again), `case_waiting`, `model_unready`, `waiting_idle_s`,
`model_s` and `queue`. From row 329 `case_waiting` is a gauge: the claimed cases held by the per-case wait at the
row's time (it was "background subjects passed over this quarter hour"); it is not part of `queue`. `aslms summaries
status` and the `summaries` block of `GET /admin/data-health` show the last row.

**The checks' counts of a version** (`checks`, also on the `summary.written` audit row): besides the removed
sentences by reason and `invalid_markers`, `supplemented` (sentences given added sources) and `sources_added` (labels
added). From row 329, when a sentence cites at least one source and its quote, date, number, case number or name is
missing from those sources, ASLMS adds the lowest single source, else the lowest pair, among those given that holds
them (never for an uncited sentence or an outcome word, which stay on the model's own sources); the added labels are
shown as ordinary source chips. `model_info.labels_dropped` counts the listed labels and inline marks that name no
source (an unreadable mark such as `[S2-S3]` is removed and the sentence gets its listed sources).

**When a summary is withheld (row 329, owner 20 Dec 2026).** More than half of the sentences removed, no cited
sentence left, or (an order summary) no sentence of "What the Court Decided" left (`checks.withheld` `no_decision`).
A summary's first sentence is removed like any other, with the "sentences removed" note; Case Assistant answers keep
the first-sentence rule.

**Long summaries (row 330).** The length is counted on the sentences kept after the checks (`checks.words`), against
250 words for a case and 150 for an order, with a quarter over allowed (312 and 187). A case summary still over leaves
out sentences of "What the Court Has Ordered", one at a time: those citing only procedural orders first, then those
citing only interim orders or the Case Details, then the rest, oldest first in each; never the latest order's sentence,
and never "What the Case Is About", "Where It Stands" or "Directions to the State". The count is `checks.shortened`,
shown as "ASLMS Left Out n Sentences on Earlier Orders" with a link to the Orders tab. An order summary is never
shortened. A reply still over is stored as a withheld version with `checks.withheld` `too_long`: it is counted
`withheld`, never `failed`, and is not retried until the case's sources, the model or the prompt version change (the
`too_long` failure family is retired; an open `too_long` row in `source_failures` is resolved when the subject is next
stored).

**`aslms summaries write`.** A writing whose sources are unchanged (let through only after a model or prompt change)
is stored and audited with the trigger `rewrite`; after new orders or changed Case Details it says `new_order` or
`source_changed`.

**`SUMMARY_NUM_PREDICT`.** The reply's token limit is 1500 from row 330 (1000 from row 326; each sentence comes back as
`{text, sources}`, a reply cut at the limit is not valid JSON, and a reply of 18 sentences took 954 tokens). If the
environment file sets `SUMMARY_NUM_PREDICT=700` or `1000`, the owner changes it to 1500 before the deploy.
`ASSISTANT_OLLAMA_NUM_CTX` is unchanged, so the model is not reloaded.

**Withheld summaries and the prompt version.** The prompt is version 4 from row 330 (version 3 from row 329: every
source a name, date, number or case number comes from is listed, names are spelt as the source spells them, and an
"about" sentence naming a school, office, post or scheme cites the order too; version 4 adds a history of only the
orders that decided something or directed someone to act, at most 6, a listing or hearing date not counted as a
direction, and at most 25 words a sentence). A summary withheld under an older prompt version (for example the
version 1 summaries of 18 Dec 2026, the version 2 summaries withheld on 19 Dec 2026, or the version 3 order summary
withheld `no_decision` on 21 Dec 2026) counts as out of date once the
prompt version changes: a claimed case's is written
again in the background, an unclaimed case's when it is next opened. A version withheld again under the current prompt
stays withheld (nothing loops). A written summary is not rewritten by a prompt change; `aslms summaries rewrite
--claimed|--all --yes` does that when wanted.

**Deploy (row 326).** No migration. The `.env` step above first; then `docker compose build` from a clean worktree of
`main`, and `NAPIX_ENABLED=<as now> docker compose up -d --no-deps --force-recreate api worker worker2 scheduler web
ai-writer` with the court-data switch carried. Check the switch in `api`, `worker` and `worker2`, the web build ID, and
that `aslms-backup-1` is up.

**Deploy (row 329).** No migration and no `.env` step: `docker compose build` from a clean worktree of `main`, then the
same `up -d --no-deps --force-recreate api worker worker2 scheduler web ai-writer` with the court-data switch carried,
and the same checks. The claimed version-2 withheld summaries are then rewritten at prompt version 3 in the background.

**Deploy (row 330).** No migration and no `.env` step when the environment file already says
`SUMMARY_NUM_PREDICT=1500` (otherwise set it first): `docker compose build` from a clean worktree of `main`, then the
same `up -d --no-deps --force-recreate api worker worker2 scheduler web ai-writer` with the court-data switch carried,
and the same checks. The claimed summaries withheld under prompt versions 1 to 3 are then rewritten at version 4 in the
background; written summaries are untouched (`aslms summaries rewrite --claimed --yes` rewrites them when the owner
wants).

## 34. Courts, forums and the District Court masters (rows 294 and 304)

ASLMS keeps **one `courts` list** for every court and forum before which a department may have a case (design
`manual-case-entry`, round 2; migration 0045). Each row has a level (`hc`, `dc`, `sc`, `tribunal`, `other`) and a court
family (`napix_family`): `hc` for the four Gauhati High Court seats (GAHC01 to GAHC04), `dc` for the District Court
establishments of Assam read from the District Court masters, `none` for a forum NAPIX does not cover. A district court
always comes from NAPIX; nobody types one.

**Forums** (the Supreme Court, `SCI` in the seed; other High Courts; tribunals; commissions) are kept by the Super
Administrator on Administration, Courts and Forums (function `admin.courts`, "Courts and Forums"; `/admin/courts*`,
`/admin/case-types*`), each with its own case types. Every change is audited (`court.*`, `case_type.*`); nothing is
deleted. **A forum with Open entered cases cannot be deactivated:** the server answers 409 `open_cases` with the count
("n case(s) entered for this forum are still Open; close them first"; `services/courts_admin.py`,
`deactivate_forum`). An inactive forum takes no new case; its cases stay. A forum's case-number code (2 to 10 capitals or
digits, beginning with a letter, unique among office and court codes) cannot change once a case uses it.

**The weekly job.** `masters-dc-weekly` (Sunday 04:45 IST, `aslms.enqueue_dc_masters`) only queues work on the court
fetch queue, as kind `masters` at priority `masters_dc`: the District Court chain `dc_states` (the state list, of which
Assam, `NAPIX_DC_STATE_CODE` 18, is kept; then the districts, the court complexes, the establishments and each
establishment's case types), and one `hc_case_types:<seat>` row for every active High Court seat other than the
configured one (GAHC02 to GAHC04; the Principal Seat's case types come with the daily 06:00 masters). The worker makes
the calls: a `dc_*` row is claimed only while the District Court window allows (its allowance, never the High Court's);
the three High Court seats' case types are High Court calls and count against the **High Court** allowance. Every call
is logged by the recorder in a session of its own; a call that fails is named and skipped and the run goes on. Nothing
is deleted: an establishment the court no longer lists in its district is made inactive; one whose code collides with an
office or another court is skipped and reported; one listed under two districts stays under the first.

**Reading the result.** The queued rows and any failure show on Data Collection (the queue, and Problems and Fixes,
Failed Fetches, with Retry); the call rows are in the court call log on System Health (District Court Allowance for the
`dc` calls). `aslms courts list --family dc` shows the establishments held.

**Commands** (`cli/courts.py`; each court-calling run needs the court-data switch on):

```
# what is held and what a District Court run would cost, with no call
docker compose exec api aslms masters sync --dc --dry-run
# the District Court masters now (about 286 District Court calls)
docker compose exec api aslms masters sync --dc
# the case types of the outlying High Court seats now (one High Court call each)
docker compose exec api aslms masters sync --hc-case-types GAHC02,GAHC03,GAHC04
# the courts and forums held
docker compose exec api aslms courts list [--level hc|dc|sc|tribunal|other] [--family hc|dc|none] [--q WORDS] [--inactive]
```

`aslms masters sync` without options reads the five High Court masters (as `sync-masters`). `--dry-run` goes only with
`--dc`, and `--dc` and `--hc-case-types` are run separately. Exit 1 when any call failed (named and skipped; run again),
2 when the run stopped early: an authentication error with any option (check the credentials and the token), or, for
the plain run, any court error such as an outage (run it again later). The first run after migration 0045 is row 304 (the owner decides the
hour).

## 35. Storage tidy-up: one verbatim copy per court answer (row 156)

From migrations 0049 and 0050 (design `storage-tidy-up`) every JSON answer from NAPIX is kept verbatim **once**, in
`napix_responses`. A case's dossier and Current Status history (`case_snapshots`) names the stored answer and, for a
status block, its key in it; `cases.raw` and `orders.raw` are no longer written. A stored answer can never change (the
trigger `napix_responses_frozen`; only `last_seen_at` moves) and is never purged. Order events (`order_found`,
`order_stored`) are written only for a person's request or an order dated within `ALERT_EVENT_MAX_AGE_DAYS` (default
14) of today, so every `new_order` alert is still raised; existing events are never deleted. New cause-list entries
keep a slim `raw` (the parser fields without a column and any cut original).

**Once, after the deploy that applies 0049 and 0050** (with the `migrate` step, section 6). The rows written before
are moved by a batched command that is safe while the worker runs (each batch committed on its own, rows locked by the
worker skipped and left for a later run):

```
# 1. the report: read-only, changes nothing (about 3 minutes on the dev data of 26 Dec 2026)
docker compose exec api aslms ops storage-tidy
# 2. act: snapshot payloads pointed at their answers, then the verified cases.raw and orders.raw emptied
docker compose exec api aslms ops storage-tidy --apply
# one step only, smaller batches, a shorter limit, or JSON output
docker compose exec api aslms ops storage-tidy --apply --step snapshots|cases-raw|orders-raw --batch 2000 --max-seconds 600 --format json
```

Only a value whose content is found inside a stored answer of the case is emptied; anything that cannot be verified is
counted as **kept** and left as it is. Exit 0 when done; **exit 3** when `--max-seconds` (default 1800) stopped it with
work left: run it again, it carries on. Each applying run writes one `job_runs` row (job `storage-tidy`) and, when it
changed rows, one audit row `system.storage_tidied` ("Duplicate Court Data Copies Emptied") with the counts per step and
the table sizes before and after. Run the report again afterwards: every count under "Matchable / verifiable" should be
0, apart from rows reported as kept. If a later report shows matchable rows (a database restored from an older dump),
run `--apply` again; a fetch of such a case also heals its snapshot by itself.

The apply touches `updated_at` of the `cases` and `orders` rows it empties (the `set_updated_at` trigger): the next
10-minute Insights refresh rebuilds those cases' readings once and the research index compares their case sheets once;
their content does not change.

**Measured on a scratch copy of the dev data (26 Dec 2026; 88,194 cases, 414,516 orders, 334,009 snapshots,
150,938 stored answers):** migration 0049 took about 2 minutes (the CHECK constraints read every snapshot under the
`migrate` step's lock); the report 162 s; `--apply` 247 s, 806,650 rows changed, none kept; afterwards 0 snapshots
without a reachable answer and 1,000 of 1,000 random snapshots rebuilt to their stored hash.

**Returning the space (optional, a short window).** After `--apply`, plain autovacuum makes the freed space reusable
inside the tables with no downtime. To shrink the files, stop `api`, `worker`, `worker2`, `scheduler` and `ai-writer`
(the court-data switch rule for the later `up` still holds) and run, as `POSTGRES_USER`:

```
docker compose exec postgres psql -U "$POSTGRES_USER" -d aslms -c "VACUUM (FULL, ANALYZE) case_snapshots, cases, orders"
```

It takes an ACCESS EXCLUSIVE lock on the three tables. On the scratch copy it took 12 s: `case_snapshots` 517 MB to
110 MB, `cases` 354 MB to 177 MB, `orders` 273 MB to 165 MB (about 690 MB returned); `napix_responses` (564 MB) is
untouched. Then bring the services up again as in section 6.

**Going back.** The downgrade of 0050 and 0049 restores every emptied value from the stored answers before it removes
the columns (53 s on the scratch copy, every snapshot payload, `cases.raw` and `orders.raw` back); it is for a
rehearsal on a copy, like every downgrade (section 6).

## 36. Hearing business: what happened at each new hearing (row 221)

Migration 0051 adds `hearing_business_checks` (apply with the `migrate` step, as in section 6). The 21:30 IST
`hearing-business` job registers hearings the court's own record names on or after `HEARING_BUSINESS_FROM` and queues
Show Business asks (`show_business` queue rows, priority 52, daily lane) on days 1, 3, 7 and 14 after the hearing,
at most `HEARING_BUSINESS_DAILY_MAX` a night (default 3,000; 0 queues nothing). District Court asks run only while the
District Court window allows.

- **Switch:** leave `HEARING_BUSINESS_FROM` empty until the deploy; then set it to the deploy date (ISO) in `.env` and
  recreate `api worker worker2 scheduler` with the court-data switch on. Nothing older is asked.
- **Dry run:** `docker compose exec api aslms daily-cycle hearing-business --dry-run` reports `due` and `capped`,
  rolls back and writes no `job_runs` row. The real run is `aslms daily-cycle hearing-business`.
- **Watch:** Data Collection, Automatic Collection shows the Hearing Business counts (waiting, given, not given,
  asks per check). After the first 21:30 run check the calls made against the cap.

From row 345 (`show-business-new-hearings-advisories`, no migration):

- **The 14-day end:** the job first ends every check still waiting whose hearing date is more than 14 days before the
  run's IST date. It is marked Not Recorded by the Court (`not_given`), whatever happened to its case (merged, CNR
  gone, court without a NAPIX family), with its asks and last answer kept, and its open `fetch_show_business` failure
  on Problems and Fixes resolved. This runs even when `HEARING_BUSINESS_FROM` is empty or
  `HEARING_BUSINESS_DAILY_MAX` is 0. The job's result, its `job_runs` counters and the dry run show `expired`. A queue
  row left for an ended check runs later as `skipped` (`ended`) with no call; a check whose case is no longer in
  scope is skipped as `out_of_scope` with no call.
- **The status rule:** only the input-refusal statuses (603 to 608, 619, 620, 623) or a request ASLMS refused before
  the call end a check at once (`input_refused`). 628 and any other status (601, 602, 609, 616, 624, 632 to 634, an
  unknown code) count as one empty answer and take the next ask day. The status of each call stays in
  `napix_call_log.napix_status`.
- **The counts** leave out checks of merged cases, of cases without a CNR and of courts without a NAPIX family. A
  Not Recorded check is counted by the time it ended (`updated_at`).
- **If an input-refusal code shows on valid refs** (read the first nights' calls: `SELECT napix_status, ok, count(*)
  FROM napix_call_log WHERE api LIKE '%show-business-api/showBusiness' AND created_at > <21:30> GROUP BY 1, 2`): set
  `HEARING_BUSINESS_DAILY_MAX=0` in `.env`, recreate `api worker worker2 scheduler` with the court-data switch on, and
  report it. Such a code would end good checks on their first ask.

From row 356 (`show-business-row-fixes`, migration 0054):

- **Migration 0054** (apply with the `migrate` step, section 6; after 0053 when row 209 deploys with it): the unique key
  of `case_hearings` covers court rows only, and an officer's Update After Hearing row is one per hearing date. Before
  the `migrate` step, read only: `SELECT count(*) FROM case_hearings WHERE source = 'manual' AND (bench_text IS NOT
  NULL OR causelist_type IS NOT NULL)` and `SELECT count(*) FROM (SELECT case_id, business_date FROM case_hearings
  WHERE source = 'manual' GROUP BY 1, 2 HAVING count(*) > 1) x` are both 0 (report any row found to the owner with its
  case and date; the upgrade itself stops on the second). After it, `pg_indexes` lists `ix_case_hearings_court_key`
  and `ix_case_hearings_manual_date`. No `init`.
- **The officer's record stays as written:** a full record or a Show Business answer never changes a `manual` row; the
  court's hearing of the same date is its own row beside it on the Hearings tab.
- **The status rule, on any HTTP answer:** a status on an answer other than HTTP 200 (the District Court's HTTP 400) is
  read as on HTTP 200: a `show_business` row that meets 601 or 609 there now ends `done` with an empty answer instead
  of taking the failure ladder. Only 629, 626, 627, 631 and an unreadable body are faults.

## 37. Server clock (row 209)

The authenticator app's codes change every 30 seconds and ASLMS accepts one step either side (design
totp-authenticator, decision 9), so the host clock must be synchronised; the containers use the host clock.

- **Set up:** chrony or systemd-timesyncd on the host, pointed at the State Data Centre's NTP server, or the national
  time service when no State server is given. With timesyncd: `NTP=<server>` in `/etc/systemd/timesyncd.conf`, then
  `systemctl restart systemd-timesyncd`.
- **Check:** `timedatectl` shows "System clock synchronized: yes" and "NTP service: active"; `chronyc tracking` (with
  chrony) shows an offset well under a second. A daily look is part of section 14.
- **Signs of drift:** `auth.login` audit rows with `drift` -1 or +1 for many people, then refused codes. Fix the clock;
  no setting in ASLMS widens the window.
- **Commands:** `aslms users authenticator-status [--email]` (counts by user type, or one login's state; never a
  secret); `aslms users reset-authenticator --email <super admin> --reason "<text>"` (the Super Administrator's own
  app only; every other login goes through an Authenticator App Reset ticket); `aslms ops totp-rekey [--apply]`
  (section 5).
- **Deploy (row 209):** migration 0053 with the `migrate` step (section 6), then `init` for the seed (the
  `authenticator_reset` ticket kind, `ref_second_factor` and Sign-In Security version 1 with the app switched on for
  new set-ups). The owner adds `ASLMS_TOTP_KEY` to `.env` first; without it preflight reports the variable and the app
  answers 503 until it is set. Nobody's sign-in changes until a person switches the app on.

## Pilot go-live checklist

- [ ] Rows 76, 16, 77 and 78 merged.
- [ ] `aslms ops preflight` passes with `APP_ENV=prod`.
- [ ] No port other than 443 and 80 reachable from another PC (5433, 6379, 8000, 3000 and 3310 closed).
- [ ] TLS checked from a pilot PC (the internal CA installed; `http://` redirects; another host name refused).
- [ ] Throttling checked (30 quick sign-ins give 429 `throttled`).
- [ ] EICAR refused through the proxy.
- [ ] First backup and restore check passed; the restore drill time recorded.
- [ ] PgBouncer in the path (section 18): `SHOW POOLS` lists `aslms_app` traffic, and the application's sessions in
      `pg_stat_activity` come from `pgbouncer`.
- [ ] Monitoring up (`COMPOSE_PROFILES=monitoring`): every Prometheus target up, `promtool test rules` passes, the
      Grafana overview shows live figures, a ClamAVDown test alert reached `OPS_ALERT_EMAIL` (section 17).
- [ ] Load counts and the sample check in the decisions log (`aslms ops load-report --format md`,
      `aslms ops sample-cnrs --seed <n> --format md`).
- [ ] The government mail relay live-checked with a real sign-in (row 27).
- [ ] The owner's browser checklists (rows 53 and 56).
- [ ] The mapping data for the pilot department entered.
- [ ] `ai-writer` running (`docker compose ps ai-writer`; with summaries on, System Health's Summary Writer check
      green), and `SUMMARIES_ENABLED` and `PRECEDENT_NOTES_ENABLED` as the owner set them (sections 32 and 33).
