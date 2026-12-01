"""User Types and Functions (`access`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, SIGNED_IN, Op, fn

OPS: dict[str, Op] = {
    "GET /admin/permissions": Op(
        "List the Functions",
        "Every function a user type or a person can be given, with its label, its one-line explanation and the "
        "plain-language group it is shown in.",
        SIGNED_IN,
    ),
    "GET /admin/access/defaults": Op(
        "Read the Default Functions of Each User Type",
        "For every user type, which active functions it has by default (the Super Administrator has all). The "
        'portal compares the current settings with these to show "Changed From Default".',
        fn("users.view"),
    ),
    "GET /admin/access/overview": Op(
        "Summarise the User Types",
        "For every user type: how many logins in the caller's offices hold a membership of that type, how many "
        "functions are on out of all active functions, and how many differ from the defaults.",
        fn("users.view"),
        rule="Counts only logins in the offices the caller looks after.",
    ),
    "GET /admin/access/types": Op(
        "Read the Function Settings of All User Types",
        "The function settings of every user type: for each type, each function and whether it is on.",
        fn("users.view"),
    ),
    "GET /admin/access/types/{role}": Op(
        "Read the Function Settings of One User Type",
        "Each function and whether it is on for the user type named in the path.",
        fn("users.view"),
    ),
    "PUT /admin/access/types/{role}": Op(
        "Save Several Functions of One User Type",
        "Turns several functions of one user type on or off in one save. Each changed function writes its own "
        "audit row; unchanged entries are skipped. If any entry is refused, nothing is saved: the Super "
        "Administrator type cannot be changed (403), and the ticket function or a retired function cannot be "
        "turned on (400).",
        fn("access.manage_types"),
        errors={400: "reserved_function retired_function", 403: f"forbidden {PLAIN}"},
    ),
    "PATCH /admin/access/types/{role}/name": Op(
        "Rename a User Type",
        "Changes the display name and short description of a user type. The code, the memberships and the "
        "functions never change. Audited when something changed. Another type with the same name, regardless "
        "of capitals, answers 409 `label_taken`.",
        fn("access.manage_types"),
        errors={
            403: PLAIN,
            409: "label_taken",
            422: "label_required label_too_long label_bad_characters description_too_long",
        },
    ),
    "PUT /admin/access/types/{role}/{permission}": Op(
        "Turn One Function On or Off for a User Type",
        "Turns one function on or off for one user type. Audited. The Super Administrator type cannot be "
        "changed, and the ticket function or a retired function cannot be turned on.",
        fn("access.manage_types"),
        errors={400: "reserved_function retired_function", 403: PLAIN},
    ),
}
