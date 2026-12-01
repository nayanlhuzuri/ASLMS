"""Sign-In and Profile (`auth`)."""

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
        "sent at every sign-in. The answer names the challenge to complete with `POST /auth/otp/verify`, where "
        "the code was sent (masked), how long the code lasts and when a new one may be asked for. A wrong e-mail, "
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
            "sent_to": "o***@example.org",
            "expires_in": 600,
            "resend_after": 120,
        },
    ),
    "POST /auth/otp/verify": Op(
        "Sign In: Step Two (E-Mailed Code)",
        "Completes the sign-in with the six-digit code. Answers the access token (a bearer token sent as "
        "`Authorization: Bearer <token>`), the refresh token, the login, `next_step` (`ready`, `change_password` "
        "or `confirm_profile`) and, when the device is new, a `device_token` to keep and send at the next sign-in "
        "(a new device also gets an e-mailed notice). A wrong code answers `otp_invalid` with `attempts_left`; an "
        "expired or used code `otp_expired`.",
        PUBLIC,
        errors={401: "otp_invalid otp_expired invalid_credentials", 429: "locked"},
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
        "can learn whether an account exists.",
        PUBLIC,
        errors={
            401: "otp_expired",
            429: "locked too_many_codes",
            502: "mail_failed",
            503: "mail_not_configured",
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
        "Takes the reset code and the new password. On success every session of the login ends and the person "
        "signs in again with the new password. Audited.",
        PUBLIC,
        errors={401: "otp_invalid otp_expired", 422: "weak_password", 429: "locked"},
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
        "login that has left its last office. `assistant_mode` says whether the Case Assistant is offered.",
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
}
