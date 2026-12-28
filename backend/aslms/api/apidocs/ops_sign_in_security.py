"""Sign-In Security (`sign-in-security`)."""

from __future__ import annotations

from aslms.api.apidocs import Op, fn

ACCESS = fn("admin.sign_in_security")
RULE = "Reserved to the Super Administrator: the function cannot be given to a user type or a person."

OPS: dict[str, Op] = {
    "GET /admin/sign-in-security": Op(
        "Read the Sign-In Methods",
        "Which optional sign-in methods people may switch on: the current version with its reason, who made it "
        "and when; every method with its label, whether it is built (`available`), whether people may switch it "
        "on (`enabled`), whether it is always on (the e-mailed code), what a planned method needs, and how many "
        "logins sign in with it now; and the earlier versions, newest first.",
        ACCESS,
        rule=RULE,
    ),
    "PUT /admin/sign-in-security": Op(
        "Change the Sign-In Methods",
        "Saves a new version of the optional methods people may switch on (`methods_enabled`, today `totp` or "
        "none) with a reason of 3 to 500 characters. The e-mailed code is always on and is not listed (422 "
        "`bad_field`); a planned method such as Text Message answers 422 `method_not_available`. Switching a "
        "method off stops new set-ups only: people who already use it keep it. The same list again writes "
        "nothing. Audited.",
        ACCESS,
        rule=RULE,
        errors={422: "bad_field method_not_available"},
        request_example={"methods_enabled": ["totp"], "reason": "Owner's decision"},
    ),
}
