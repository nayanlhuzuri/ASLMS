"""Users and Memberships (`users`)."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, Op, fn

SCOPE = "Only logins with an active membership in the offices the caller looks after are visible; any other answers 404."
LOGIN_SCOPE = (
    "The caller's offices must cover the office of the login's primary membership (the Super Administrator may act "
    "on any login). " + SCOPE
)
MEMBER_SCOPE = "The caller's offices must cover the membership's office. " + SCOPE

OPS: dict[str, Op] = {
    "GET /admin/users": Op(
        "List Logins",
        "Logins with an active membership in the caller's offices, each with all of its memberships. Filters: "
        "`office` (that office and the offices under it, or that office alone with `subtree=false`), `q` (at "
        "least 2 characters, matched against name and e-mail), `role` (the user type of an active membership), "
        "`status` (`active`: sign-in on and signed in at least once; `not_signed_in`; `off`: sign-in turned off), "
        "`include_ended` (also logins with no active membership) and `no_office` (only logins with no office "
        "yet). Paging with `limit` (1 to 200) and `offset`; the `X-Total-Count` header counts the same filters. "
        "Without `limit` every row is returned. `sort` (`email`, the default A to Z, `name`, `last_login`) with "
        "`dir` (`asc` or `desc`) orders the list; a key outside these answers 400 `bad_sort`.",
        fn("users.view"),
        rule="`include_ended` and `no_office` need a State-wide view (403 `scope`). " + SCOPE,
        errors={400: "bad_field bad_sort", 403: "scope", 404: PLAIN},
    ),
    "GET /admin/users/lookup": Op(
        "Find a Person by E-Mail",
        "Finds one person by exact e-mail address, so a membership in the caller's own offices can be added for "
        "someone from elsewhere: the login's id, name and memberships (office code, designation, user type). "
        "There is no list of other departments' logins.",
        fn("users.create"),
        errors={404: PLAIN},
    ),
    "POST /admin/users": Op(
        "Create a Login",
        "Creates a login with its first membership (`office_code`, `role` and optionally a designation and "
        "functions). With both `office_code` and `role` left empty it creates a login with no office yet, which "
        "can sign in and sees nothing until it is named head of an office or added to one. A welcome e-mail is "
        "sent. Audited.",
        fn("users.create"),
        rule="A login with no office yet: the Super Administrator only. Functions given with the membership need "
        "Give or Take Single Functions (`users.grant`), and the type must be one the caller may give (`not_delegable`). The "
        "caller's offices must cover the office.",
        errors={
            400: f"bad_field {PLAIN}",
            403: f"super_admin_only not_delegable {PLAIN}",
            409: "email_taken one_per_department super_admin_single one_dept_admin use_head_change",
            422: "weak_password",
        },
    ),
    "GET /admin/users/{user_id}": Op(
        "Read a Login",
        "One login with all of its memberships (office, designation, user type, active or ended), its contact "
        "details and sign-in state, and `authenticator`: whether it signs in with the authenticator app, when it "
        "was switched on and last used, and any open reset request. Never the app's key.",
        fn("users.view"),
        rule=SCOPE,
        errors={404: PLAIN},
    ),
    "PATCH /admin/users/{user_id}": Op(
        "Update a Login",
        "Changes login-level fields: name, mobile number, e-mail address, and the designation of the primary "
        "membership. Only the fields sent change. An e-mail change ends the login's sessions and sends a notice "
        "to the old address. Audited.",
        fn("users.edit"),
        rule="The Super Administrator's own login is changed only from the command line (`super_admin_cli_only`). "
        + LOGIN_SCOPE,
        errors={
            400: f"invalid_mobile {PLAIN}",
            403: f"super_admin_cli_only {PLAIN}",
            404: PLAIN,
            409: "email_taken",
        },
    ),
    "POST /admin/users/{user_id}/enable": Op(
        "Turn Sign-In On for a Login",
        "Lets the login sign in again. Audited.",
        fn("users.enable_disable"),
        rule="The Super Administrator's login is changed only from the command line. " + LOGIN_SCOPE,
        errors={403: f"super_admin_cli_only {PLAIN}", 404: PLAIN},
    ),
    "POST /admin/users/{user_id}/disable": Op(
        "Turn Sign-In Off for a Login",
        "Stops the login from signing in and ends its sessions. Its records, memberships and history stay. "
        "Audited.",
        fn("users.enable_disable"),
        rule="The Super Administrator's login is changed only from the command line, a department head's login "
        "cannot be turned off until the head is replaced, and nobody can turn off their own login. "
        + LOGIN_SCOPE,
        errors={403: f"super_admin_cli_only {PLAIN}", 404: PLAIN, 409: "head_required"},
    ),
    "PUT /admin/users/{user_id}/type": Op(
        "Change the User Type of the Primary Membership",
        "Changes the user type of the login's primary membership, with the same limits as changing a membership. "
        "Kept for older clients; the membership operations are the current way. Audited.",
        fn("users.set_type"),
        rule="The type must be one the caller may give. " + LOGIN_SCOPE,
        errors={
            403: f"not_delegable {PLAIN}",
            404: PLAIN,
            409: "use_head_change head_required one_dept_admin",
        },
    ),
    "POST /admin/users/{user_id}/password": Op(
        "Set a Temporary Password",
        "Sets a new password for the login, which must change it at its next sign-in; every session of the login "
        "ends. Audited.",
        fn("users.reset_password"),
        rule="The Super Administrator's password is set only by the Super Administrator. " + LOGIN_SCOPE,
        errors={403: PLAIN, 404: PLAIN, 422: "weak_password"},
    ),
    "GET /admin/users/{user_id}/permissions": Op(
        "Read the Functions of the Primary Membership",
        "The functions of the login's primary membership: those of its user type, the per-person changes and the "
        "result. Kept for older clients; the membership operation is the current way.",
        fn("users.view"),
        rule=SCOPE,
        errors={404: PLAIN},
    ),
    "PUT /admin/users/{user_id}/permissions/{permission}": Op(
        "Change One Function of the Primary Membership",
        "Turns one function on or off for the login's primary membership only, or returns it to its user type's "
        "setting. Kept for older clients. Audited.",
        fn("users.grant"),
        rule="Only functions the caller's acting membership holds may be given. " + LOGIN_SCOPE,
        errors={400: "reserved_function retired_function", 403: PLAIN, 404: PLAIN},
    ),
    "GET /admin/users/{user_id}/memberships": Op(
        "List a Login's Memberships",
        "Every membership of the login, active and ended: office, designation, user type, primary or not, and "
        "when it began and ended.",
        fn("users.view"),
        rule=SCOPE,
        errors={404: PLAIN},
    ),
    "POST /admin/users/{user_id}/memberships": Op(
        "Add a Membership",
        "Adds a membership for the login in an office the caller looks after, with its own designation and user "
        "type. A department head is named only through the head-change request (`use_head_change`). Audited.",
        fn("users.create"),
        rule="The type must be one the caller may give; the Super Administrator may give any type but Super "
        "Administrator.",
        errors={
            400: f"bad_field {PLAIN}",
            403: f"not_delegable {PLAIN}",
            404: PLAIN,
            409: "one_per_department super_admin_single one_dept_admin use_head_change login_inactive",
        },
    ),
    "PATCH /admin/users/{user_id}/memberships/{membership_id}": Op(
        "Change a Membership",
        "Changes a membership's designation (needs Edit User Details, `users.edit`) or user type (needs Change a User's Type, `users.set_type`). A change to "
        "department head goes through the head-change request (`use_head_change`); the current head's type "
        "cannot be changed away (`head_required`). Audited.",
        fn("users.edit", "users.set_type"),
        rule=MEMBER_SCOPE,
        errors={
            400: f"bad_field {PLAIN}",
            403: f"not_delegable {PLAIN}",
            404: PLAIN,
            409: "use_head_change head_required one_dept_admin membership_ended",
        },
    ),
    "GET /admin/users/{user_id}/memberships/{membership_id}/exit-preview": Op(
        "Preview Ending a Membership",
        "Before a membership ends: every case assigned to it and every case with it, the counts, a fingerprint "
        "of that list (sent back with the end request) and the officers of the department who may take each "
        "item. Writes nothing.",
        fn("users.enable_disable"),
        rule=MEMBER_SCOPE,
        errors={403: PLAIN, 404: PLAIN, 409: "membership_ended"},
    ),
    "POST /admin/users/{user_id}/memberships/{membership_id}/end": Op(
        "End a Membership",
        "Ends a membership once every assigned case and case with it has a target officer (an empty list when "
        "nothing is held). The list must match the preview's fingerprint (`stale_exit`). Each item moves to its "
        "target and the move is recorded. Audited.",
        fn("users.enable_disable"),
        rule=MEMBER_SCOPE,
        errors={
            400: "bad_target duplicate_item",
            403: PLAIN,
            404: PLAIN,
            409: "unassigned_items stale_exit head_required membership_ended",
        },
    ),
    "POST /admin/users/{user_id}/memberships/{membership_id}/reactivate": Op(
        "Reactivate an Ended Membership",
        "Makes an ended membership active again, with the same office, designation and user type. Audited.",
        fn("users.enable_disable"),
        rule=MEMBER_SCOPE,
        errors={
            403: PLAIN,
            404: PLAIN,
            409: "membership_active login_inactive one_per_department one_dept_admin",
        },
    ),
    "PUT /admin/users/{user_id}/primary-membership": Op(
        "Choose the Primary Membership",
        "Makes one of the login's active memberships its primary one, which decides the office shown by default "
        "and the scope of login-level changes. Audited.",
        fn("users.edit"),
        rule=LOGIN_SCOPE,
        errors={403: PLAIN, 404: PLAIN, 409: "membership_ended"},
    ),
    "GET /admin/users/{user_id}/memberships/{membership_id}/permissions": Op(
        "Read the Functions of a Membership",
        "The functions of one membership: those of its user type, the per-person changes and the result.",
        fn("users.view"),
        rule=MEMBER_SCOPE,
        errors={404: PLAIN},
    ),
    "PUT /admin/users/{user_id}/memberships/{membership_id}/permissions/{permission}": Op(
        "Change One Function of a Membership",
        "Turns one function on or off for one membership, or returns it to its user type's setting. Audited.",
        fn("users.grant"),
        rule="Only functions the caller's acting membership holds may be given. " + MEMBER_SCOPE,
        errors={400: "reserved_function retired_function", 403: PLAIN, 404: PLAIN},
    ),
    "GET /admin/users/{user_id}/memberships/{membership_id}/documents": Op(
        "List the Orders Behind a Membership",
        "The orders uploaded with the head-change requests that changed this membership.",
        fn("users.propose_head", "admin.tickets"),
        rule="The Super Administrator, or a caller holding Propose a New Head (`users.propose_head`) in the membership's "
        "department; any other caller gets 404.",
        errors={404: f"not_found {PLAIN}"},
    ),
}
