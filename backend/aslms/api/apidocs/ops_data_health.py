"""Data Health and Court Queue (`data-health`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

READERS = fn("reports.state", "admin.napix_refetch", "admin.masters_sync")
OPERATORS = fn("admin.napix_refetch", "admin.masters_sync")
QUEUED = (
    " Nothing calls the court here: a queue entry is added for the background worker, and the answer (202) is the "
    "entry's state. Audited."
)

OPS: dict[str, Op] = {
    "GET /admin/data-health": Op(
        "Read the Data Health Snapshot",
        "The data health screen in one snapshot: the court connection (the High Court and District Court allowance "
        "windows apart), queue depths, the daily court-data cycle, "
        "status batches (the High Court's in `status_batches`, the District Court's in `status_batches_dc`), court reference lists, scheduled jobs, the mail outbox, SourceTrace sending, order "
        "readings, document text, the research index and open failures. Counts only.",
        READERS,
    ),
    "GET /admin/data-health/ai/summaries": Op(
        "List the Latest AI Summaries",
        "The latest AI summaries, newest first, of the cases the caller may open: the case, case or order summary, "
        "written or withheld with the checks' reason code, earlier orders left out, and the seconds taken. Paging "
        "with `limit` (1 to 50) and `offset` (0 to 1000). Read-only and not audited.",
        READERS,
        rule="Rows of cases the caller may not open are left out.",
        errors={503: "search_timeout"},
    ),
    "GET /admin/data-health/ai/summary-failures": Op(
        "List the Summaries Not Written",
        "The open failures of the summary writer, newest first, of the cases the caller may open: the case, what "
        "was being written, the failure family (never the error text), attempts and when last tried, with `total` "
        "over those rows. Paging with `limit` and `offset`. Read-only and not audited.",
        READERS,
        rule="Rows of cases the caller may not open are left out of the list and of `total`.",
        errors={503: "search_timeout"},
    ),
    "GET /admin/data-health/ai/precedent-versions": Op(
        "List the Latest Precedent Note Versions",
        "The latest precedent-note writings, newest first: each version's own record only (times, state, orders "
        "read of planned, entries by state, cut short and why, failure family, time taken). Never the issue, the "
        "filters, the cases, the orders or the officer: a precedent note has one reader, its officer. Paging with "
        "`limit` and `offset`. Read-only and not audited.",
        READERS,
        errors={503: "search_timeout"},
    ),
    "GET /admin/data-health/ai/research-unindexed": Op(
        "List the Research Chunks Not Yet Indexed",
        "The research chunks with no vector of the live model yet, newest first, by the embedding job's own "
        "condition: `state=waiting` (to be indexed), `refused` (the model refused it, with the reason) or `all` "
        "(default; another value answers 422). An order chunk names the case of the reading it was cut from, a "
        "case sheet its case. Paging with `limit` and `offset`. Read-only and not audited.",
        READERS,
        rule="Rows of cases the caller may not open are left out.",
        errors={503: "search_timeout"},
    ),
    "GET /admin/napix/health": Op(
        "Read the Court Connection State",
        "The court connection as this API sees it: whether court collection is switched on, the detected "
        "High Court hourly allowance window (`window`: state, start, expected next reset, recent resets), the "
        "District Court window beside it (`dc_window`, a separate allowance; `unknown` until a reset is seen), "
        "today's calls (IST; `today.by_court` splits them into High Court, District Court (Overview included, "
        "since Overview counts against the District Court allowance) and neither), the last call, success, failure and connection check. `by_user` (calls "
        "by the person who caused them: the High Court window and today, and the District Court window) only for holders of Fetch Court Data Again (`admin.napix_refetch`) or Refresh Court Masters (`admin.masters_sync`), otherwise null. Never calls "
        "the court.",
        READERS,
    ),
    "GET /admin/napix/queue": Op(
        "List the Court Queue",
        "Court-data queue entries filtered by `kind`, `status`, `lane` and reference prefix, in the order they "
        "will run, with `total`. `sort` (`priority`, `created`, `attempts`, `not_before`) with `dir` orders "
        "them; a key outside these answers 400 `bad_sort`. Paging with `limit` and `offset`.",
        READERS,
        errors={400: "bad_sort"},
    ),
    "GET /admin/napix/calls": Op(
        "List Court Calls",
        "The court call log of an IST period (`from` and `to`, default today), newest first, with each call's "
        "API, outcome, timing and queue lane; never its parameters. The person who caused each call (`user_id`, "
        "`user_name`) and the `user_id` filter only for holders of Fetch Court Data Again (`admin.napix_refetch`) or Refresh Court Masters (`admin.masters_sync`): for other "
        "readers the person fields are null and the filter answers 403 `forbidden`. `dir=asc` reads oldest "
        "first (`desc` is the default); pass `next_cursor` back as `cursor` with the same `dir` (a cursor of the "
        "other direction answers 400 `bad_cursor`, another `dir` 400 `bad_sort`).",
        READERS,
        errors={400: "bad_cursor bad_period bad_sort", 403: "forbidden"},
    ),
    "GET /admin/failures": Op(
        "List Source Failures",
        "Recorded failures to collect or store court data (open by default; `status` for others), newest first. "
        "A row naming a document appears only when the caller may see that document. Paging with `limit` and "
        "`offset`.",
        READERS,
    ),
    "POST /admin/napix/health/check": Op(
        "Check the Court Connection",
        "Makes one Overview call to the court through the integration layer, logged and audited, and reports "
        "whether it answered and how fast; the court's answer itself is not returned. Refused without a call "
        "when court collection is switched off (409 `napix_off`), a connection check or test is running (409 "
        "`check_running`), a check ran in the last minute (429 `check_too_soon`) or the District Court window's "
        "remaining allowance, which Overview spends, is below its floor (429 `napix_budget`, with `retry_after` to "
        "the expected reset).",
        OPERATORS,
        court="",
        errors={409: "napix_off check_running", 429: "check_too_soon napix_budget", 503: "napix_busy"},
    ),
    "POST /admin/napix/sync-masters": Op(
        "Queue a Court Reference Lists Refresh",
        "Queues the refresh of the court's reference lists (case types, benches and others) at high priority."
        + QUEUED,
        fn("admin.masters_sync"),
    ),
    "POST /admin/napix/refetch/day": Op(
        "Queue a Cause-List Day Refetch",
        "Queues the cause lists of one date (up to tomorrow, IST) in the request lane. A day already held (done "
        "with lists, or skipped) answers 409 `already_held` unless `force` is set." + QUEUED,
        fn("admin.napix_refetch"),
        errors={400: "date_in_future date_out_of_range", 409: "already_held"},
    ),
    "POST /admin/napix/refetch/case": Op(
        "Queue a Case Record Refetch",
        "Queues the court record of a case the caller may open, by CNR, or by its printed number for a "
        "provisional case. A merged case answers 409 `merged` with the surviving case's reference number; a case "
        "with neither CNR nor number 409 `no_reference`; a case whose details are held 409 `already_held` unless "
        "`force`." + QUEUED,
        fn("admin.napix_refetch"),
        rule="Only a case the caller may open (404 `not_found`).",
        errors={404: "not_found", 409: "merged no_reference already_held"},
    ),
    "POST /admin/napix/refetch/order": Op(
        "Queue an Order PDF Refetch",
        "Queues the PDF of one order of a case the caller may open. An order whose PDF is stored answers 409 "
        "`already_stored`." + QUEUED,
        fn("admin.napix_refetch"),
        rule="Only a case the caller may open (404 `not_found`).",
        errors={404: "not_found", 409: "already_stored no_reference"},
    ),
    "POST /admin/napix/queue/retry-failed": Op(
        "Retry Every Failed Queue Entry of a Kind",
        "Puts every failed queue entry of one `kind` (of one `lane` when given) back to waiting with its attempts "
        "reset, and answers how many. Audited.",
        OPERATORS,
        rule="The court reference lists kind (`masters`) needs Refresh Court Masters (`admin.masters_sync`).",
        errors={403: "forbidden"},
    ),
    "POST /admin/napix/queue/{item_id}/retry": Op(
        "Retry a Queue Entry",
        "Puts one failed or skipped queue entry back to waiting with its attempts reset; any other entry answers "
        "409 `not_retryable`. Audited.",
        OPERATORS,
        errors={403: "forbidden", 404: "not_found", 409: "not_retryable"},
    ),
}
