"""Head-Change Requests (`tickets`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn

PANEL = fn("admin.tickets", "users.propose_head")
SEE = (
    "The Super Administrator sees every request; a department administrator sees the requests of their own "
    "department. A request the caller may not see answers 404 `not_found`."
)
REF = " `{ref}` is the request's id or reference number."

OPS: dict[str, Op] = {
    "POST /admin/tickets/head-change": Op(
        "Request a Change of Department Head",
        "Asks for a department's head to be named, replaced or (Super Administrator only) ended, with the "
        "government orders behind it. Sent as `multipart/form-data`: the `request` field holds the request as "
        "JSON (`department`, `operation`, `incoming`, `outgoing`, `request_remark` and `files`, describing each "
        "uploaded part in order) and `files` the uploaded orders (at most 5, PDF, Word or images, scanned for "
        "viruses). A department administrator's request answers 202 with an open request and changes nothing "
        "until the Super Administrator approves; the Super Administrator's own request answers 201, already "
        "approved and applied. Audited.",
        fn("users.propose_head", "admin.tickets"),
        rule="Ending a head (`end`) is the Super Administrator's only (403 `super_admin_only`); a department "
        "administrator asks only for their own department.",
        errors={
            400: "bad_field duplicate",
            403: f"super_admin_only {PLAIN}",
            409: "ticket_open head_exists no_head login_inactive super_admin_single one_dept_head",
            413: "too_large",
            415: "type_not_allowed",
            422: "infected",
            503: "scanner_unavailable",
        },
    ),
    "GET /admin/tickets": Op(
        "List Head-Change Requests",
        "Head-change requests, oldest first; `status` is `open` (default), `approved`, `rejected`, `withdrawn` "
        "or `all`. `q` (2 to 100 characters) keeps the requests whose reference, operation, department code or "
        "name, target or requester holds every word, or opened on a date given as one; `total_all` is the count "
        "without `q` (null without it). `sort` (`opened`, `department`, `kind`) with `dir` (`asc` or `desc`) "
        "orders the list; a key outside these answers 400 `bad_sort`.",
        PANEL,
        rule=SEE,
        errors={400: "bad_field bad_q bad_sort"},
    ),
    "GET /admin/tickets/counts": Op(
        "Count Head-Change Requests",
        "The counts for the dashboard panel; `departments_without_head` only for the Super Administrator.",
        PANEL,
    ),
    "GET /admin/tickets/{ref}": Op(
        "Read a Head-Change Request",
        "One request with what it proposes, who asked and when, its documents, its state and the decision with "
        "its remark." + REF,
        PANEL,
        rule=SEE,
        errors={404: "not_found"},
    ),
    "POST /admin/tickets/{ref}/approve": Op(
        "Approve a Head-Change Request",
        "Applies exactly what was proposed, after checking it against the current state. A request no longer "
        "open answers 409 `ticket_closed`; one the world has moved past answers 409 `ticket_stale` with the "
        "reason (the refusal is audited and the request stays open). Audited." + REF,
        PANEL,
        rule="The Super Administrator only (403 `super_admin_only`). " + SEE,
        errors={
            403: "super_admin_only",
            404: "not_found",
            409: "ticket_closed ticket_stale requester_ended",
        },
    ),
    "POST /admin/tickets/{ref}/reject": Op(
        "Reject a Head-Change Request",
        "Refuses the request with a remark (required). Nothing changes. Audited." + REF,
        PANEL,
        rule="The Super Administrator only (403 `super_admin_only`). " + SEE,
        errors={400: "bad_field", 403: "super_admin_only", 404: "not_found", 409: "ticket_closed"},
    ),
    "POST /admin/tickets/{ref}/withdraw": Op(
        "Withdraw a Head-Change Request",
        "The person who asked withdraws their open request. Audited." + REF,
        PANEL,
        rule="Only the requester, while their membership is active. " + SEE,
        errors={403: PLAIN, 404: "not_found", 409: "ticket_closed requester_ended"},
    ),
    "POST /admin/tickets/{ref}/documents": Op(
        "Attach a Document to a Head-Change Request",
        "Adds a supporting order to an open request (409 `ticket_closed` after any decision), as "
        "`multipart/form-data`; only the request kind's document types, scanned before storage. Audited."
        + REF,
        PANEL,
        rule=SEE,
        errors={
            400: "bad_field uploads_not_allowed",
            404: "not_found",
            409: "ticket_closed duplicate",
            413: "too_large",
            415: "type_not_allowed",
            422: "infected",
            503: "scanner_unavailable",
        },
    ),
    "GET /admin/tickets/{ref}/documents/{doc}/file": Op(
        "Download a Head-Change Request's Document",
        "The file of one supporting document. Audited." + REF,
        PANEL,
        rule=SEE,
        errors={400: "inline_not_supported", 404: "not_found", 500: "file_missing"},
    ),
    "POST /admin/tickets/{ref}/documents/{doc}/archive": Op(
        "Archive a Head-Change Request's Document",
        "Archives a supporting document while the request is open; it stays, listed as archived. Audited."
        + REF,
        PANEL,
        rule="The uploader or the Super Administrator. " + SEE,
        errors={403: PLAIN, 404: "not_found", 409: "ticket_closed"},
    ),
}
