"""Administrator Tickets (`tickets`): head-change requests and authenticator app resets."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, SIGNED_IN, Op, fn

PANEL = fn("admin.tickets", "users.propose_head")
SEE = (
    "The Super Administrator sees every request; a department administrator sees the requests of their own "
    "department; anyone sees the requests they raised. A request the caller may not see answers 404 `not_found`."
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
    "POST /admin/tickets/authenticator-reset": Op(
        "Request an Authenticator App Reset",
        "For a login whose phone is lost: asks for its authenticator app to be reset. `user_id` names the login "
        "and `reason` (10 to 500 characters) says why. A request answers 202 with an open request for the Super "
        "Administrator's decision and e-mails the person a notice; the Super Administrator's own request answers "
        "201, already approved and applied. When applied, the app, its recovery code and every session of the "
        "login end, and the next sign-in uses the e-mailed code. One open request per login (409 `ticket_open`); "
        "the login must have the app switched on (409 `not_enrolled`). Audited.",
        fn("users.reset_password", "admin.tickets"),
        rule="A login outside the caller's offices answers 404, as `GET /admin/users/{user_id}`; a head or a "
        "department administrator answers 403 `not_delegable`, as a password reset. The Super Administrator's own "
        "app is reset only from the server's command line (403 `super_admin_cli_only`).",
        errors={
            400: "bad_field",
            403: f"super_admin_cli_only not_delegable no_office {PLAIN}",
            404: PLAIN,
            409: "ticket_open not_enrolled",
        },
    ),
    "GET /admin/tickets": Op(
        "List Administrator Tickets",
        "Head-change requests and authenticator app resets, oldest first; `status` is `open` (default), `approved`, `rejected`, `withdrawn` "
        "or `all`. `q` (2 to 100 characters) keeps the requests whose reference, operation, department code or "
        "name, target or requester holds every word, or opened on a date given as one; `total_all` is the count "
        "without `q` (null without it). `sort` (`opened`, `department`, `kind`) with `dir` (`asc` or `desc`) "
        "orders the list; a key outside these answers 400 `bad_sort`.",
        SIGNED_IN,
        rule=SEE,
        errors={400: "bad_field bad_q bad_sort"},
    ),
    "GET /admin/tickets/counts": Op(
        "Count Head-Change Requests",
        "The counts for the dashboard panel; `departments_without_head` only for the Super Administrator.",
        PANEL,
    ),
    "GET /admin/tickets/{ref}": Op(
        "Read an Administrator Ticket",
        "One request with what it proposes, who asked and when, its documents, its state and the decision with "
        "its remark." + REF,
        SIGNED_IN,
        rule=SEE,
        errors={404: "not_found"},
    ),
    "POST /admin/tickets/{ref}/approve": Op(
        "Approve an Administrator Ticket",
        "Applies exactly what was proposed, after checking it against the current state. A request no longer "
        "open answers 409 `ticket_closed`; one the world has moved past answers 409 `ticket_stale` with the "
        "reason (the refusal is audited and the request stays open), such as an authenticator app the person has "
        "already switched off. An authenticator app reset needs a `remark` (422 `bad_field`). Audited." + REF,
        PANEL,
        rule="The Super Administrator only (403 `super_admin_only`). " + SEE,
        errors={
            403: "super_admin_only",
            404: "not_found",
            409: "ticket_closed ticket_stale requester_ended",
            422: "bad_field",
        },
    ),
    "POST /admin/tickets/{ref}/reject": Op(
        "Reject an Administrator Ticket",
        "Refuses the request with a remark (required). Nothing changes. Audited." + REF,
        PANEL,
        rule="The Super Administrator only (403 `super_admin_only`). " + SEE,
        errors={400: "bad_field", 403: "super_admin_only", 404: "not_found", 409: "ticket_closed"},
    ),
    "POST /admin/tickets/{ref}/withdraw": Op(
        "Withdraw an Administrator Ticket",
        "The person who asked withdraws their open request. Audited." + REF,
        SIGNED_IN,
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
