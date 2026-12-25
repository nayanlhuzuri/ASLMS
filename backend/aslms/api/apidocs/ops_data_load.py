"""Data Collection (`data-load`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

READERS = fn("admin.data_load", "reports.state", "admin.napix_refetch", "admin.masters_sync")
MANAGER = fn("admin.data_load")
NO_CALL = " Never calls the court; writes nothing."
TIMEOUT = {503: "search_timeout"}
QUEUED = " Nothing calls the court here: the work is queued for the background worker. Audited."

OPS: dict[str, Op] = {
    "GET /admin/data-load": Op(
        "Read the Collection Progress",
        "The collection settings, the backdated load's period and totals, the work left by kind, failures, the "
        "hour's High Court allowance by queue lane with the District Court allowance beside it (its `dc` block), "
        "the estimated finish with its basis (or why there is none), and "
        "the state of the automatic collection. A query that runs too long answers 503 `search_timeout`."
        + NO_CALL,
        READERS,
        errors=TIMEOUT,
    ),
    "GET /admin/data-load/coverage": Op(
        "Read Collection Coverage Month by Month",
        "For each month (`YYYY-MM`, by default the load period, at most 36 months): days, lists, entries, cases "
        "with and without details, orders, work left and failures." + NO_CALL,
        READERS,
        errors={400: "bad_period bad_range", 503: "search_timeout"},
    ),
    "GET /admin/data-load/overview": Op(
        "Read the Collection Overview",
        "The Overview tab: the automatic collection's state and position, cause-list days of the period up to "
        "today, every case and order held, what is still to fetch in every lane, the problem counts and the "
        "estimate as two dates." + NO_CALL,
        READERS,
        errors=TIMEOUT,
    ),
    "GET /admin/data-load/pulse": Op(
        "Read the Live Collection Figures",
        "The live figures a client polls every few seconds: the High Court allowance window (`window`) and the "
        "District Court one (`dc_window`), the queue by kind in every "
        "lane, what is being fetched now (no references), recent calls and request-lane work. Polling never "
        "counts as the person's activity for the session time-out." + NO_CALL,
        READERS,
    ),
    "GET /admin/data-load/schedule": Op(
        "Read the Collection Schedule",
        "The daily schedule of court-data jobs in plain words with each job's last run where one is recorded, "
        "and the daily updates of the last seven days." + NO_CALL,
        READERS,
    ),
    "GET /admin/data-load/duplicates": Op(
        "List Possible Duplicate Cases",
        "Merged cases, court-duplicate links, or provisional cases waiting for review (`kind`), with ASLMS "
        "reference number, CNR and case number only. `q` is the case search (CNR, reference, case number or "
        "words) and keeps a row when either of its cases matches; `total_all` is the count without it. `dir` "
        "is `desc` (newest first, the default) or `asc`. Paging with `limit` and `offset`." + NO_CALL,
        READERS,
        errors={400: "bad_input bad_q bad_sort"},
    ),
    "GET /admin/data-load/gaps": Op(
        "List Data Gaps",
        "By `kind`: `cases` (cases held without their court record, with the state of the fetch), `orders` "
        "(orders whose PDF is not available at the court or failed) or `order_checks` (order readings that "
        "differ from what is held or carry a flag about the text; `check` names one), paged, with counts by state "
        "and the documents without searchable text. References, CNRs, case and order numbers, dates and printed "
        "identifiers only, never body or title text." + NO_CALL,
        READERS,
        errors={400: "bad_input", 503: "search_timeout"},
    ),
    "POST /admin/data-load/preview": Op(
        "Preview a Backdated Load",
        "For a date range: the days by state and the court calls the new days would need. Writes nothing and "
        "makes no call.",
        MANAGER,
        errors={400: "bad_input bad_range"},
    ),
    "POST /admin/data-load/start": Op(
        "Start a Backdated Load",
        "Queues every day of the range in the load lane. A range holding days already collected answers 409 "
        "`already_held` with the counts, writing nothing, until `held` says whether to skip or refetch them."
        + QUEUED,
        MANAGER,
        errors={400: "bad_input bad_range", 409: "already_held"},
    ),
    "POST /admin/data-load/pause": Op(
        "Pause the Backdated Load",
        "Pauses the backdated load at the next pick-up by any worker; the daily cycle and requests keep "
        "running. A load already paused answers 409 `no_change`. Audited.",
        MANAGER,
        errors={400: "bad_reason", 409: "no_change"},
    ),
    "POST /admin/data-load/resume": Op(
        "Resume the Backdated Load",
        "Resumes a paused backdated load. A load already running answers 409 `no_change`. Audited.",
        MANAGER,
        errors={409: "no_change"},
    ),
    "PUT /admin/data-load/order": Op(
        "Choose What the Load Fetches First",
        "Sets the load's order (a preset and an optional period inside the load period brought forward) and "
        "re-orders every waiting load entry. Audited.",
        MANAGER,
        errors={400: "bad_input bad_period bad_range"},
    ),
    "POST /admin/data-load/fetch": Op(
        "Fetch Cases From the Court",
        "Fetches cases from the court by CNR, case number or party name. Without `force`, a case already held "
        "with its details answers 409 `already_held` (with the cases) and a party name searched before 409 "
        "`searched_before`, with no call; repeat with `force: true` to go ahead. Results are summaries with "
        "`visible`. Audited.",
        MANAGER,
        court="Guarded like a court search: refused when court collection is switched off (503 `napix_off`), "
        "when the hourly allowance is below its floor (503 `napix_budget`) or when the caller has used their "
        "court searches for the hour (429 `search_limit`).",
        errors={
            400: "bad_input",
            409: "already_held searched_before",
            429: "search_limit",
            502: "napix_unavailable",
            503: "napix_off napix_budget napix_busy",
            504: "napix_timeout",
        },
    ),
    "POST /admin/data-load/fetch-details": Op(
        "Queue the Details of Found Cases",
        "Queues the court records of found cases in the request lane. Cases whose details are held are reported "
        "as `already_held` and queued only with `force`." + QUEUED,
        MANAGER,
        errors={400: "bad_input"},
    ),
    "POST /admin/data-load/duplicates/scan": Op(
        "Scan for Duplicate Cases Now",
        "Runs the duplicate rules over every case now: provisional cases merged into the court's case where the "
        "rules are sure, court duplicates linked, the rest listed for review. Nothing is deleted. Audited.",
        MANAGER,
    ),
    "GET /admin/data-load/collect/day": Op(
        "Check a Day Before Collecting It",
        "For one date (`date`): the day's current lists and the cases listed, with details, never fetched, "
        "refreshed in the last six hours or without a court reference; what `scope` (`never` or `all`) would "
        "fetch, the calls it needs and the use-everything panel. Writes nothing.",
        MANAGER,
        errors={400: "no_lists date_in_future too_many bad_input"},
    ),
    "POST /admin/data-load/collect/list/check": Op(
        "Check a List of Cases Before Collecting It",
        "Reads each line as an ASLMS reference number, id, CNR or case number and answers the counts, the calls "
        "and the use-everything panel. Writes nothing.",
        MANAGER,
        errors={400: "bad_input too_many"},
    ),
    "POST /admin/data-load/collect": Op(
        "Collect Court Data Now",
        "Collects at once: `cases` (1 to 20 cases: each case's details unless fetched in the last ten minutes, "
        "then every order PDF it lacks), or `list` or `day` (in bulk, using the whole allowance; one bulk "
        "request at a time, 409 `bulk_running` naming who asked, what and since when). The answer comes at once "
        "with the request id; the worker carries the request out." + QUEUED,
        MANAGER,
        errors={400: "bad_input no_lists date_in_future too_many", 409: "bulk_running"},
    ),
    "GET /admin/data-load/requests": Op(
        "List Collection Requests",
        "The last seven days' collection requests (Collect Now, the refetch and reference-list buttons, Fetch "
        "Details) with their live progress, whether the collector is working, and the court's limit.",
        READERS,
    ),
    "GET /admin/data-load/requests/{request_id}": Op(
        "Read a Collection Request",
        "One request: its items, paged, with their states, the per-case result of a small request and the steps "
        "of its progress. `q` (2 to 100 characters) keeps the items whose reference holds every word or whose "
        "case matches the case search; `items_total` counts the items listed and `total_all` those without "
        "`q`. `sort` (`ref`, `state`, `attempts`) with `dir` orders them (as queued by default; another key 400 "
        "`bad_sort`).",
        READERS,
        errors={400: "bad_q bad_sort", 404: "not_found"},
    ),
    "POST /admin/data-load/requests/{request_id}/stop": Op(
        "Stop a Data Collection Request",
        "Stops a request using the whole allowance: the rest goes to the normal turn within the usual limits, "
        "running items finish, nothing is thrown away. A request not running answers 409 `not_running`. "
        "Audited.",
        MANAGER,
        errors={404: "not_found", 409: "not_running"},
    ),
}
