"""Case Inbox (`inbox`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn

FILTERS = (
    " The shared case filters narrow the list (see Conventions). Paging with `limit` and `offset`; `total` counts "
    "the filtered list."
)
DEPARTMENT = (
    " `office` names the department to read; without it the caller's own department is used. A caller working in "
    "more than one qualifying department must name one (400 `office_required`, with the `candidates`). Reading "
    "another department needs See All Cases (`cases.view_all`)."
)
ERRORS = {400: f"office_required bad_sort {PLAIN}", 403: PLAIN}


def sorts(keys: str, default: str) -> str:
    """The list's `sort` keys and its default order (design list-search, round 2)."""
    return (
        f" `sort` ({keys}) with `dir` (`asc` or `desc`) orders the list; without `sort`, {default}. A key outside "
        "these answers 400 `bad_sort` with the `allowed` keys."
    )


OPS: dict[str, Op] = {
    "GET /inbox/recommended": Op(
        "List the Department's Recommended Cases",
        "The department's open recommendations, strongest first, each with its score, band (strong or possible) "
        "and the signals behind the score. A recommendation never assigns a case: the department claims it or "
        "dismisses it."
        + sorts("`score`, `next_hearing`, `case_no`", "the best match first")
        + DEPARTMENT
        + FILTERS,
        fn("cases.claim", "cases.view_all"),
        rule="Claim Cases (`cases.claim`) in the department, or See All Cases (`cases.view_all`).",
        errors=ERRORS,
    ),
    "GET /inbox/claimed": Op(
        "List the Department's Cases",
        "The cases the department has claimed. Holders of Claim Cases (`cases.claim`) or Assign Cases (`cases.allot`) "
        "(`cases.allot`) see the whole department; other members see the cases assigned to them or to a unit "
        "under them. `case_state` is `active` (default), `disposed` or `all`; further filters: `role` (primary "
        "or supporting), `unit`, `officer_user_id`, `unallotted`, `stage`, `holder`, `action` (overdue or due "
        "this week on the case) and `closure` (open, closed or all). Each item carries the case's stage and who "
        "has it."
        + sorts(
            "`next_hearing`, `case_no`, `claimed`",
            "active first with `case_state=all`, then the next hearing",
        )
        + DEPARTMENT
        + FILTERS,
        fn("cases.view_scope"),
        errors=ERRORS,
    ),
    "GET /inbox/mine": Op(
        "List My Cases",
        "The caller's own cases, by `view`: `working` (open cases assigned to me and every case with me, "
        "my own due date first), `files` (every case with me), `claimed` (cases I claimed or whose transfer I "
        "accepted), `disposed`, or `all` (the three sets whatever the court status, active first). Further "
        "filters: `stage`, `action` (overdue or due this week) and `closure`. Visibility applies; nothing is "
        "written."
        + sorts(
            "`due` (the caller's own due date), `next_hearing`, `case_no`, `claimed`, and `disposed` on the Disposed view",
            "the view's own order",
        )
        + FILTERS,
        fn("cases.view_scope"),
        errors={400: f"bad_sort {PLAIN}", 403: PLAIN},
    ),
    "GET /inbox/mine/counts": Op(
        "Count My Cases",
        "The unfiltered totals of each view of `GET /inbox/mine`: `files` is the count of cases with me, `all` "
        "the total of my cases, split into `all_open` and `all_closed`.",
        fn("cases.view_scope"),
        errors={403: PLAIN},
    ),
    "GET /inbox/pool": Op(
        "List the Unclaimed Cases",
        "Cases no department has ever claimed (a claimed case never returns here), next hearing first. Further "
        "filters: `min_score`, `scored_for` (a department with a score), `state_party` (the State is a party) "
        "and `found_for` (cases found by a department's court searches)."
        + sorts("`next_hearing`, `best_score`, `case_no`", "the next hearing first")
        + FILTERS,
        fn("cases.claim", "cases.view_all"),
        rule="`found_for` another department needs See All Cases (`cases.view_all`).",
        errors={400: f"bad_sort {PLAIN}", 403: PLAIN},
    ),
    "GET /inbox/transfers": Op(
        "List the Department's Transfers",
        "Transfer requests into the department (`direction=to`) or out of it (`from`), newest first; `status` "
        "and `other_office` narrow them."
        + sorts("`requested`, `case_no`", "newest first")
        + DEPARTMENT
        + FILTERS,
        fn("cases.transfer_request", "cases.transfer_decide", "cases.view_all"),
        rule="Ask for a Transfer (`cases.transfer_request`) or Decide Transfers (`cases.transfer_decide`) in the department, or See All Cases (`cases.view_all`).",
        errors=ERRORS,
    ),
    "GET /inbox/counts": Op(
        "Count the Inbox Tabs",
        "The inbox counters, one block per department the caller works in (or the department named by `office`): "
        "recommended, claimed, unclaimed, transfers and cases with the caller. A count is null when the caller lacks that tab's "
        "function in that department.",
        fn("cases.view_scope"),
        rule="Another department needs See All Cases (`cases.view_all`).",
        errors=ERRORS,
    ),
}
