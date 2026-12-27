"""Next Dates (`next-dates`), State Insights (`insights`) and Department Discovery (`discovery`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

ND = " `{id}` is a next date's id or its reference number (dash form)."
REF = " `{ref}` is the case's ASLMS reference number (dash form), id or CNR."
WORKS_ON = (
    "The caller must work on the claimed case through a membership holding the function; a case the caller may not "
    "open answers 404 `not_found`."
)

NEXT_DATES: dict[str, Op] = {
    "GET /next-dates/review": Op(
        "List Next Dates to Enter",
        "Orders whose next date a person must enter (the order gives no clear date, no date at all, is a scanned "
        "copy, or its date was marked wrong), on claimed cases with no next hearing from the court that the "
        "caller works on, sorted by the date to act by, then the case. `kind=confirm` is accepted and always "
        "empty. `sort` (`act_by`, `order_date`, `case_no`) with `dir` (`asc` or `desc`) orders the list; a key "
        "outside these answers 400 `bad_sort`. Paging with `limit` and `offset`.",
        fn("next_dates.review"),
        rule=WORKS_ON,
        errors={400: "bad_field bad_sort", 403: "forbidden"},
    ),
    "POST /next-dates/{id}/confirm": Op(
        "Confirm a Next Date From an Order",
        "Confirms a next date read from an order; it then feeds the calendar and the hearing alerts. Only a date "
        "waiting for review (409 `not_pending`) and not yet passed (409 `date_passed`); not while the court has "
        "given the next date (409 `court_date_fixed`) or a correction of the latest order's reading stands (409 "
        "`correction_stands`). Audited." + ND,
        fn("next_dates.review"),
        rule=WORKS_ON,
        errors={
            403: "forbidden not_working_on_case",
            404: "not_found",
            409: "not_pending date_passed court_date_fixed correction_stands",
        },
    ),
    "POST /next-dates/{id}/reject": Op(
        "Reject a Next Date From an Order",
        "Rejects a next date read from an order, optionally giving the correct date, which is entered as a "
        "manual next date; not while the court has given the next date (409 `court_date_fixed`) or a correction "
        "of the latest order's reading stands (409 `correction_stands`). Audited." + ND,
        fn("next_dates.review"),
        rule=WORKS_ON,
        errors={
            400: "bad_field",
            403: "forbidden not_working_on_case",
            404: "not_found",
            409: "not_pending already_entered court_date_fixed correction_stands",
        },
    ),
    "POST /cases/{ref}/next-dates": Op(
        "Enter a Case's Next Date",
        "Enters the next date of a claimed case the caller works on, from today up to about 18 months ahead, "
        "with an optional order it comes from and a note shown to everyone who can open the case. A date the "
        "court itself gave cannot be overridden (409 `court_date_fixed`); while a correction of the latest order's "
        "reading is the case's next hearing a date entered here would not be used, so it is refused (409 "
        "`correction_stands`, the message says to correct the reading again). Audited." + REF,
        fn("next_dates.review"),
        rule=WORKS_ON,
        errors={
            400: "bad_field",
            403: "forbidden not_working_on_case",
            404: "not_found",
            409: "already_entered court_date_fixed correction_stands not_owned",
        },
    ),
    "GET /cases/{ref}/next-dates": Op(
        "List a Case's Next Dates",
        "Every next date of the case (from the court's record, from orders, entered by hand), newest first; "
        "`effective` marks the one that drives the calendar." + REF,
        fn("cases.view_scope", "cases.view_all"),
        rule="The caller must be able to open the case (404 `not_found`).",
        errors={404: "not_found"},
    ),
    "POST /next-dates/{id}/report": Op(
        "Report a Wrong Next Date",
        "Reports that the next date read from the latest order, or the correction of it in use, looks wrong, with "
        "a reason (10 to 300 characters). Nothing changes: the people who correct dates are alerted. Audited."
        + ND,
        fn("next_dates.report_wrong"),
        rule="The caller must be able to open the case (404 `not_found`).",
        errors={400: "bad_field", 403: "forbidden", 404: "not_found", 409: "not_reportable"},
    ),
    "POST /next-dates/{id}/correct": Op(
        "Correct a Misread Next Date",
        "Marks the next date read from the latest order, or the correction of it in use, as wrong, with a reason, "
        "and enters the right date when the order shows it (a date that order already had a closed correction "
        "for is opened again). Correcting a correction to the date already in use answers 409 `already_entered`. "
        "The court's own record cannot be changed (409 `not_order_reading`). Audited." + ND,
        fn("next_dates.correct"),
        rule=WORKS_ON,
        errors={
            400: "bad_field",
            403: "forbidden",
            404: "not_found",
            409: "not_order_reading already_entered court_date_fixed",
        },
    ),
    "POST /next-dates/{id}/keep": Op(
        "Keep a Reported Next Date",
        "The reading is right: closes the open reports on this date, and the date read from the order stays. "
        "Audited." + ND,
        fn("next_dates.correct"),
        rule=WORKS_ON,
        errors={403: "forbidden", 404: "not_found", 409: "not_reported"},
    ),
}

INSIGHTS_READ = fn("insights.state", "insights.department")
SCOPE_RULE = (
    "The State view needs View State Insights in a State-wide membership (403 `state_scope_not_state_wide`); a "
    "department view needs the department function in that department (403 `department_not_yours`). Only cases "
    "the caller may open are counted and listed."
)
FILTERS = (
    " The filters are query parameters (scope, department, period, case groups, status, court and others, see the "
    "parameters below); a bad filter answers 400 `bad_filter` or `bad_dates` naming the parameter. A query that "
    "runs too long answers 503 `insights_timeout`."
)
INSIGHTS_ERRORS = {
    400: "bad_filter bad_dates bad_sort",
    403: "state_scope_not_state_wide department_not_yours no_insights_function",
    503: "insights_timeout",
}
GROUPS = fn("admin.insights_groups")

INSIGHTS: dict[str, Op] = {
    "GET /insights/scopes": Op(
        "List My Insights Views",
        "Whether the State view is open to the caller, the departments the caller may switch to, and the default "
        "view.",
        INSIGHTS_READ,
        errors={403: "no_insights_function"},
    ),
    "GET /insights": Op(
        "Read State Insights",
        "The headline figures, every chart and the accountability section for the chosen view. Each chart counts "
        "with every filter except its own dimension, so a chart can be used to filter the others. Read by rules "
        "from held data; no AI. Writes nothing." + FILTERS,
        INSIGHTS_READ,
        rule=SCOPE_RULE,
        errors=INSIGHTS_ERRORS,
    ),
    "GET /insights/cases": Op(
        "List the Cases Behind State Insights",
        "The filtered cases, 20 a page (`page`), with who has each case; `sort` orders them. Writes nothing."
        + FILTERS,
        INSIGHTS_READ,
        rule=SCOPE_RULE,
        errors=INSIGHTS_ERRORS,
    ),
    "GET /insights/fields": Op(
        "List the Insights Export Fields",
        "The fields an export may include, in four groups with the defaults marked, then Applications Pending.",
        INSIGHTS_READ,
        errors={403: "no_insights_function"},
    ),
    "GET /insights/export": Op(
        "Export the Insights Case List",
        "The filtered case list as Excel (`format=xlsx`) or PDF (`pdf`), with the chosen `fields`, up to a set "
        "number of rows, only cases of the view the caller may open. Audited once the file is built; unknown "
        "fields answer 400 `bad_field`." + FILTERS,
        INSIGHTS_READ,
        rule=SCOPE_RULE,
        errors={**INSIGHTS_ERRORS, 400: "bad_filter bad_dates bad_sort bad_field"},
    ),
    "GET /admin/insights/groups": Op(
        "List Insights Groups",
        "The groups of one `kind` (categories or case types) in their order, with what is in each and the case "
        "counts.",
        GROUPS,
        errors={400: "bad_kind"},
    ),
    "POST /admin/insights/groups": Op(
        "Add an Insights Group",
        "Adds a group with a code, a label and a place in the order (0 to 10,000). A code or label already used "
        "answers 409. Audited. Answers the group with its counts.",
        GROUPS,
        errors={400: "bad_kind bad_label bad_sort_order", 409: "code_taken label_taken"},
    ),
    "PATCH /admin/insights/groups/{group_id}": Op(
        "Change an Insights Group",
        "Renames, reorders or turns a group off or on. A reserved group cannot be turned off (409 "
        "`reserved_group`). Audited. Answers the group with its counts.",
        GROUPS,
        errors={400: "bad_label bad_sort_order", 404: "not_found", 409: "label_taken reserved_group"},
    ),
    "GET /admin/insights/categories": Op(
        "List Case Categories and Their Groups",
        "Every case category the court uses, with its group (or Not Grouped), case count and pending count. "
        "`q` and `sort` search and order the list.",
        GROUPS,
        errors={400: "bad_q bad_sort"},
    ),
    "PUT /admin/insights/categories": Op(
        "Save the Groups of Case Categories",
        "Saves several categories' groups at once (`group` null is Not Grouped); takes effect at once. One audit "
        "entry per changed line. Answers each changed line with its counts.",
        GROUPS,
        errors={400: "bad_group", 404: "not_found"},
    ),
    "GET /admin/insights/case-types": Op(
        "List Case Types and Their Groups",
        "Every case type, with its group (or Other), full name, case count and pending count. `q` and `sort` "
        "search and order the list.",
        GROUPS,
        errors={400: "bad_q bad_sort"},
    ),
    "PUT /admin/insights/case-types": Op(
        "Save the Groups of Case Types",
        "Saves several case types' groups at once (`group` null is Other). One audit entry per changed line. "
        "Answers each changed line with its full name and counts.",
        GROUPS,
        errors={400: "bad_group", 404: "not_found"},
    ),
}

DATA_READERS = fn("admin.data_load", "reports.state", "admin.napix_refetch", "admin.masters_sync")
DISCOVERY: dict[str, Op] = {
    "GET /admin/discovery/terms": Op(
        "List Discovery Terms",
        "The department names ticked Search the Court in the caller's offices (every office for the Super "
        "Administrator): their rules and departments, the years searched, waiting and failed, the last search "
        "and the cases found. `status` is `active` (default), `inactive` or `all`; `q`, `sort` and `dir` search "
        "and order the list; `total_all` is the count without `q`.",
        fn("admin.keywords"),
        errors={400: "bad_input bad_q bad_sort"},
    ),
    "GET /admin/discovery/terms/{term_id}/cases": Op(
        "List the Cases a Term Found",
        "The cases a discovery term found (summaries only), latest first, with the owner, the caller's "
        "departments' recommendations (every department's with See All Cases (`cases.view_all`)) and `claimable`. `only` is "
        "`all`, `pool`, `recommended` or `owned`; `q` narrows; `sort` and `dir` order. Case details stay behind "
        "the case visibility rule.",
        fn("admin.keywords"),
        rule="404 when the term has no rule in the caller's offices.",
        errors={400: "bad_input bad_q bad_sort", 404: "not_found"},
    ),
    "POST /admin/discovery/search": Op(
        "Search the Court for a Department Name",
        "Queues court searches for one of the department's names in the chosen years (older years included). "
        "Nothing is called here: the searches run in the background and found cases appear on the term's list "
        "as they arrive. A year already searched runs again, with no warning. A name that is not an active rule "
        "ticked Search the Court in the caller's offices answers 400 `not_a_term`. Audited.",
        fn("admin.keywords"),
        errors={400: "not_a_term bad_years bad_input not_discoverable", 403: "forbidden"},
    ),
    "GET /admin/discovery": Op(
        "Read the Discovery Summary",
        "The discovery block of the data collection screens: its share of the hourly court allowance and its "
        "calls in the current window, the waiting discovery searches by kind, terms, cases found and created, and "
        "the latest failures. No case data.",
        DATA_READERS,
    ),
    "POST /admin/discovery/sweep": Op(
        "Queue a Discovery Sweep",
        "Queues a sweep (2025 to the current year) of one term or of every active term, run in the background. "
        "An unknown term answers 404; a turned-off term 409 `term_inactive`. Audited.",
        fn("admin.data_load"),
        errors={400: "bad_input", 404: "not_found", 409: "term_inactive"},
    ),
}

OPS: dict[str, Op] = {**NEXT_DATES, **INSIGHTS, **DISCOVERY}
