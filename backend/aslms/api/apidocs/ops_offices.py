"""Offices and Designations (`offices`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, SIGNED_IN, Op, fn

SCOPE = (
    "Only offices inside the caller's offices are visible (everything for a State-wide view); an inactive office "
    "only to holders of Manage Offices (`offices.manage`). Any other office answers 404."
)
MANAGE = "The office must be inside the caller's offices and may not be the caller's own office. " + SCOPE
IN_USE = (
    " An office that still has active memberships, child offices or claimed cases answers 409 with a message and "
    "`counts` of what holds it."
)

OPS: dict[str, Op] = {
    "GET /admin/offices": Op(
        "List the Offices",
        "The offices in the caller's scope, in tree order, each with its code, name, kind and path. "
        "`include_inactive` adds inactive offices; `missing_head=true` lists only the active departments that "
        "have no head.",
        fn("users.view"),
        rule="`include_inactive` and `missing_head` need Manage Offices (`offices.manage`).",
        errors={403: PLAIN},
    ),
    "GET /admin/offices/tree": Op(
        "Read the Office Tree",
        "The caller's scope as a tree: the root office for a State-wide view, otherwise the caller's own offices, "
        "each with its children.",
        fn("users.view"),
        rule="`include_inactive` needs Manage Offices (`offices.manage`).",
        errors={403: PLAIN},
    ),
    "GET /admin/offices/choices": Op(
        "List the Offices an Office Picker May Offer",
        "The offices one picker may offer, in tree order, chosen by `purpose`: `users` (the scope of the user "
        "list), `membership` (offices where the caller may add a membership), `office_parent` (where a new "
        "office may be placed), `counsel_codes`, `keywords` and `watchlist` (where the caller may keep that "
        "mapping), each the offices under the caller's memberships that hold the function, active only; `audit`: "
        "every office, inactive ones included. `include_inactive=true` widens `users` only.",
        SIGNED_IN,
        rule="Each purpose needs its function: `users` See Users (`users.view`), `membership` Add Users (`users.create`) "
        "(`users.create`), `office_parent` Manage Offices (`offices.manage`), the mapping purposes their mapping "
        "function, `audit` the audit function in a State-wide membership (403 `audit_scope`). "
        "`include_inactive` needs Manage Offices.",
        errors={400: PLAIN, 403: f"audit_scope {PLAIN}"},
    ),
    "POST /admin/offices": Op(
        "Create an Office",
        "Creates an office under a parent office the caller looks after. A department is created with its head, "
        "chosen from existing logins by `user_id` or `email` with a designation; no login is created here. "
        "Audited.",
        fn("offices.manage"),
        rule="The parent must be inside the caller's offices.",
        errors={
            400: f"head_required bad_field {PLAIN}",
            403: PLAIN,
            409: f"login_inactive super_admin_single {PLAIN}",
        },
    ),
    "GET /admin/offices/{code}": Op(
        "Read an Office",
        "One office with its parent, tier, depth, notes, validity dates, the counts of what depends on it and, for "
        "a department, whether it has no head.",
        fn("users.view"),
        rule=SCOPE,
        errors={404: PLAIN},
    ),
    "PATCH /admin/offices/{code}": Op(
        "Update an Office",
        "Changes an office's name, notes or the date it is valid from. Only the fields sent change; the code and the place in "
        "the tree do not. Audited.",
        fn("offices.manage"),
        rule=MANAGE,
        errors={400: PLAIN, 403: PLAIN, 404: PLAIN},
    ),
    "POST /admin/offices/{code}/deactivate": Op(
        "Deactivate an Office",
        "Marks an office inactive. Nothing is deleted; it can be reactivated." + IN_USE + " Audited.",
        fn("offices.manage"),
        rule="The root office and the caller's own office cannot be deactivated. " + MANAGE,
        errors={400: PLAIN, 403: PLAIN, 404: PLAIN, 409: PLAIN},
    ),
    "POST /admin/offices/{code}/reactivate": Op(
        "Reactivate an Office",
        "Makes an inactive office active again. A department is reactivated with its head (`head`, as in "
        "creation); the parent office must be active. Audited.",
        fn("offices.manage"),
        rule=MANAGE,
        errors={
            400: f"head_required bad_field {PLAIN}",
            403: PLAIN,
            404: PLAIN,
            409: "login_inactive super_admin_single",
        },
    ),
    "GET /admin/offices/{code}/admins": Op(
        "Read a Department's Administrator",
        "The Department Administrator of the department: none or one login.",
        fn("users.view"),
        rule=SCOPE,
        errors={404: PLAIN},
    ),
    "POST /admin/offices/{code}/admins": Op(
        "Name a Department's First Administrator",
        "Gives an active department its Department Administrator (an existing login, or a new one with e-mail and "
        "full name). A department that already has one answers 409 `admin_exists`; use the replacement. Audited.",
        fn("users.create"),
        rule="The Super Administrator only.",
        errors={400: PLAIN, 403: PLAIN, 404: PLAIN, 409: "admin_exists login_inactive"},
    ),
    "PUT /admin/offices/{code}/admin": Op(
        "Replace a Department's Administrator",
        "Replaces the Department Administrator: the outgoing administrator becomes an officer (`dept_officer`, "
        "the default) or leaves through the per-item exit (`end`, with `assignments` and the `items_fingerprint` "
        "of the exit preview), then the incoming administrator is made. Audited.",
        fn("users.create"),
        rule="The Super Administrator only.",
        errors={
            400: f"bad_field bad_target duplicate_item {PLAIN}",
            403: PLAIN,
            404: PLAIN,
            409: "unassigned_items stale_exit login_inactive",
        },
    ),
    "GET /admin/designations": Op(
        "List the Designations",
        "The State-wide designation list, for profile and user forms. `include_inactive` adds turned-off "
        "designations.",
        SIGNED_IN,
        rule="`include_inactive` needs Manage Designations (`admin.designations`).",
        errors={403: PLAIN},
    ),
    "POST /admin/designations": Op(
        "Add a Designation",
        "Adds a designation to the State-wide list. Audited.",
        fn("admin.designations"),
        errors={400: PLAIN, 409: PLAIN},
    ),
    "PATCH /admin/designations/{code}": Op(
        "Rename a Designation",
        "Changes a designation's name or order. The code does not change. Audited.",
        fn("admin.designations"),
        errors={400: PLAIN, 404: PLAIN},
    ),
    "POST /admin/designations/{code}/deactivate": Op(
        "Turn a Designation Off",
        "Stops a designation from being offered for new memberships; existing memberships keep it. Audited.",
        fn("admin.designations"),
        errors={400: PLAIN, 404: PLAIN},
    ),
    "POST /admin/designations/{code}/reactivate": Op(
        "Turn a Designation On Again",
        "Offers a turned-off designation again. Audited.",
        fn("admin.designations"),
        errors={400: PLAIN, 404: PLAIN},
    ),
}
