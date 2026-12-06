"""System Health (`system-health`) and the health check (`ops`)."""

from __future__ import annotations

from aslms.api.apidocs import PUBLIC, Op, fn

HOLDER = fn("admin.service_health")
API = " `{api}` is the key of one court API (an unknown key answers 404 `not_found`)."
NO_CALL = " Never calls the court."

SYSTEM: dict[str, Op] = {
    "GET /admin/system-health": Op(
        "Read System Health",
        "The court API cards in four groups, read from the call log of the last seven days, the detected High "
        "Court hourly allowance window (`window`), the District Court window beside it (`dc_window`) and the "
        "summary." + NO_CALL + " Does not probe the services either.",
        HOLDER,
    ),
    "GET /admin/system-health/napix/{api}": Op(
        "Read One Court API's Health",
        "One court API's card with its seven daily buckets, its last ten calls, the held sample a test would use "
        "(a case is named only when the caller may open it; a person's name never) and the technical details."
        + API
        + NO_CALL,
        HOLDER,
        errors={404: "not_found"},
    ),
    "POST /admin/system-health/napix/{api}/test": Op(
        "Send One Test Call to a Court API",
        "Sends one call to this court API, on a fresh client with no retry, logged and audited. With a body, the "
        "values of the console's form (checked first: 422 `invalid_input` with a message per parameter); "
        "without one, an input ASLMS holds, chosen by the server. The court's own failure is a 200 with `ok: "
        "false`. Nothing is applied to case data." + API,
        HOLDER,
        court="Refused with no call and nothing written: 409 `napix_off`, `no_sample` (no body and nothing "
        "held), `sample_hidden` (the held sample belongs to a case the caller cannot open), `test_running`, "
        "`user_test_running` (one test at a time per person); 429 `test_too_soon`, `test_limit`, `napix_budget`.",
        errors={
            404: "not_found",
            409: "napix_off no_sample sample_hidden test_running user_test_running",
            422: "invalid_input",
            429: "test_too_soon test_limit napix_budget",
            503: "napix_busy",
        },
    ),
    "GET /admin/system-health/napix/{api}/console": Op(
        "Read a Court API's Request Console",
        "The request console of one court API: the form filled with the held sample (a name, CNR, case or filing "
        "number only when the caller may open the case), the request as the sending code builds it (method, URL, "
        "plain string, the masked envelope, the cURL template), the Send state, the last send, the latest stored "
        "answer and the documentation link. Not audited." + API + NO_CALL,
        HOLDER,
        errors={404: "not_found"},
    ),
    "POST /admin/system-health/napix/{api}/preview": Op(
        "Preview a Court API Request",
        "The request the form's values would make (422 `invalid_input` with a message per parameter). No call; "
        "not audited." + API,
        HOLDER,
        errors={404: "not_found", 422: "invalid_input"},
    ),
    "POST /admin/system-health/napix/{api}/postman": Op(
        "Export a Court API Request for Postman",
        "A Postman v2.1 collection for this API and the form's values: the token request, this request and the "
        "collection's encryption scripts. Every secret variable is left empty. No call; not audited." + API,
        HOLDER,
        errors={404: "not_found", 422: "invalid_input"},
    ),
    "GET /admin/system-health/napix/{api}/response": Op(
        "Read a Stored Court Answer",
        "The full decrypted answer of a send (`source=send` with `response_id`) or the latest stored answer "
        "(`source=latest`), exactly as stored. Each opening is audited (never the content). 404 `no_response` "
        "when none is stored; 413 `too_large` for an answer too large to show." + API,
        HOLDER,
        rule="Also needs See All Cases (`cases.view_all`, 403 `forbidden`): a search answer names cases the "
        "caller might not otherwise see.",
        errors={403: "forbidden", 404: "not_found no_response", 413: "too_large"},
    ),
    "GET /admin/system-health/napix/{api}/reference": Op(
        "Read a Court API's Reference",
        "The in-app reference of one court API (inputs, outputs, statuses, how a request is built and an answer "
        "read, the document links), or of the token request with `api=token`." + API,
        HOLDER,
        errors={404: "not_found"},
    ),
    "GET /admin/system-health/docs": Op(
        "List the Court API Documents",
        "The court API specification documents and whether each is installed on this server, checked against "
        "its pinned fingerprint.",
        HOLDER,
    ),
    "GET /admin/system-health/docs/{doc}": Op(
        "Open a Court API Document",
        "One specification document as a PDF shown in the browser (`#page=N` opens it at a page), never from a "
        "public path. 404 `not_found` for an unknown id; 404 `doc_missing` when the file is absent or not the "
        "pinned edition. Not audited.",
        HOLDER,
        errors={404: "not_found doc_missing"},
    ),
    "GET /admin/system-health/token": Op(
        "Read the Court Access Token State",
        "Whether a court access token is held, minutes left, when it was issued and expires, whether the gateway "
        "accepted it since, and the last renewal; never the token itself. No token request. Not audited.",
        HOLDER,
    ),
    "POST /admin/system-health/token/check": Op(
        "Check the Court Access Token",
        "Makes one token request (no retry) that replaces the shared token. A token-service failure is a 200 "
        "with `ok: false`. Audited.",
        HOLDER,
        court="Refused before any request and writing nothing: 409 `napix_off`, `check_running`; 429 "
        "`check_too_soon`, `test_limit` (shared with test calls), `napix_budget`.",
        errors={
            409: "napix_off check_running",
            429: "check_too_soon test_limit napix_budget",
            503: "napix_busy",
        },
    ),
    "GET /admin/system-health/services": Op(
        "Check the ASLMS Services",
        "Runs the ASLMS service checks in parallel, each within a time limit (the API, the database through "
        "the pool and directly, Redis, the workers, the scheduler, the virus scanner, backups, the document store, "
        "the portal and the local models), and answers the overall line across the court cards and the services."
        + NO_CALL
        + " Not audited.",
        HOLDER,
    ),
}

OPS_HEALTH: dict[str, Op] = {
    "GET /health": Op(
        "Check the API Is Up",
        'Answers `{"status": "ok"}` with the running version when the API process is up. Checks nothing '
        "else; for the services use System Health.",
        PUBLIC,
    ),
}

OPS: dict[str, Op] = {**SYSTEM, **OPS_HEALTH}
