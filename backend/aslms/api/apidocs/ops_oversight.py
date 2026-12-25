"""Dashboard (`dashboard`), Reports (`reports`), Audit Log (`audit`) and SourceTrace (`sourcetrace`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

READER = fn("cases.view_scope", "cases.view_all")
REPORTER = fn("reports.department", "reports.state")
REPORT_RULE = (
    "Department scope needs Department Reports (`reports.department`) in that department, or State Reports "
    "(`reports.state`); State scope needs State Reports."
)
FORMATS = (
    " `format` is `json` (default), `xlsx` or `pdf`, each with the same content; a file is downloaded with "
    "`Content-Disposition: attachment` and is audited, a JSON report writes nothing. `department` names the "
    "department (400 `department_required`, with the candidates, when the caller may read several and names "
    "none). A report that runs too long answers 503 `report_timeout`."
)
REPORT_ERRORS = {
    400: "department_required bad_department department_not_allowed",
    403: "forbidden",
    422: "bad_period",
    503: "report_timeout",
}
AUDIT_RULE = (
    "Read the Audit Log (`audit.view`) must be held in a State-wide membership (the Super Administrator, or a membership "
    "with See All Cases (`cases.view_all`)): otherwise 403 `audit_scope`."
)

DASHBOARD: dict[str, Op] = {
    "GET /dashboard": Op(
        "List My Dashboard Blocks",
        "Which dashboard blocks the caller has: always `me`, one department block for each department the caller "
        "may read, and `state` with State Dashboard (`dashboard.state`).",
        READER,
    ),
    "GET /dashboard/me": Op(
        "Read My Dashboard",
        "The caller's own work: cases per department membership, cases with me and their due dates, own alerts, "
        "own hearings in the next seven days and drafts, the headline and the items that need the caller "
        "(`attention`): overdue actions, next dates to enter, cases entered by hand whose hearing passed with "
        "nothing recorded (`hearing_update_due`) or that have no next hearing date (`manual_no_next_date`), both "
        "on cases where the caller enters next dates, actions due soon, cases ready to close and cases received. "
        "Lists contain only cases the caller may open.",
        READER,
        errors={403: "forbidden"},
    ),
    "GET /dashboard/department": Op(
        "Read a Department's Dashboard",
        "One department's block: claimed, recommended and unclaimed counts, hearings, cases with a pending "
        "action and overdue, compliance. Each section is null when the caller lacks its function there. "
        "Without `department` and with several departments to choose from: 400 `department_required` with the "
        "candidates.",
        READER,
        rule="A membership in the department that may read it, or State Dashboard (`dashboard.state`).",
        errors={400: "department_required bad_department", 403: "forbidden"},
    ),
    "GET /dashboard/state": Op(
        "Read the State Dashboard",
        "For each department: claimed, recommended, hearings in the next seven days, cases with a pending action "
        "and overdue, and compliance; the not-claimed row; hearings across the State; overdue cases; compliance "
        "totals. Counts only.",
        fn("dashboard.state"),
        errors={403: "forbidden"},
    ),
}

REPORTS: dict[str, Op] = {
    "GET /reports": Op(
        "List the Reports I May Run",
        "The reports the caller may run, with their parameters, scopes and the departments the caller may name; "
        "`departments` names every department code the list uses, with whether it is active.",
        REPORTER,
        errors={403: "forbidden"},
    ),
    "GET /reports/pending-cases": Op(
        "Report: Pending Cases",
        "Active cases (pending or unknown) by department or unit, court and age band, as of now." + FORMATS,
        REPORTER,
        rule=REPORT_RULE,
        errors=REPORT_ERRORS,
    ),
    "GET /reports/hearings-disposals": Op(
        "Report: Hearings and Disposals",
        "Listings, proceedings, cases listed and disposals between `from` and `to`, by group and by month (422 "
        "`bad_period` for a missing, reversed, too long or future period)." + FORMATS,
        REPORTER,
        rule=REPORT_RULE,
        errors=REPORT_ERRORS,
    ),
    "GET /reports/pending-actions": Op(
        "Report: Pending Actions",
        "Cases with a pending action by the office and officer who have them, overdue compliance by office, and with "
        "`include_cases=true` one row per case the caller may open (never the remark)." + FORMATS,
        REPORTER,
        rule=REPORT_RULE,
        errors=REPORT_ERRORS,
    ),
    "GET /reports/data-health": Op(
        "Report: Data Health",
        "The daily court-data cycle per date (High Court and District Court status batches apart), court calls by API, open source failures and the SourceTrace "
        "state, by default for the last seven days. State scope only: a `department` is refused (400 "
        "`department_not_allowed`)." + FORMATS,
        REPORTER,
        rule="State Reports (`reports.state`).",
        errors=REPORT_ERRORS,
    ),
}

AUDIT: dict[str, Op] = {
    "GET /audit": Op(
        "Search the Audit Log",
        "Audit entries newest first. Filters, all applied together: `user` (the acting login, by id or e-mail), "
        "`actor` (words of the actor's name), `about_user`, `case` (with the cases merged into it), `office` "
        "(the actor's office and, unless `office_subtree=false`, the offices under it), `action` (an exact code "
        "or a prefix ending in `.`), `entity_type`, `entity_id`, `from` and `to` (IST dates). Pages of up to "
        "`limit` entries; pass `next_cursor` back as `cursor` for the next page (there is no total). `dir=asc` "
        "reads oldest first (`desc`, newest first, is the default); the cursor carries its direction, so a cursor "
        "sent with the other one answers 400 `bad_cursor`, and another `dir` 400 `bad_sort`. Reading the "
        "log is not itself audited. A search that runs too long answers 503 `search_timeout`.",
        fn("audit.view"),
        rule=AUDIT_RULE,
        errors={
            400: "bad_actor bad_cursor bad_office bad_period bad_sort unknown_user",
            403: "audit_scope",
            404: "not_found",
            503: "search_timeout",
        },
    ),
    "GET /audit/actions": Op(
        "List the Audit Action Codes",
        "The distinct action codes in the log, for the filter list.",
        fn("audit.view"),
        rule=AUDIT_RULE,
        errors={403: "audit_scope", 503: "search_timeout"},
    ),
    "GET /audit/{row_id}": Op(
        "Read an Audit Entry",
        "One audit entry with its actor, office, action, the record it is about, and the values before and "
        "after.",
        fn("audit.view"),
        rule=AUDIT_RULE,
        errors={403: "audit_scope", 404: "not_found"},
    ),
}

SOURCETRACE: dict[str, Op] = {
    "GET /admin/sourcetrace/status": Op(
        "Read the SourceTrace Sending State",
        "The connector's state, the counts by sending state (orders and uploaded court filings), the filings "
        "waiting for a CNR, the documents due now, the oldest waiting document and the last run. Totals only. "
        "Only court orders and uploaded court filings are ever sent; case notes and internal documents never "
        "are.",
        fn("admin.sourcetrace"),
    ),
    "GET /admin/sourcetrace/failed": Op(
        "List Documents SourceTrace Refused",
        "Failed documents of the cases the caller may open, with the latest attempt's error, kind and time.",
        fn("admin.sourcetrace"),
        rule="Only documents of cases the caller may open.",
    ),
    "POST /admin/sourcetrace/documents/{doc}/retry": Op(
        "Retry Sending a Document to SourceTrace",
        "Puts a failed document (or one waiting to try again) back in the queue with its attempts reset. Any "
        "other document answers 409 `not_retryable`. Audited.",
        fn("admin.sourcetrace"),
        rule="An unknown document and one the caller may not see both answer 404 `not_found`.",
        errors={404: "not_found", 409: "not_retryable"},
    ),
}

OPS: dict[str, Op] = {**DASHBOARD, **REPORTS, **AUDIT, **SOURCETRACE}
