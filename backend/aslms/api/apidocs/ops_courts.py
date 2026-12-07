"""Courts and Forums (`courts`)."""

from __future__ import annotations

from aslms.api.apidocs import SIGNED_IN, Op, fn

ADMIN = fn("admin.courts")
FORUM_ONLY = (
    "Only a forum (a row with no NAPIX family) is changed here; a High Court seat or a District Court read from the "
    "court's masters answers 409 `not_forum`."
)

OPS: dict[str, Op] = {
    "GET /reference/courts": Op(
        "List Courts and Forums for Pickers",
        "The courts and forums for court pickers, active rows by default, by level then name: the High Court seats, "
        "the District Courts read from the court's masters and the forums the Super Administrator keeps (the "
        "Supreme Court, tribunals, commissions, other High Courts). Each row names its level, NAPIX family (none for "
        "a forum), establishment code, the court part of its cases' numbers, district, complex and place. Filter "
        "by `level`, `family` (hc, dc or none), `district` and words in `q`. Court master data, the same for every "
        "reader; no court call.",
        SIGNED_IN,
        errors={400: "bad_filter"},
    ),
    "GET /reference/courts/{court_id}/case-types": Op(
        "List a Court's Case Types",
        "The active case types of one court or forum by short name, each with its source (the court's master or "
        "kept by the Super Administrator). `loaded` is false for a NAPIX court whose case-type master has not been "
        "read yet. Court master data; no court call.",
        SIGNED_IN,
        errors={404: "not_found"},
    ),
    "GET /admin/courts": Op(
        "List Courts and Forums for Administration",
        "Every court and forum, active and inactive unless `active` is given, with the number of cases held for "
        "each and of its active case types, and whether it is kept here (`editable`, true for a forum). Filters as "
        "for the pickers, paged by `limit` (1 to 200) and `offset`.",
        ADMIN,
        errors={400: "bad_filter"},
    ),
    "POST /admin/courts": Op(
        "Add a Forum",
        "Adds a forum with its name, level (hc for another High Court, sc, tribunal or other; District Courts come "
        "only from the court's masters, 400 `bad_level`) and code, the court part of its cases' numbers: 2 to 10 "
        "capital letters or digits starting with a letter, not held by another court or by an office (409 "
        "`code_taken`). The name is unique among active forums whatever its case (409 `name_taken`). Audited.",
        ADMIN,
        errors={400: "bad_level bad_code bad_name", 409: "code_taken name_taken"},
    ),
    "PATCH /admin/courts/{court_id}": Op(
        "Edit a Forum",
        "Changes a forum's name, short name or place, and its code only while no case of the forum exists (409 "
        f"`code_in_use`, with the count). {FORUM_ONLY} Audited when something changed.",
        ADMIN,
        errors={
            400: "bad_code bad_name",
            404: "not_found",
            409: "not_forum code_taken code_in_use name_taken",
        },
    ),
    "POST /admin/courts/{court_id}/deactivate": Op(
        "Deactivate a Forum",
        "Takes a forum out of the pickers, with a reason. Refused while a case entered by hand for the forum is "
        f"still Open (409 `open_cases`, with the count). {FORUM_ONLY} Never deleted; audited.",
        ADMIN,
        errors={400: "bad_reason", 404: "not_found", 409: "not_forum open_cases"},
    ),
    "POST /admin/courts/{court_id}/reactivate": Op(
        "Reactivate a Forum",
        "Brings a deactivated forum back, with a reason, while no other active forum has its name (409 "
        f"`name_taken`). {FORUM_ONLY} Audited.",
        ADMIN,
        errors={400: "bad_reason", 404: "not_found", 409: "not_forum name_taken"},
    ),
    "GET /admin/courts/{court_id}/case-types": Op(
        "List a Court's Case Types for Administration",
        "Every case type of one court or forum, active and inactive, with its source and whether its master has "
        "been read (`loaded`).",
        ADMIN,
        errors={404: "not_found"},
    ),
    "POST /admin/courts/{court_id}/case-types": Op(
        "Add a Forum Case Type",
        "Adds a case type to a forum with a short name and an optional full name; the short name is unique on the "
        f"forum whatever its case (409 `name_taken`). {FORUM_ONLY} Audited.",
        ADMIN,
        errors={400: "bad_name", 404: "not_found", 409: "not_forum name_taken"},
    ),
    "PATCH /admin/case-types/{type_id}": Op(
        "Edit a Forum Case Type",
        "Changes a forum case type's short or full name (409 `name_taken` for a short name already on the forum). "
        "A case type read from the court's master answers 409 `not_forum`. Audited when something changed.",
        ADMIN,
        errors={400: "bad_name", 404: "not_found", 409: "not_forum name_taken"},
    ),
    "POST /admin/case-types/{type_id}/deactivate": Op(
        "Deactivate a Forum Case Type",
        "Takes a forum case type out of the pickers, with an optional reason; cases already entered keep it. A case "
        "type read from the court's master answers 409 `not_forum`. Never deleted; audited.",
        ADMIN,
        errors={404: "not_found", 409: "not_forum"},
    ),
    "POST /admin/case-types/{type_id}/reactivate": Op(
        "Reactivate a Forum Case Type",
        "Brings a deactivated forum case type back, with an optional reason. A case type read from the court's "
        "master answers 409 `not_forum`. Audited.",
        ADMIN,
        errors={404: "not_found", 409: "not_forum"},
    ),
    "POST /admin/courts/{court_id}/load-case-types": Op(
        "Queue the Reading of a Court's Case Types",
        "Queues the case-type master of one High Court seat or District Court for the background worker, which "
        "reads it in that court family's hourly allowance; nothing is called here. `queued` is false when the same "
        "request is already waiting. A forum answers 409 `not_napix`. Audited.",
        fn("admin.courts", "admin.masters_sync"),
        errors={404: "not_found", 409: "not_napix"},
    ),
}
