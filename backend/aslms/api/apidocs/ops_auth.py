"""Sign-In and Profile (`auth`), with the authenticator app."""

from __future__ import annotations

from aslms.api.apidocs import PLAIN, PUBLIC, SIGNED_IN, Op

USER_EXAMPLE = {
    "id": "0190f7a2-0000-7000-8000-000000000001",
    "email": "officer@example.org",
    "full_name": "Officer A",
    "role": "dept_officer",
    "office": {
        "id": "0190f7a2-0000-7000-8000-0000000000a1",
        "code": "DEPT-X",
        "name": "Example Department",
        "kind": "department",
        "path": "STATE.DEPT-X",
        "is_active": True,
    },
    "designation": "Under Secretary",
    "mobile": "9XXXXXXXXX",
    "is_active": True,
    "must_confirm_profile": False,
    "must_change_password": False,
    "profile_confirmed_at": "2026-10-01T10:00:00+05:30",
    "last_login_at": "2026-11-25T09:30:00+05:30",
    "created_at": "2026-10-01T09:00:00+05:30",
    "memberships": [],
}

OPS: dict[str, Op] = {
    "POST /auth/login": Op(
        "Sign In: Step One (Password)",
        "Checks the e-mail address and password and e-mails a six-digit code to the login's address; a code is "
        "sent at every sign-in. For a login that has switched the authenticator app on, nothing is sent: "
        "`method` is `totp`, `sent_to` is null and the six-digit code comes from the app; `recovery_allowed` says "
        "whether the recovery code may be used instead (`POST /auth/recovery/verify`). The answer names the "
        "challenge to complete with `POST /auth/otp/verify`, where the code was sent (masked), how long the code "
        "lasts and when a new one may be asked for. A wrong e-mail, "
        "a wrong password and a turned-off login all give the same answer, `invalid_credentials`. Repeated "
        "failures lock the login for a while (`locked`, with `retry_after`). The attempt is counted and audited.",
        PUBLIC,
        errors={
            401: "invalid_credentials",
            429: "locked too_many_codes",
            502: "mail_failed",
            503: "mail_not_configured",
        },
        request_example={"email": "officer@example.org", "password": "your password", "device_token": None},
        response_example={
            "step": "otp",
            "challenge_id": "0190f7a2-0000-7000-8000-0000000000c1",
            "purpose": "login",
            "method": "email",
            "recovery_allowed": False,
            "sent_to": "o***@example.org",
            "expires_in": 600,
            "resend_after": 120,
        },
    ),
    "POST /auth/otp/verify": Op(
        "Sign In: Step Two (Code)",
        "Completes the sign-in with the six-digit code: the e-mailed code, or the code from the authenticator app "
        "when the challenge's `method` is `totp` (each app code is accepted once; a code already used answers "
        "`otp_invalid`). Answers the access token (a bearer token sent as "
        "`Authorization: Bearer <token>`), the refresh token, the login, `next_step` (`ready`, `change_password` "
        "or `confirm_profile`) and, when the device is new, a `device_token` to keep and send at the next sign-in "
        "(a new device also gets an e-mailed notice). A wrong code answers `otp_invalid` with `attempts_left`; an "
        "expired or used code `otp_expired`. When the server's authenticator key is missing, an app code cannot "
        "be checked and the answer is 503 `authenticator_unavailable`.",
        PUBLIC,
        errors={
            401: "otp_invalid otp_expired invalid_credentials",
            429: "locked",
            503: "authenticator_unavailable",
        },
        request_example={"challenge_id": "0190f7a2-0000-7000-8000-0000000000c1", "code": "123456"},
        response_example={
            "access_token": "eyJ...",
            "refresh_token": "rt_...",
            "token_type": "bearer",
            "expires_in": 1800,
            "session_expires_in": 43200,
            "user": USER_EXAMPLE,
            "next_step": "ready",
            "device_token": None,
        },
    ),
    "POST /auth/otp/resend": Op(
        "Send a New Sign-In Code",
        "Sends a new code for a sign-in challenge; the previous code stops working. Inside the waiting time the "
        "answer is 429 `too_many_codes` with `retry_after`. For a password-reset challenge, or an unknown "
        "challenge, the answer is the same neutral 202 answer as `POST /auth/password-reset/request`, so nobody "
        "can learn whether an account exists. An authenticator-app challenge has nothing to send: 409 "
        "`nothing_to_resend`.",
        PUBLIC,
        errors={
            401: "otp_expired",
            409: "nothing_to_resend",
            429: "locked too_many_codes",
            502: "mail_failed",
            503: "mail_not_configured",
        },
    ),
    "POST /auth/recovery/verify": Op(
        "Sign In With the Recovery Code",
        "Completes an authenticator-app sign-in with the login's recovery code in place of the app's code, for a "
        "person whose phone is lost or broken. The recovery code works once: the answer carries the tokens, as "
        "`POST /auth/otp/verify`, and a new recovery code in `recovery_code`, shown only this once (the answer is "
        "never cached). The session opened this way may set up a new app without a current app code. A wrong "
        "recovery code answers `otp_invalid` with `attempts_left` and counts toward the sign-in lock; an e-mail "
        "challenge, or a login with no recovery code, answers 409 `no_recovery_code`. Audited, and the person is "
        "e-mailed a notice that carries no code.",
        PUBLIC,
        errors={
            401: "otp_invalid otp_expired",
            409: "no_recovery_code",
            429: "locked",
            503: "authenticator_unavailable",
        },
    ),
    "POST /auth/password-reset/request": Op(
        "Ask for a Password Reset Code",
        "E-mails a six-digit reset code when the address belongs to an active login. The answer is always 202 "
        "with a challenge id and the same timings, whether or not the account exists.",
        PUBLIC,
        errors={429: "too_many_codes", 502: "mail_failed", 503: "mail_not_configured"},
    ),
    "POST /auth/password-reset/confirm": Op(
        "Set a New Password With the Reset Code",
        "Takes the reset code and the new password. A login with the authenticator app also gives "
        "`authenticator_code`, a current code from the app: after a right e-mailed code without it the answer is "
        "409 `authenticator_code_required`, the e-mailed code stays usable and nothing is counted. An app code "
        "alone, or a recovery code, is never accepted. On success every session of the login ends and the person "
        "signs in again with the new password. Audited.",
        PUBLIC,
        errors={
            401: "otp_invalid otp_expired",
            409: "authenticator_code_required",
            422: "weak_password",
            429: "locked",
            503: "authenticator_unavailable",
        },
    ),
    "POST /auth/refresh": Op(
        "Renew the Access Token",
        "Exchanges a refresh token for a new access token and refresh token; the old refresh token stops working. "
        "Presenting a refresh token that was already exchanged ends every session of the login "
        "(`session_ended`), since it may have been copied. Once the session has lapsed (30 minutes without the "
        "person's own activity, or 12 hours after the code sign-in) the answer is `session_idle` or "
        "`session_limit`. A renewal is not counted as activity.",
        PUBLIC,
        errors={401: "refresh_invalid session_ended session_idle session_limit session_invalid"},
    ),
    "POST /auth/logout": Op(
        "Sign Out",
        "Withdraws the refresh token and ends the caller's session. Audited.",
        SIGNED_IN,
        before_gate=True,
    ),
    "POST /me/activity": Op(
        "Record the Person's Activity",
        "Tells ASLMS the person acted (a click, typing, moving to another page), so the session's 30-minute "
        "idle time starts again. No other request counts as activity. A lapsed session cannot be revived this "
        "way: the answer is 401 `session_idle` or `session_limit`. Not audited.",
        SIGNED_IN,
        before_gate=True,
        errors={401: f"session_idle session_limit {PLAIN}"},
    ),
    "GET /me": Op(
        "Read My Login",
        "The caller's own login, each active membership (office, designation, user type) with its functions, "
        "and the union of those functions, which decides what the caller may do. `memberships` is empty for a "
        "login that has left its last office. `assistant_mode` says whether the Case Assistant is offered; "
        "`user.authenticator_enabled` whether the login signs in with the authenticator app.",
        SIGNED_IN,
        before_gate=True,
    ),
    "POST /me/password": Op(
        "Change My Password",
        "Changes the caller's own password (also the first-sign-in step). Every other session of the login ends "
        "and a fresh token pair for this device is returned. A wrong current password counts as a failed "
        "attempt. Audited.",
        SIGNED_IN,
        before_gate=True,
        errors={401: "wrong_password", 422: "weak_password", 429: "locked"},
    ),
    "GET /me/profile": Op(
        "Read My Profile",
        "The caller's name, designation, e-mail address and mobile number, and whether the profile has been "
        "confirmed.",
        SIGNED_IN,
        before_gate=True,
    ),
    "POST /me/profile/confirm": Op(
        "Confirm My Profile",
        "The first-sign-in step after the password: the person checks the name and gives a mobile number "
        "(mandatory, an Indian 10-digit number). Refused before the own password is set "
        "(`password_change_required`) and when already confirmed (`already_confirmed`). Audited.",
        SIGNED_IN,
        before_gate=True,
        errors={400: "invalid_mobile invalid_name", 409: "password_change_required already_confirmed"},
    ),
    "PATCH /me/profile": Op(
        "Update My Profile",
        "Changes the caller's own name or mobile number. Only the fields sent change. Audited.",
        SIGNED_IN,
        errors={400: "invalid_mobile invalid_name"},
    ),
    "GET /me/devices": Op(
        "List My Devices",
        "The devices the caller has signed in from, newest first; `current` marks the device named by the "
        "`X-Device-Token` header.",
        SIGNED_IN,
    ),
    "POST /me/devices/{device_id}/revoke": Op(
        "Sign a Device Out",
        "Signs one of the caller's devices out: the device record and its refresh tokens stop working. Another "
        "login's device answers 404. Audited.",
        SIGNED_IN,
        errors={404: "not_found"},
    ),
    "GET /me/authenticator": Op(
        "Read My Authenticator App",
        "Whether the caller may set the authenticator app up now (`available`: the method is switched on for new "
        "set-ups and the server's key is usable), its state (`none`, `pending` or `active`), when it was switched "
        "on and last used, whether a recovery code is live, and whether this session may replace the app without "
        "a current code (it was opened with the recovery code). Never the secret.",
        SIGNED_IN,
    ),
    "POST /me/authenticator/setup": Op(
        "Start Setting Up the Authenticator App",
        "Creates a new key and answers it once, as an `otpauth://` address, a QR code (`qr_data_uri`, an SVG "
        "image) and the key in groups of four letters for typing; the answer is never cached and the key is never "
        "shown again. The set-up waits for its first code (`POST /me/authenticator/confirm`) for `expires_in` "
        "seconds and `attempts` tries. Replacing an active app needs `current_code`, a code from the current app, "
        "unless this session was opened with the recovery code; a wrong `current_code` counts toward the sign-in "
        "lock. A new set-up ends an earlier unfinished one. Audited.",
        SIGNED_IN,
        errors={
            401: "otp_invalid",
            409: "method_disabled already_enrolled",
            429: "too_many_setups locked",
            503: "authenticator_unavailable",
        },
    ),
    "POST /me/authenticator/confirm": Op(
        "Confirm the Authenticator App",
        "The first code from the app switches it on. The answer carries the recovery code, shown only this once "
        "(never cached), and the app's state. From the next sign-in ASLMS asks for the app's code instead of an "
        "e-mailed code; any e-mailed sign-in code still open stops working. A wrong code answers `otp_invalid` "
        "with `attempts_left` and does not count toward the sign-in lock; past its time, or after the last try, "
        "the set-up answers 410 `setup_expired`. Audited, with an e-mailed notice.",
        SIGNED_IN,
        errors={401: "otp_invalid", 410: "setup_expired", 503: "authenticator_unavailable"},
    ),
    "POST /me/authenticator/recovery-code": Op(
        "Get a New Recovery Code",
        "A current code from the app issues a new recovery code, shown only this once (never cached); the earlier "
        "recovery code stops working. A wrong code counts toward the sign-in lock. Audited.",
        SIGNED_IN,
        errors={401: "otp_invalid", 409: "not_enrolled", 429: "locked", 503: "authenticator_unavailable"},
    ),
    "POST /me/authenticator/remove": Op(
        "Switch the Authenticator App Off",
        "A current code from the app switches it off, with its recovery code; the next sign-in e-mails a code "
        "again and this session is kept. No password or recovery code stands in for the app's code, and a wrong "
        "code counts toward the sign-in lock. Any login may do it, the Super Administrator included. Audited, "
        "with an e-mailed notice.",
        SIGNED_IN,
        errors={401: "otp_invalid", 409: "not_enrolled", 429: "locked", 503: "authenticator_unavailable"},
    ),
    "POST /me/authenticator/reset-request": Op(
        "Ask for a Reset of My Authenticator App",
        "For a person still signed in whose phone is lost: opens an Authenticator App Reset request for their own "
        "login, decided by the Super Administrator (202 with the request). On approval the app, its recovery code "
        "and every session of the login end, and the next sign-in uses the e-mailed code. One open request per "
        "login. The Super Administrator's own app is reset only from the server's command line. Audited, and the "
        "person is e-mailed a notice.",
        SIGNED_IN,
        errors={
            400: "bad_field",
            403: "super_admin_cli_only no_office",
            409: "ticket_open not_enrolled",
        },
    ),
}
