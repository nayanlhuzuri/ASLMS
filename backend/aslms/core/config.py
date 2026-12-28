"""Central settings. Every value comes from the environment or `.env`; nothing is hard-coded.
Variable names match `.env.example` and `docs/napix_integration_notes.md` §1 (case-insensitive)."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- runtime --------------------------------------------------------------------
    # design pre-pilot-hardening, decision 2: exactly dev, test or prod; anything else stops every process at load
    app_env: Literal["dev", "test", "prod"] = Field("dev", description="dev | test | prod")
    log_level: str = "INFO"
    timezone: str = "Asia/Kolkata"

    # --- database / queue (used from migration 0001 onwards) --------------------------
    database_url_sync: str = "postgresql+psycopg://aslms:aslms@127.0.0.1:5433/aslms"
    aslms_migrate_url: str | None = None
    aslms_app_password: SecretStr | None = (
        None  # set on the aslms_app role by `aslms db-roles` (safety-fixes)
    )
    aslms_readonly_password: SecretStr | None = None
    redis_url: str | None = None
    storage_dir: str = "data/store"  # document store root (a volume in Compose)
    causelist_dir: str = "data/causelists"  # GHC website PDFs on disk, <dd-mm-yyyy>/<Type>_<date>.pdf

    # --- NAPIX eCourts High Court API (docs/napix_integration_notes.md §1) -------------
    napix_enabled: bool = False  # master switch: no call leaves the server until this is true
    napix_client_id: str | None = None
    napix_client_secret: SecretStr | None = None
    napix_dept_id: str | None = None
    napix_auth_key: SecretStr | None = None  # 16-byte AES key and IV, used as trimmed UTF-8 text
    napix_hash_key: str = "15081947"  # fixed, published in the spec
    napix_base_url: str = Field(
        "https://delhigw.napix.gov.in/nic/ecourts",
        validation_alias=AliasChoices("NAPIX_BASE_URL", "NAPIX_BASE"),
    )
    napix_est_code: str = Field(
        "GAHC01", validation_alias=AliasChoices("NAPIX_EST_CODE", "NAPIX_HC_EST_CODE")
    )
    napix_version: str = "v1.0"
    napix_state_code: str = "18"  # Gauhati High Court in the NAPIX state master (verified live, 1 Oct 2026)
    napix_rate_limit_per_min: int = 60
    napix_rate_window_seconds: int = 3600  # window length; the phase is detected (design napix-window)
    # the detected quota window (design napix-window, decisions 1-5): wait this long after the expected reset; probe
    # at most this often while the reset is late or the timing unknown (<= the 300 s precise gap); a rise of at least
    # this many remaining calls between two readings is a reset
    napix_window_margin_seconds: int = Field(60, ge=0, le=600)
    napix_window_probe_seconds: int = Field(180, ge=60, le=300)
    napix_window_reset_jump: int = Field(50, ge=10, le=500)
    napix_rate_reserve: int = 150  # calls kept for the daily cycle; the load queue stops below this
    # below this remaining hourly quota the runner claims nothing at all; between it and the rate reserve only the
    # daily and request lanes (design data-load-console, decision 4): load >= 150 > daily >= 100 > searches >= 50
    napix_live_reserve: int = 100
    # Current Status sends the CNRs in the query string: the gateway answers HTTP 414 above ~300 CNRs (live probe
    # 7 Oct 2026: 300 ok, 350 -> 414, 400+ -> 405); 250 leaves margin. The spec's maximum is 500.
    napix_status_batch: int = Field(250, ge=1, le=300)
    napix_timeout_seconds: float = 40.0
    # Current Status alone (250 CNRs a call) may wait longer: the gateway took 12-26 s in the evening and 31-40 s
    # in the daytime, so a catch-up run after the host was off at 20:00 timed out at 40 s (live, 4-5 Nov 2026)
    napix_status_timeout_seconds: float = Field(90.0, ge=40, le=300)
    napix_token_ttl_seconds: int = 3300  # when the token response carries no expires_in (manual: one hour)
    # user court searches (design cases-api, decision 13): refused below this remaining hourly quota, at most
    # this many per user per hour, and the whole request (retries included) within this many seconds
    napix_search_floor: int = 50
    # the same floor against the District Court window (design napix-window-per-family, decision 5)
    napix_dc_search_floor: int = Field(50, ge=0, le=500)
    # the District Court APIs (design manual-case-entry, round 1): Assam's code in the District Court state master
    # (18, notes §10.3; the High Court master's 18 is the Gauhati High Court), and CNRs per District Court Current
    # Status call. The round 1 live check (6 Dec 2026) answered a batch of 3 CNRs in one call, one `cases{n}` row each
    # in the order sent; the ceiling is the same gateway's query-string limit as the High Court's (HTTP 414 above about
    # 300), so the High Court's 250 is the default. Round 4 reads both (District Court lookups, dossiers and
    # status batches).
    napix_dc_state_code: str = "18"
    napix_dc_status_batch: int = Field(250, ge=1, le=300)
    # manual case entry (design manual-case-entry, decisions 30 and 41): a lookup's answer may be saved for this many
    # minutes; a manual entry of a NAPIX-covered court is re-checked daily for its first ENTRY_RECHECK_DAILY_DAYS days,
    # then every ENTRY_RECHECK_WEEKLY_DAYS (the ladder is set at save; the 05:40 IST job queues the due re-checks)
    entry_lookup_ttl_minutes: int = Field(30, ge=5, le=240)
    entry_recheck_daily_days: int = Field(30, ge=1, le=365)
    entry_recheck_weekly_days: int = Field(7, ge=1, le=90)
    # the re-checks queued a day per court family by the 05:40 IST job, the oldest due first (decision 41, round 4)
    entry_recheck_daily_max_hc: int = Field(200, ge=0, le=5000)
    entry_recheck_daily_max_dc: int = Field(500, ge=0, le=5000)
    # bulk entry from a sheet (design manual-case-entry, decision 49, round 6): the sheet's size and rows; the court
    # lookups of one sheet queued at most this many an hour per court family (queue work in the family's window)
    case_import_max_rows: int = Field(500, ge=1, le=5000)
    case_import_max_bytes: int = Field(5_242_880, ge=10_000, le=20_971_520)
    case_import_lookups_per_hour_hc: int = Field(150, ge=1, le=5000)
    case_import_lookups_per_hour_dc: int = Field(400, ge=1, le=5000)
    napix_search_per_user_hour: int = 30
    napix_search_timeout_seconds: float = 60.0
    # the data-health connectivity check (design audit-screens, decision 10): one Overview call at most this often
    napix_health_check_min_seconds: int = Field(60, ge=10, le=3600)
    # the runner pauses after this many items in a row failed with NapixUnavailable, for this many seconds (design
    # safety-fixes, decision 8)
    napix_fault_streak: int = Field(5, ge=3, le=50)
    napix_fault_pause_seconds: int = Field(300, ge=60, le=3600)
    # an advocate court search stores this many new cases in the request; when the court's distinct cases number at
    # most STORE_MAX the rest are stored in the background, otherwise not at all (design safety-fixes, decision 12)
    napix_advocate_store_now: int = Field(25, ge=1, le=100)
    napix_advocate_store_max: int = Field(300, ge=25, le=2000)
    # the connection budget (design followups-oct, decisions 2 to 4): the api's apart writes (NAPIX call rows, apart
    # audit rows) use a small engine of their own; at most NAPIX_REQUEST_SLOTS api requests per process wait on NAPIX
    # at once, each holding one connection, and a request waits this long for a slot, holding none, before 503
    # `napix_busy`. Slots + 2 workers + 1 scheduler + apart pool + a reserve of 4 must not exceed PgBouncer's pool.
    db_apart_pool_size: int = Field(3, ge=1, le=10)
    db_apart_pool_timeout_seconds: int = Field(10, ge=1, le=60)
    napix_request_slots: int = Field(6, ge=1, le=30)
    napix_request_wait_seconds: int = Field(20, ge=0, le=60)
    pgbouncer_default_pool_size: int = Field(20, ge=1, le=1000)

    # --- authentication and the first super admin ------------------------------------------
    aslms_jwt_secret: SecretStr | None = None  # required to issue tokens; the API refuses to start without it
    aslms_access_token_minutes: int = 30  # capped at the session's end (design session-timeout, decision 8)
    # sign-in sessions (design session-timeout, decision 21): signed out after SESSION_IDLE_MINUTES without the
    # person's own activity, warned SESSION_WARNING_SECONDS before, and ended SESSION_MAX_HOURS after the code step
    session_idle_minutes: int = Field(30, ge=2, le=240)
    session_warning_seconds: int = Field(120, ge=30, le=600)
    session_max_hours: int = Field(12, ge=1, le=24)
    aslms_superadmin_email: str | None = None  # created by `aslms seed` when both are set; never logged
    aslms_superadmin_password: SecretStr | None = None
    # e-mailed sign-in codes (design otp-and-profile, decisions 2-4): a code at every sign-in, no device trust
    otp_ttl_minutes: int = 10
    otp_max_attempts: int = 5
    otp_resend_seconds: int = 120  # a new code for the same login and purpose at most this often
    otp_max_per_hour: int = 10  # codes per login per hour across purposes
    login_max_failures: int = 10  # failed passwords or codes per login inside the window lock it
    login_lock_minutes: int = 15
    # the authenticator app (design totp-authenticator, decisions 6, 7 and 10): the secret is AES-256-GCM under
    # ASLMS_TOTP_KEY (32 random bytes, URL-safe base64; never equal to ASLMS_JWT_SECRET; a sealed offline copy is kept);
    # ASLMS_TOTP_KEY_PREVIOUS decrypts only, during a rotation (`aslms ops totp-rekey`)
    aslms_totp_key: SecretStr | None = None
    aslms_totp_key_previous: SecretStr | None = None
    auth_totp_issuer: str = Field("ASLMS", min_length=1, max_length=40)
    auth_totp_setup_minutes: int = Field(15, ge=5, le=60)
    auth_totp_setup_attempts: int = Field(5, ge=1, le=10)
    auth_totp_setups_per_hour: int = Field(5, ge=1, le=20)

    # --- documents and uploads (design documents-uploads, decisions 1, 2, 4, 10) -----------------------
    upload_max_bytes: int = 20 * 1024 * 1024  # 20 MB per file, below ClamAV's default StreamMaxLength (25 MB)
    clamav_host: str = "localhost"  # Compose sets `clamav`
    clamav_port: int = 3310
    clamav_timeout_seconds: float = 30.0
    text_extract_batch: int = 50  # documents per `aslms.extract_pending_text` run

    # --- custody and workflow (design custody-workflow, decisions 12, 14, 18) ---------------------------
    attachments_max_files: int = 5  # new files per note, each within UPLOAD_MAX_BYTES
    note_max_chars: int = 20_000
    note_drafts_max: int = 20  # drafts per holder per case

    # --- mail and alerts (design alerts-notifications, decisions 2, 4, 6, 10, 11, 15, 17, 19) -------------
    mail_backend: str = (
        "auto"  # auto | api | smtp | console; auto prefers the API token, then SMTP, then console
    )
    mailtrap_api_token: SecretStr | None = None  # never logged
    mailtrap_api_url: str | None = None  # the sending or the sandbox URL
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None  # never logged
    smtp_starttls: bool = True
    smtp_from: str | None = None  # the sender address (every backend), on a verified domain
    smtp_from_name: str = "ASLMS"
    mail_timeout_seconds: float = 20.0
    portal_base_url: str = "http://localhost:3000"  # links in mails: <base>/cases/<ref>
    alert_hearing_lookahead_days: int = 7
    alert_critical_hours: int = 48
    court_sitting_time: str = "10:30"  # IST; the hearing alert's due time on its date
    alert_event_max_age_days: int = 14  # an order or a disposal older than this raises no alert
    alert_event_overlap_minutes: int = 30  # the event scan re-reads this much of the previous run's window
    alert_info_expire_days: int = 14  # informational alerts expire after this
    alert_compliance_expire_days: int = 30
    alert_listed_from: str = "18:30"  # IST; the hourly sweep raises listed-for-tomorrow alerts from this time
    request_due_soon_days: int = 2
    notify_max_attempts: int = 3
    notify_batch: int = 200

    # --- SourceTrace (design sourcetrace-connector, decisions 2, 7, 14, 15) ------------------
    sourcetrace_base_url: str | None = None
    sourcetrace_api_key: SecretStr | None = None  # never logged, never stored in an ingestion record
    sourcetrace_enabled: bool = False  # off: nothing is sent; on: still nothing until a real connector exists
    sourcetrace_batch: int = Field(20, ge=1, le=1000)  # documents per 5-minute run
    sourcetrace_run_seconds: float = Field(240.0, gt=0)  # a run stops claiming after this
    sourcetrace_timeout_seconds: float = Field(60.0, gt=0)  # one send, the document row locked meanwhile
    sourcetrace_max_attempts: int = Field(5, ge=1, le=20)  # then the document is `failed`

    # --- the Case Assistant (design assistant, decisions 2, 5, 6, 7, 8, 9 and 12) ------------------
    # off: no question is taken; preview: PostgreSQL full-text search over the stored court-record text (dev and
    # test only, refused in prod); sourcetrace: SourceTrace (not implemented until row 36, so it behaves as off);
    # ollama: a local model served by Ollama on the ASLMS host or a Government server (design assistant-ollama), allowed
    # in prod, never a cloud model; it reads one case's internal records only after the switch on that case's
    # Assistant tab, and never drafts
    assistant_mode: Literal["off", "preview", "sourcetrace", "ollama"] = "off"
    assistant_questions_per_hour: int = Field(30, ge=1, le=500)  # per user
    assistant_question_max_chars: int = Field(2000, ge=100, le=2000)
    assistant_messages_per_conversation: int = Field(200, ge=2, le=2000)
    assistant_timeout_seconds: float = Field(45.0, gt=0, le=300)  # one question, the person waiting
    assistant_history_turns: int = Field(6, ge=0, le=50)  # question and answer pairs sent with a question
    assistant_max_focus_cases: int = Field(1000, ge=1, le=10_000)  # my-cases scope
    assistant_max_filing_sources: int = Field(1000, ge=1, le=10_000)  # the filing allow-list
    assistant_preview_passages: int = Field(8, ge=1, le=50)
    assistant_preview_sql_ms: int = Field(8000, ge=100, le=60_000)  # SET LOCAL statement_timeout
    # --- the local Case Assistant model (design assistant-ollama, decisions 7, 11 to 13 and 16; no secret, no API key)
    assistant_ollama_url: str = "http://host.docker.internal:11434"
    assistant_ollama_model: str = "qwen3.5:4b"
    assistant_ollama_num_ctx: int = Field(16384, ge=2048, le=131_072)
    assistant_ollama_num_predict: int = Field(800, ge=64, le=4096)
    assistant_ollama_keep_alive: str = Field("-1", pattern=r"^-?\d+(s|m|h)?$")
    assistant_ollama_timeout_seconds: float = Field(30.0, ge=1, le=280)  # the model's share of one question
    assistant_ollama_slots: int = Field(
        1, ge=1, le=8
    )  # questions at once per api process (OLLAMA_NUM_PARALLEL)
    assistant_ollama_slot_wait_seconds: float = Field(20.0, ge=0, le=60)
    assistant_ollama_sources: int = Field(6, ge=1, le=12)  # court passages
    assistant_ollama_source_chars: int = Field(4000, ge=500, le=12_000)
    assistant_ollama_history_turns: int = Field(
        2, ge=0, le=6
    )  # earlier questions (and answers unless `none`)
    # design assistant-polish, decision 2: what of the earlier answers goes to the model (`full` is round 1's)
    assistant_ollama_history_answers: Literal["none", "short", "full"] = "none"
    assistant_ollama_internal_chars: int = Field(12_000, ge=0, le=30_000)  # 0 sends no internal records
    assistant_ollama_hearings: int = Field(10, ge=0, le=50)  # also applies to listings
    # design assistant-ollama-work, decision 4: the rows stored and shown per My Work answer (the owner's 25 the bound)
    assistant_work_rows: int = Field(25, ge=5, le=25)

    # --- the research index (design research-index, decisions 5 to 7, 15, 17, 21, 22 and 30 to 31; no secret) ------
    # the master switch of the 5-minute job, the CLI's embedding and the Assistant's meaning list; with it false chunks
    # can still be cut (`aslms research-index run --chunks-only`) and nothing calls Ollama
    research_index_enabled: bool = False
    # the local embedding model on the same Ollama server as ASSISTANT_OLLAMA_URL (never a cloud model)
    research_embed_model: str = "embeddinggemma:300m"
    research_embed_keep_alive: str = Field("-1", pattern=r"^-?\d+(s|m|h)?$")
    research_embed_on_cpu: bool = False  # adds num_gpu 0 for a GPU that cannot hold both models
    research_embed_batch: int = Field(16, ge=1, le=256)  # inputs per embedding call (halved on CPU)
    research_job_seconds: int = Field(60, ge=5, le=280)  # wall time of one 5-minute job run
    research_query_embed_seconds: float = Field(5.0, ge=0.5, le=30)  # a question's vector, else words only
    research_candidates: int = Field(100, ge=10, le=1000)  # items per ranked list
    research_exact_max: int = Field(20_000, ge=0, le=200_000)  # chunks at or under this are scanned exactly
    research_ef_search: int = Field(100, ge=10, le=1000)  # SET LOCAL hnsw.ef_search

    # --- similar cases and case summaries (design similar-and-summaries, decision 28; no secret) ---------------------
    # the master switch of the `ai-writer` service and the summary request endpoints; the writer runs only when
    # ASSISTANT_MODE is ollama (preflight warns otherwise); stored versions stay readable when it is off
    summaries_enabled: bool = False
    summary_source_chars: int = Field(
        36_000, ge=2_000, le=200_000
    )  # the sources' budget, capped by the context
    summary_num_predict: int = Field(
        1500, ge=100, le=4000
    )  # the reply's token limit (design summaries-no-court-wait, decision 11; 1500 from summaries-long-cases, decision 2)
    summary_timeout_seconds: int = Field(90, ge=10, le=900)  # one writing's model call
    summary_idle_seconds: int = Field(
        60, ge=0, le=3600
    )  # no question asked in this many seconds before a writing
    summary_wait_hours: int = Field(
        24, ge=0, le=720
    )  # background writing only: a case's new order's text and reading are waited for this long
    summary_requests_per_hour: int = Field(20, ge=1, le=500)  # per person (429 too_many_requests)
    summary_order_background: bool = (
        True  # claimed cases' judgments and final orders written in the background
    )
    similar_cases_top: int = Field(10, ge=1, le=50)  # items in Similar Cases and Find Cases Like This

    # --- precedent notes (design precedent-notes, decisions 7, 9, 10, 16 and 22; no secret) -------------------------
    # the master switch of the precedent runner in the api process and of new notes; notes are written only when
    # ASSISTANT_MODE is ollama and RESEARCH_INDEX_ENABLED is true (preflight warns otherwise); saved notes stay readable
    precedent_notes_enabled: bool = False
    precedent_note_cases: int = Field(12, ge=3, le=25)  # the most cases a note may carry
    precedent_note_seconds: int = Field(
        300, ge=60, le=1800
    )  # a note's own working time (search and model calls)
    precedent_call_seconds: int = Field(60, ge=10, le=280)  # one entry's model call
    precedent_entry_tokens: int = Field(600, ge=200, le=1500)  # one entry's reply (num_predict)
    precedent_order_chars: int = Field(12_000, ge=4_000, le=30_000)  # the text given for one order
    precedent_notes_per_day: int = Field(10, ge=1, le=100)  # versions requested per officer per IST date
    precedent_queue_max: int = Field(5, ge=1, le=50)  # versions waiting in all (503 precedent_busy beyond)

    # --- dashboards and reports (design reports-dashboards, decisions 2, 5, 12) ------------------
    report_max_range_days: int = Field(366, ge=1, le=1000)  # hearings-disposals period
    report_health_max_days: int = Field(92, ge=1, le=1000)  # data-health period
    report_xlsx_max_rows: int = Field(5000, ge=1, le=50_000)  # case rows per Excel section
    report_pdf_max_rows: int = Field(1000, ge=1, le=50_000)  # case rows per PDF section
    report_statement_timeout_seconds: int = Field(30, ge=1, le=300)  # SET LOCAL statement_timeout
    dashboard_list_size: int = Field(10, ge=1, le=50)  # rows in each dashboard list

    # --- the data-load console (design data-load-console, decision 8) ------------------------
    data_load_estimate_window_days: int = Field(7, ge=1, le=30)  # rates measured over this many days

    # --- department discovery (design department-discovery, decisions 5, 6 and 14; owner's decisions of 14 Oct 2026)
    # calls per detected quota window that discovery-lane rows may make (0 stops discovery claims; rows wait)
    napix_discovery_share: int = Field(100, ge=0, le=1000)
    # automatic sweeps cover registration years from this one to the current year; older years only on request
    discovery_from_year: int = Field(2025, ge=1950)

    # --- next dates from orders (design next-date-extraction, decision 20) ------------------
    next_date_batch: int = Field(500, ge=1, le=5000)  # orders read per 5-minute `next-dates-read` run
    next_date_unclear_days: int = Field(
        30, ge=7, le=120
    )  # an unclear current order asks for a date this long
    next_date_max_ahead_days: int = Field(
        548, ge=90, le=1095
    )  # a read or entered date at most this far ahead

    # --- order sections (design order-sections, decision 23): orders read per 5-minute `order-sections` run -------
    order_sections_batch: int = Field(500, ge=1, le=5000)
    # each part of the readings' data-health block (counts, checks) runs under this statement timeout; a part that
    # runs out of time is left out and named (design order-sections-review-advisories, decision 12)
    order_sections_status_timeout_seconds: int = Field(10, ge=1, le=60)

    # --- State Insights (design state-insights, decisions 12, 25, 27 and 30) ---------------------------------------
    # the overview and case-list statement timeout (503 `insights_timeout` past it) and the export's
    insights_statement_timeout_seconds: int = Field(30, ge=1, le=300)
    insights_export_timeout_seconds: int = Field(90, ge=1, le=900)
    # the export caps: Excel rows (the About sheet says "First N of M" above it) and PDF rows (the owner's 2,000)
    insights_xlsx_max_rows: int = Field(100_000, ge=1, le=1_000_000)
    insights_pdf_max_rows: int = Field(2_000, ge=1, le=20_000)
    # cases whose readings are rebuilt per run of the 10-minute `insights-refresh` beat, oldest first
    insights_refresh_batch: int = Field(5_000, ge=1, le=50_000)
    # how far a fact row's watermark may fall behind its build's start for a transaction still open at the build
    # (design state-insights-review-advisories, decision 1); 0 = the build's own start
    insights_dirty_lookback_minutes: int = Field(60, ge=0, le=1440)

    # --- court data freshness (design court-data-freshness, decisions 3, 8, 14 and 19) ------------------
    # disposed cases: a dossier refresh every EVERY_DAYS for DAYS after disposal, at most DAILY_MAX a night (0 = off)
    disposed_refresh_days: int = Field(365, ge=90, le=730)
    disposed_refresh_every_days: int = Field(28, ge=7, le=60)
    disposed_refresh_daily_max: int = Field(1000, ge=0, le=5000)
    # design rolling-case-refresh, decision 5: the nightly refresh of cases not disposed (22:00 IST); a safety cap on
    # its night's quota, not a target (0 = off)
    rolling_refresh_daily_max: int = Field(12000, ge=0, le=50000)
    # design manual-case-entry, decision 48: the same refresh's District Court branch, its own cap in the District
    # Court window (0 = off)
    rolling_refresh_daily_max_dc: int = Field(300, ge=0, le=5000)
    # design show-business-new-hearings, decisions 3 and 6: the 21:30 IST Show Business asks of new hearings. Only
    # hearings on or after HEARING_BUSINESS_FROM (an ISO date; empty = off: nothing registered or queued) are asked;
    # HEARING_BUSINESS_DAILY_MAX caps the asks queued a night (0 queues nothing, the rest stay due)
    hearing_business_from: date | None = None
    hearing_business_daily_max: int = Field(3000, ge=0, le=20000)
    # the evening recheck of held lists skips a list fetched or checked within this many minutes; the 06:30 run
    # also rechecks today's lists while CAUSELIST_RECHECK_MORNING is on (owner's answer (a), 21 Oct 2026)
    causelist_recheck_fresh_minutes: int = Field(180, ge=30, le=720)
    causelist_recheck_morning: bool = True
    # design causelist-day-gap-sweep, decision 3: a missing cause-list day within this many days goes to the daily lane
    # (priority 22; yesterday to tomorrow at 20), an older one to the load lane; the catch-up's window (decision 5)
    causelist_catchup_days: int = Field(7, ge=0, le=31)
    # design general-requests, decisions 11, 23 and 27: a resolved request may be reopened for this many days and then
    # closes itself (the 05:20 IST job); a request still open this many days after it was raised or reopened alerts the
    # department's Head of Department once (the request does not move)
    general_request_reopen_days: int = Field(14, ge=1, le=90)
    general_request_head_alert_days: int = Field(30, ge=1, le=365)
    # napix_call_log retention (owner decision 12): rows older than KEEP_DAYS IST days are deleted nightly in batches
    napix_call_log_keep_days: int = Field(730, ge=365, le=3650)
    napix_call_log_purge_batch: int = Field(5000, ge=500, le=50_000)
    napix_call_log_purge_max_seconds: int = Field(600, ge=60, le=3600)

    # --- deployment (design deployment-checklist, decisions 3 and 13) ------------------------
    # read by `aslms ops preflight` only: the cluster superuser, the Redis password and the portal's cookie flag;
    # the api, worker and scheduler get POSTGRES_PASSWORD blanked by Compose
    postgres_user: str = "aslms"
    postgres_password: SecretStr | None = None
    redis_password: SecretStr | None = None
    cookie_secure: bool = True
    # the backup service (`aslms ops backup-scheduler`): dumps, roles and the store mirror under BACKUP_DIR at minute 30
    # of every BACKUP_INTERVAL_HOURS hours (IST); retention prunes dump sets only, never the store mirror
    backup_dir: str = "backups"
    backup_interval_hours: int = Field(6, ge=1, le=24)
    backup_keep_recent_hours: int = Field(48, ge=1, le=24 * 30)
    backup_keep_daily: int = Field(14, ge=0, le=366)
    backup_keep_weekly: int = Field(8, ge=0, le=520)
    backup_keep_monthly: int = Field(12, ge=0, le=240)
    backup_keep_premigrate: int = Field(5, ge=1, le=100)

    # --- monitoring (design deployment-checklist, Part B, decisions 22-25) ----------------------------
    # read by preflight: the Grafana admin and Flower passwords (Compose passes them to those services), the active
    # Compose profiles (prod refuses a stack without `monitoring`) and the address Alertmanager mails
    grafana_admin_password: SecretStr | None = None
    flower_basic_auth: SecretStr | None = None  # user:password[,user:password]
    compose_profiles: str = ""
    ops_alert_email: str | None = None
    # the API's request metrics (decision 24): served by the API lifespan on this port inside the Compose network
    # only (Compose sets 9100); 0, the default for host runs and tests, opens no listener (the counting still runs)
    api_metrics_port: int = Field(0, ge=0, le=65535)
    # the operations exporter (`aslms ops metrics`, decision 23): readings cached this long, each database read
    # under this statement timeout; the probes and the disk paths it reports (a blank probe URL is not probed)
    ops_metrics_cache_seconds: int = Field(60, ge=5, le=600)
    ops_metrics_statement_timeout_seconds: int = Field(10, ge=1, le=60)
    ops_probe_portal_url: str = "https://proxy/api/health"
    ops_probe_web_url: str = "http://web:3000/api/health"
    ops_probe_api_url: str = "http://api:8000/health"
    ops_probe_timeout_seconds: float = Field(5.0, gt=0, le=30)
    ops_disk_paths: str = "/data,/backups"

    # --- the System health screen (design api-health-checker, decision 17) -----------------------------
    # a court API is tested at most once per HEALTH_TEST_API_MIN_SECONDS by anyone; a person makes at most
    # HEALTH_TEST_PER_USER_HOUR tests an hour; one test waits at most HEALTH_TEST_TIMEOUT_SECONDS for the court. The
    # pool card reads "connects directly" when DATABASE_URL_SYNC is not HEALTH_POOL_ADDRESS; the direct database card
    # probes HEALTH_POSTGRES_DIRECT_HOST:PORT without credentials
    health_test_api_min_seconds: int = Field(60, ge=10, le=3600)
    health_test_per_user_hour: int = Field(30, ge=1, le=200)
    health_test_timeout_seconds: float = Field(30.0, gt=0, le=40)
    health_pool_address: str = "pgbouncer:6432"
    health_postgres_direct_host: str = "postgres"
    health_postgres_direct_port: int = Field(5432, ge=1, le=65535)
    # --- the System health request console (design system-health-inspector, decision 17) ---------------
    # the NAPIX PDFs served behind admin.service_health (a read-only mount of docs/specs/pdf on the api); "Check token"
    # at most once per HEALTH_TOKEN_CHECK_MIN_SECONDS by anyone; the full decrypted answer up to HEALTH_RAW_MAX_BYTES
    napix_docs_dir: str = "/app/napix-docs"
    health_token_check_min_seconds: int = Field(600, ge=60, le=86400)
    health_raw_max_bytes: int = Field(2_000_000, ge=10_000, le=20_000_000)

    @field_validator("hearing_business_from", mode="before")
    @classmethod
    def _empty_date_is_off(cls, v: object) -> object:
        """`HEARING_BUSINESS_FROM=` (empty, the default in `.env.example`) switches the feature off."""
        return None if isinstance(v, str) and not v.strip() else v

    @model_validator(mode="after")
    def _reserves_ordered(self) -> Settings:
        """Decision 4: searches stop first, then the daily cycle, then the load."""
        if not (self.napix_search_floor <= self.napix_live_reserve <= self.napix_rate_reserve):
            raise ValueError(
                "NAPIX_SEARCH_FLOOR <= NAPIX_LIVE_RESERVE <= NAPIX_RATE_RESERVE must hold "
                f"({self.napix_search_floor}, {self.napix_live_reserve}, {self.napix_rate_reserve})"
            )
        return self

    @model_validator(mode="after")
    def _advocate_store_ordered(self) -> Settings:
        """NAPIX_ADVOCATE_STORE_NOW <= NAPIX_ADVOCATE_STORE_MAX (design safety-fixes, decision 12)."""
        if self.napix_advocate_store_now > self.napix_advocate_store_max:
            raise ValueError(
                "NAPIX_ADVOCATE_STORE_NOW <= NAPIX_ADVOCATE_STORE_MAX must hold "
                f"({self.napix_advocate_store_now}, {self.napix_advocate_store_max})"
            )
        return self

    @model_validator(mode="after")
    def _session_limits(self) -> Settings:
        """SESSION_WARNING_SECONDS is less than the idle time (design session-timeout, decision 21)."""
        if self.session_warning_seconds >= self.session_idle_minutes * 60:
            raise ValueError(
                "SESSION_WARNING_SECONDS must be less than SESSION_IDLE_MINUTES in seconds "
                f"({self.session_warning_seconds} s, {self.session_idle_minutes} min)"
            )
        return self

    @model_validator(mode="after")
    def _discovery_year(self) -> Settings:
        """DISCOVERY_FROM_YEAR lies between 1950 and the current year."""
        from aslms.core.clock import today_ist

        if self.discovery_from_year > today_ist().year:
            raise ValueError(
                f"DISCOVERY_FROM_YEAR must not be after the current year ({self.discovery_from_year})"
            )
        return self

    @property
    def is_prod(self) -> bool:
        return self.app_env == "prod"

    @property
    def migrate_url(self) -> str:
        return self.aslms_migrate_url or self.database_url_sync

    @property
    def napix_configured(self) -> bool:
        """Credentials present *and* the master switch on."""
        return self.napix_enabled and all(
            [self.napix_client_id, self.napix_client_secret, self.napix_dept_id, self.napix_auth_key]
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


APP_ENV_FATAL = "preflight fatal: APP_ENV: must be dev, test or prod"


def is_app_env_error(exc: ValidationError) -> bool:
    """True when the settings failed because `APP_ENV` is not dev, test or prod (design pre-pilot-hardening,
    decision 2), so a command can print `APP_ENV_FATAL` instead of a traceback that echoes the value."""
    return any(tuple(err.get("loc") or ())[:1] == ("app_env",) for err in exc.errors())
