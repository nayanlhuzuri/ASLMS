"""General Requests (`requests`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, SIGNED_IN, Op, fn

HANDLERS = fn("requests.handle", "admin.requests")
SEE = (
    "The requester sees their own requests; a department's handlers (holders of Handle General Requests in that "
    "department) see its requests at both levels; the Super Administrator sees every request; a Head of Department "
    "reads, without acting, a request they were alerted about after 30 days open. Anyone else gets 404 `not_found`."
)
REF = (
    " `{ref}` is the request's id or reference number (`ASLMS-<DEPT>-GRQ-<yyyy>-<nnnnnn>` or the slash form)."
)
SEQ = (
    " `expected_seq` is the last step number the caller saw (the request page's `expected_seq`); a different number "
    "answers 409 `request_changed` with the current number, status and level."
)
UPLOAD_ERRORS = {413: "too_large", 415: "type_not_allowed", 422: "infected", 503: "scanner_unavailable"}
DOCS = (
    " Up to 5 supporting documents may come in the `files` parts (PDF, Word or images, checked by content and "
    "scanned for viruses before anything is written; at most 20 on one request; the same document twice answers 409 "
    "`duplicate`). One refused document refuses the whole step. The person who raised the request reads every remark."
)
STEP_DETAIL = {
    "expected_seq": 2,
    "status": "open",
    "level": "state",
    "status_label": "With Super Administrator",
    "actions": ["remark", "send_back", "resolve"],
}

OPS: dict[str, Op] = {
    "GET /requests/kinds": Op(
        "List the Kinds of General Request",
        "The kinds of request offered (New User, Change to My Access, Correct Case Data, Problem With the Portal, "
        "Other), in order, each with its label, description and the JSON schema of its extra fields (null when it "
        "has none). A kind only shapes the form; every kind goes to the same people.",
        SIGNED_IN,
    ),
    "GET /requests/routing": Op(
        "See Where a Request Would Go",
        "Where a request raised from the given office would go now: the level (`department` or `state`), the "
        "department and the reason it goes straight to the Super Administrator (`raised_by_admin`, "
        "`no_department`, `no_office` or `no_handler`), or null when it goes to the Department Administrator. "
        "`membership_id` is required when the caller works in several offices.",
        SIGNED_IN,
        rule="The Super Administrator has no higher level (409 `no_higher_level`).",
        errors={400: "membership_required bad_membership", 409: "no_higher_level"},
        response_example={
            "level": "department",
            "department": {"code": "HOME", "name": "Home"},
            "reason": None,
        },
    ),
    "POST /requests": Op(
        "Raise a General Request",
        "Raises a request from one of the caller's offices. Sent as `multipart/form-data`: the `request` field holds "
        "the request as JSON (`kind`, `subject` of 5 to 150 characters, `description` of 10 to 4,000 characters, "
        "`details` with the kind's extra fields, `case_ref` for a Correct Case Data request about a case the caller "
        "may open, and `membership_id`, required when the caller works in several offices). It goes to the "
        "department's administrator, or straight to the Super Administrator when the caller is the department's "
        "administrator, has no department or no office yet, or the department has no active administrator (a "
        "routed step then says so). Answers 201 with the request page. Audited." + DOCS,
        SIGNED_IN,
        rule="Any signed-in login except the Super Administrator (409 `no_higher_level`); at most 20 open requests "
        "per login (409 `too_many_open`).",
        errors={
            400: "bad_field membership_required bad_membership bad_case",
            409: "no_higher_level too_many_open too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
        response_example={
            "ref_no": "ASLMS/HOME/GRQ/2026/000012",
            "kind": "new_user",
            "kind_label": "New User",
            "status": "open",
            "level": "department",
            "status_label": "With Department Administrator",
            "expected_seq": 1,
            "actions": ["remark", "withdraw"],
        },
    ),
    "GET /requests/mine": Op(
        "List My General Requests",
        "The caller's own requests, newest first, whatever offices they hold now; `status` is `open`, `resolved`, "
        "`closed`, `withdrawn` or `all` (default), with `kind`, the shared search `q` and the allow-listed `sort` "
        "(`raised`, `waiting`, `subject`, `ref`, `kind`, `send_backs`) and `dir`.",
        SIGNED_IN,
        errors={400: "bad_field bad_q bad_sort"},
    ),
    "GET /requests/mine/counts": Op(
        "Count My General Requests",
        "The caller's open requests and the resolved ones waiting for them to close or reopen (the menu's count).",
        SIGNED_IN,
    ),
    "GET /requests/{ref}": Op(
        "Read a General Request",
        "One request with its description and extra fields, the linked case as the reader may see it, the whole "
        "track (each step with who took it, when, the remark and its documents), the documents, the reopen "
        "deadline, the number to send as `expected_seq` and the actions this caller may take now. A Head of "
        "Department alerted about the request reads it with no actions." + REF,
        SIGNED_IN,
        rule=SEE,
        errors={404: "not_found"},
    ),
    "POST /requests/{ref}/remarks": Op(
        "Add a Remark to a General Request",
        "Adds a remark (3 to 2,000 characters) to an open request. A handler's remark alerts the requester; the "
        "requester's alerts the handlers of the level it waits at. Multipart: `expected_seq`, `remark` and `files`. "
        "Audited." + SEQ + DOCS + REF,
        SIGNED_IN,
        rule="The requester, or a handler of the level the request is at (403 otherwise). " + SEE,
        errors={
            400: "bad_field",
            403: PLAIN,
            404: "not_found",
            409: "bad_transition request_changed too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
        response_example=STEP_DETAIL,
    ),
    "POST /requests/{ref}/forward": Op(
        "Forward a General Request to the Super Administrator",
        "A department's handler sends a request waiting with the department to the Super Administrator, with a "
        "remark saying why the department cannot resolve it. Multipart: `expected_seq`, `remark` and `files`. "
        "Audited." + SEQ + DOCS + REF,
        SIGNED_IN,
        rule="A holder of Handle General Requests in the request's department, while it waits with the department "
        "(409 `bad_transition` otherwise). " + SEE,
        errors={
            400: "bad_field",
            403: PLAIN,
            404: "not_found",
            409: "bad_transition request_changed too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
        response_example=STEP_DETAIL,
    ),
    "POST /requests/{ref}/send-back": Op(
        "Send a General Request Back to the Department",
        "The Super Administrator sends a request waiting at the State level back to its department's "
        "administrator, with a required remark. Multipart: `expected_seq`, `remark` and `files`. Audited."
        + SEQ
        + DOCS
        + REF,
        SIGNED_IN,
        rule="The Super Administrator (General Requests at the State Level), while the request waits at the State "
        "level; a request with no department answers 409 `no_department`, a department with no active "
        "administrator 409 `no_department_handler`. " + SEE,
        errors={
            400: "bad_field",
            403: PLAIN,
            404: "not_found",
            409: "bad_transition request_changed no_department no_department_handler too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
    ),
    "POST /requests/{ref}/take": Op(
        "Take a General Request to the State Level",
        "The Super Administrator takes a request waiting with a department that has no active administrator, with "
        "a required remark, so no request is left stranded. JSON: `expected_seq` and `remark`. Audited."
        + SEQ
        + REF,
        SIGNED_IN,
        rule="The Super Administrator, only while the department has no active administrator (409 `bad_transition` "
        "otherwise). " + SEE,
        errors={400: "bad_field", 403: PLAIN, 404: "not_found", 409: "bad_transition request_changed"},
    ),
    "POST /requests/{ref}/resolve": Op(
        "Resolve a General Request",
        "A handler of the level the request waits at marks it resolved, `outcome` `done` or `not_possible`, with a "
        "required remark saying what was done or why not. Nothing else changes: the work itself is done on the "
        "existing screens. Multipart: `expected_seq`, `outcome`, `remark` and `files`. Audited."
        + SEQ
        + DOCS
        + REF,
        SIGNED_IN,
        rule="A handler of the level the request is at (403 otherwise). " + SEE,
        errors={
            400: "bad_field",
            403: PLAIN,
            404: "not_found",
            409: "bad_transition request_changed too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
    ),
    "POST /requests/{ref}/reopen": Op(
        "Reopen a General Request",
        "The requester reopens a resolved request within 14 days of its resolution, with a required remark; it goes "
        "back to the level that resolved it (or to the Super Administrator when the department has no active "
        "administrator). Multipart: `expected_seq`, `remark` and `files`. Audited." + SEQ + DOCS + REF,
        SIGNED_IN,
        rule="The requester only (403 otherwise); after the window 409 `reopen_window_passed`. " + SEE,
        errors={
            400: "bad_field",
            403: PLAIN,
            404: "not_found",
            409: "bad_transition request_changed reopen_window_passed too_many_files duplicate",
            **UPLOAD_ERRORS,
        },
    ),
    "POST /requests/{ref}/close": Op(
        "Close a General Request",
        "The requester closes a resolved request, with an optional remark. Closed is final. JSON: `expected_seq` and "
        "`remark`. Audited." + SEQ + REF,
        SIGNED_IN,
        rule="The requester only (403 otherwise). " + SEE,
        errors={400: "bad_field", 403: PLAIN, 404: "not_found", 409: "bad_transition request_changed"},
    ),
    "POST /requests/{ref}/withdraw": Op(
        "Withdraw a General Request",
        "The requester withdraws an open request, with an optional remark. Withdrawn is final; nothing is deleted. "
        "JSON: `expected_seq` and `remark`. Audited." + SEQ + REF,
        SIGNED_IN,
        rule="The requester only (403 otherwise). " + SEE,
        errors={400: "bad_field", 403: PLAIN, 404: "not_found", 409: "bad_transition request_changed"},
    ),
    "GET /requests/{ref}/attachments/{doc}/file": Op(
        "Download a General Request's Document",
        "The stored copy of one supporting document of the request (`inline` for PDF and images when asked). "
        "Audited." + REF,
        SIGNED_IN,
        rule=SEE,
        errors={400: "bad_field inline_not_supported", 404: "not_found", 500: "file_missing"},
    ),
    "GET /admin/requests": Op(
        "List the General Requests Queue",
        "The handler's queue, oldest waiting first. `tab` for a department's handlers: `waiting` (with the "
        "department), `forwarded` (with the Super Administrator) or `done`; for the Super Administrator: `waiting` "
        "(at the State level), `departments` (with departments) or `done`. Filters `kind`, `department`, `status`, "
        "`waiting_over_days`, the shared search `q` and the allow-listed `sort` and `dir`.",
        HANDLERS,
        rule="A department's handler sees the requests of their own departments only.",
        errors={400: "bad_field bad_q bad_sort"},
    ),
    "GET /admin/requests/counts": Op(
        "Count the General Requests Queue",
        "The caller's waiting requests, those waiting more than 3 and 7 days, by kind, and for the Super "
        "Administrator by department and the departments with requests waiting but no active administrator.",
        HANDLERS,
    ),
}
