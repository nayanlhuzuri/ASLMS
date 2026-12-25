"""Alerts and Calendar (`alerts`)."""

from __future__ import annotations

from aslms.api.apidocs import SIGNED_IN, Op, fn

READ = fn("cases.view_scope", "cases.view_all")
ALR = " `{alr}` is an alert's id or its reference number in dash form."
VISIBLE = "An alert the caller may not see answers 404 `not_found`."

OPS: dict[str, Op] = {
    "GET /alerts": Op(
        "List My Alerts",
        "The caller's own in-app alerts (the latest notice of each alert), newest first: hearings due, new orders, "
        "next-date changes, status changes, recommendations, ownership events, new documents and notes, and "
        "dates from orders. `status` is open and acknowledged by default (`all` for every state); `kind` narrows "
        "by kind. The shared case filters narrow the list; with any of them set, alerts without a case drop "
        "out. `sort` (`raised`, `due`) with `dir` (`asc` or `desc`) orders the list; a key outside these answers "
        "400 `bad_sort`. Paging with `limit` and `offset`.",
        READ,
        rule=VISIBLE,
        errors={400: "bad_request bad_q bad_sort"},
    ),
    "GET /alerts/counts": Op(
        "Count My Alerts",
        "The caller's unread and open alert counts, for the bell and the dashboard.",
        READ,
    ),
    "POST /alerts/read": Op(
        "Mark My Alerts as Read",
        "Marks the caller's own in-app notices read: those named, or all of them. Only the caller's own notices "
        "change; nothing else is affected.",
        SIGNED_IN,
        errors={400: "bad_request"},
    ),
    "GET /alerts/{alr}": Op(
        "Read an Alert",
        "One alert with its case, kind, title, summary, due date, state, who acknowledged or closed it and "
        "when." + ALR,
        READ,
        rule=VISIBLE,
        errors={404: "not_found"},
    ),
    "POST /alerts/{alr}/acknowledge": Op(
        "Acknowledge an Alert",
        "Marks an open alert as seen and being handled. Only an open alert can be acknowledged (409 "
        "`not_open`). Audited." + ALR,
        fn("alerts.acknowledge"),
        rule=VISIBLE,
        errors={403: "forbidden", 404: "not_found", 409: "not_open"},
    ),
    "POST /alerts/{alr}/done": Op(
        "Close an Alert",
        "Marks an alert done, with an optional remark. An alert already closed answers 409 `closed`. Audited."
        + ALR,
        fn("alerts.acknowledge"),
        rule=VISIBLE,
        errors={403: "forbidden", 404: "not_found", 409: "closed"},
    ),
    "GET /cases/{ref}/alerts": Op(
        "List a Case's Alerts",
        "The alerts of one case, newest first, for callers who work on the case or read State-wide; other "
        "callers who may open the case get an empty list. `{ref}` is the case's ASLMS reference number, id or "
        "CNR.",
        READ,
        rule="The caller must be able to open the case (404 `not_found` otherwise).",
        errors={404: "not_found"},
    ),
    "GET /calendar": Op(
        "Read the Hearing Calendar",
        "The hearings of the caller's working cases from `from` to `to` (at most 62 days; by default today to "
        "seven days ahead), each flagged critical (within 48 hours) or this week. State-wide readers pass "
        "`office` to read a department.",
        READ,
        errors={400: "bad_request", 403: "forbidden", 422: "bad_range"},
    ),
    "GET /me/calendar": Op(
        "Read My Calendar",
        "The caller's calendar from `from` to `to` (IST dates, at most 62 days; by default the current month's "
        "grid, Monday to Sunday): hearings of my cases, due dates of the cases with me, and next dates waiting "
        "for my confirmation, ordered by date, kind and case. Writes nothing.",
        READ,
        errors={422: "bad_range"},
    ),
    "GET /me/notification-preferences": Op(
        "Read My Notification Preferences",
        "For each alert kind, which channels (in-app, e-mail, daily digest) the caller receives it on.",
        SIGNED_IN,
        before_gate=True,
    ),
    "PUT /me/notification-preferences": Op(
        "Save My Notification Preferences",
        "Sets the channels for each alert kind. In-app delivery cannot be turned off (422 `in_app_required`), "
        "and a channel not offered for a kind is refused (422 `channel_not_available`). Audited.",
        SIGNED_IN,
        before_gate=True,
        errors={422: "in_app_required channel_not_available invalid"},
    ),
}
