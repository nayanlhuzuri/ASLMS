"""Design `totp-authenticator` end to end through the API with a `RecordingMailer`: enrolment, the app replacing the
e-mailed code once switched on, the window and replay, the shared sign-in lock, the recovery code, switching off,
password reset with the app, the set-up sweep, and no secret, code or recovery code in any audit row, log record or
mail. Every refused step's counter and audit row is read back in a new session (committed, not rolled back)."""

from __future__ import annotations

import base64
import logging
import re
from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aslms.api.main import create_app
from aslms.core.config import Settings
from aslms.domain.auth_methods import AuthenticatorState, UserAuthenticator, UserRecoveryCode
from aslms.domain.org import OtpCode, User, UserSession
from aslms.services import otp, second_factor, sessions
from aslms.services.audit import Actor
from aslms.services.mailer import RecordingMailer
from tests.db.auth_support import (
    app_code,
    app_secret,
    last_code,
    sign_in,
    sign_in_with_app,
    start,
    unspend_step,
)
from tests.db.world import PW, USERS

JWT = "test-secret-of-at-least-thirty-two-characters"
KEY = base64.urlsafe_b64encode(b"t" * 32).decode()
OFF = USERS["edu_off1"][0]
ROOT = USERS["root"][0]
NEW_PW = "a-brand-new-passphrase-9"


class Clock:
    """Moves the sign-in services' clock (`otp.utcnow`), which the app's steps follow."""

    def __init__(self, monkeypatch) -> None:
        self.offset = timedelta(0)
        monkeypatch.setattr(otp, "utcnow", lambda: datetime.now(UTC) + self.offset)

    def move(self, **kw) -> None:
        self.offset += timedelta(**kw)


def make(world, **overrides) -> TestClient:
    values = {"aslms_jwt_secret": JWT, "aslms_totp_key": KEY, **overrides}
    app = create_app(Settings(_env_file=None, **values), world.Session)
    app.state.mailer = RecordingMailer()
    client = TestClient(app)
    client.__enter__()
    client.mailer = app.state.mailer
    client.world = world
    return client


@pytest.fixture()
def api(world):
    client = make(world)
    yield client
    client.__exit__(None, None, None)


@pytest.fixture()
def clock(monkeypatch):
    return Clock(monkeypatch)


def auth(tok: dict) -> dict:
    return {"Authorization": f"Bearer {tok['access_token']}"}


def enrol(api, email: str = OFF, tok: dict | None = None) -> tuple[dict, bytes, str]:
    """Signs in by e-mail (unless `tok` is given), sets the app up and confirms it: (token, secret, recovery code)."""
    tok = tok or sign_in(api, email, PW)
    setup = api.post("/me/authenticator/setup", headers=auth(tok))
    assert setup.status_code == 200, setup.text
    secret = app_secret(setup.json())
    done = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": setup.json()["setup_id"], "code": app_code(secret)},
    )
    assert done.status_code == 200, done.text
    return tok, secret, done.json()["recovery_code"]


def rows(api, model, email: str):
    with api.world.Session() as s:
        uid = s.scalar(sa.select(User.id).where(User.email == email))
        return list(s.scalars(sa.select(model).where(model.user_id == uid).order_by(model.created_at)))


def audit(api, email: str, action: str) -> list[dict]:
    with api.world.Session() as s:
        uid = s.scalar(sa.select(User.id).where(User.email == email))
        return [
            r.after or {}
            for r in s.execute(
                sa.text(
                    "SELECT after FROM audit_log WHERE action = :a AND (entity_id = :u OR actor_user_id = :u) "
                    "ORDER BY created_at, id"
                ),
                {"a": action, "u": uid},
            )
        ]


def wrong(secret: bytes) -> str:
    """A six-digit code the app does not show inside the window."""
    near = {app_code(secret, d) for d in range(-3, 4)}
    return next(c for c in ("000000", "111111", "222222", "333333") if c not in near)


# ------------------------------------------------------------------------------------------------ enrolment


def test_setup_shows_the_key_once_and_confirmation_switches_the_app_on(api):
    tok = sign_in(api, OFF, PW)
    state = api.get("/me/authenticator", headers=auth(tok)).json()
    assert state == {
        "available": True,
        "state": "none",
        "confirmed_at": None,
        "last_used_at": None,
        "has_recovery_code": False,
        "can_replace_without_code": False,
    }
    setup = api.post("/me/authenticator/setup", headers=auth(tok))
    assert setup.status_code == 200 and setup.headers["cache-control"] == "no-store"
    body = setup.json()
    secret = app_secret(body)
    raw = body["key_text"].replace(" ", "")
    assert body["otpauth_uri"].startswith("otpauth://totp/ASLMS:") and f"secret={raw}" in body["otpauth_uri"]
    assert body["qr_data_uri"].startswith("data:image/svg+xml;base64,")
    assert (body["issuer"], body["account"], body["expires_in"], body["attempts"]) == ("ASLMS", OFF, 900, 5)
    pending = api.get("/me/authenticator", headers=auth(tok))
    assert pending.json()["state"] == "pending" and raw not in pending.text
    [row] = rows(api, UserAuthenticator, OFF)
    assert row.state == AuthenticatorState.PENDING and secret not in bytes(row.secret_ciphertext)
    done = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": body["setup_id"], "code": app_code(secret)},
    )
    assert done.status_code == 200 and done.headers["cache-control"] == "no-store"
    assert len(done.json()["recovery_code"]) == 23 and done.json()["authenticator"]["state"] == "active"
    assert done.json()["authenticator"]["has_recovery_code"] is True
    assert api.get("/me", headers=auth(tok)).json()["user"]["authenticator_enabled"] is True
    assert [m.subject for m in api.mailer.sent][-1] == "Authenticator app switched on for ASLMS"
    assert audit(api, OFF, "auth.authenticator_enrolled")[0]["replaced"] is False
    assert audit(api, OFF, "auth.recovery_code_issued")[0]["reason"] == "enrolment"


def test_once_on_every_sign_in_asks_for_the_app_and_no_mail_is_sent(api):
    # an e-mailed challenge opened while the set-up waits for its first code
    tok = sign_in(api, OFF, PW)
    setup = api.post("/me/authenticator/setup", headers=auth(tok)).json()
    secret = app_secret(setup)
    before = start(api, OFF, PW)
    assert before.json()["method"] == "email"  # a pending set-up changes nothing yet
    early_code = last_code(api, OFF)
    r = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": setup["setup_id"], "code": app_code(secret)},
    )
    assert r.status_code == 200
    sent = len(api.mailer.sent)
    late = api.post(
        "/auth/otp/verify", json={"challenge_id": before.json()["challenge_id"], "code": early_code}
    )
    assert late.status_code == 401  # enrolment spent the login's live sign-in codes
    step = start(api, OFF, PW)
    assert step.status_code == 200
    body = step.json()
    assert (body["method"], body["sent_to"], body["resend_after"], body["recovery_allowed"]) == (
        "totp",
        None,
        0,
        True,
    )
    assert len(api.mailer.sent) == sent  # nothing sent
    resend = api.post("/auth/otp/resend", json={"challenge_id": body["challenge_id"]})
    assert resend.status_code == 409 and resend.json()["detail"]["code"] == "nothing_to_resend"
    assert len(api.mailer.sent) == sent
    unspend_step(api, OFF)  # the confirmation used this step's code
    v = api.post("/auth/otp/verify", json={"challenge_id": body["challenge_id"], "code": app_code(secret)})
    assert v.status_code == 200 and v.json()["user"]["authenticator_enabled"] is True
    assert audit(api, OFF, "auth.login")[-1]["method"] == "totp"
    with api.world.Session() as s:
        row = s.scalar(sa.select(UserSession).order_by(UserSession.started_at.desc()).limit(1))
        assert row.signed_in_with == "authenticator_code"
        assert s.scalar(sa.select(OtpCode.method).where(OtpCode.id == body["challenge_id"])) == "totp"
        assert s.scalar(sa.select(OtpCode.code_hash).where(OtpCode.id == body["challenge_id"])) is None
    # a login without the app is unchanged
    other = start(api, USERS["edu_off2"][0], PW)
    assert other.json()["method"] == "email" and other.json()["sent_to"]


def test_wrong_setup_codes_expire_the_setup_and_do_not_count_toward_the_lock(api):
    tok = sign_in(api, OFF, PW)
    for _ in range(2):
        setup = api.post("/me/authenticator/setup", headers=auth(tok)).json()
        secret = app_secret(setup)
        for i in range(5):
            r = api.post(
                "/me/authenticator/confirm",
                headers=auth(tok),
                json={"setup_id": setup["setup_id"], "code": wrong(secret)},
            )
            assert r.status_code == 401 and r.json()["detail"]["attempts_left"] == 4 - i
        r = api.post(
            "/me/authenticator/confirm",
            headers=auth(tok),
            json={"setup_id": setup["setup_id"], "code": app_code(secret)},
        )
        assert r.status_code == 410 and r.json()["detail"]["code"] == "setup_expired"
    setup = api.post("/me/authenticator/setup", headers=auth(tok)).json()
    r = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": setup["setup_id"], "code": wrong(app_secret(setup))},
    )
    assert r.status_code == 401
    assert len(audit(api, OFF, "auth.authenticator_setup_failed")) == 11  # committed with each 401
    assert audit(api, OFF, "auth.otp_failed") == []
    assert sign_in(api, OFF, PW)["next_step"] == "ready"  # 11 wrong set-up codes leave sign-in open


def test_expired_and_replaced_setups(api, clock):
    tok = sign_in(api, OFF, PW)
    first = api.post("/me/authenticator/setup", headers=auth(tok)).json()
    second = api.post("/me/authenticator/setup", headers=auth(tok)).json()
    old, new = rows(api, UserAuthenticator, OFF)
    assert old.state == AuthenticatorState.ENDED and old.end_reason == "abandoned"
    assert old.secret_ciphertext is None and old.secret_nonce is None and old.key_fingerprint is None
    assert new.state == AuthenticatorState.PENDING
    r = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": first["setup_id"], "code": app_code(app_secret(first))},
    )
    assert r.status_code == 410
    clock.move(minutes=16)
    r = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": second["setup_id"], "code": app_code(app_secret(second))},
    )
    assert r.status_code == 410 and r.json()["detail"]["code"] == "setup_expired"


def test_setups_an_hour_and_the_method_switched_off(api, clock):
    tok = sign_in(api, OFF, PW)
    for _ in range(5):
        assert api.post("/me/authenticator/setup", headers=auth(tok)).status_code == 200
    r = api.post("/me/authenticator/setup", headers=auth(tok))
    assert r.status_code == 429 and r.json()["detail"]["code"] == "too_many_setups"
    assert r.json()["detail"]["retry_after"] > 0
    clock.move(minutes=61)
    tok = sign_in(api, OFF, PW)  # the session lapsed with the clock
    with api.world.Session() as s:
        root = s.scalar(sa.select(User).where(User.email == ROOT))
        second_factor.save_settings(s, Actor(root.id, "Root"), root, [], "pause new set-ups for now")
        s.commit()
    r = api.post("/me/authenticator/setup", headers=auth(tok))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "method_disabled"
    assert api.get("/me/authenticator", headers=auth(tok)).json()["available"] is False


def test_switched_off_for_new_setups_existing_logins_keep_the_app(api):
    _, secret, _ = enrol(api)
    with api.world.Session() as s:
        root = s.scalar(sa.select(User).where(User.email == ROOT))
        second_factor.save_settings(s, Actor(root.id, "Root"), root, [], "pause new set-ups for now")
        s.commit()
    assert sign_in_with_app(api, OFF, PW, secret)["next_step"] == "ready"


# ------------------------------------------------------------------------------------------------ window and replay


def test_window_and_replay(api, clock):
    tok, secret, _ = enrol(api)
    confirm_code = app_code(secret)
    step = start(api, OFF, PW).json()
    r = api.post("/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": confirm_code})
    assert (
        r.status_code == 401 and r.json()["detail"]["code"] == "otp_invalid"
    )  # the confirmation code, replayed
    assert "already used" in r.json()["detail"]["message"]
    for offset in (-1, 1):
        unspend_step(api, OFF)
        step = start(api, OFF, PW).json()
        r = api.post(
            "/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": app_code(secret, offset)}
        )
        assert r.status_code == 200, (offset, r.text)
        assert audit(api, OFF, "auth.login")[-1]["drift"] == offset
    unspend_step(api, OFF)
    step = start(api, OFF, PW).json()
    r = api.post("/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": app_code(secret, 2)})
    assert r.status_code == 401
    # the same code twice, across two challenges
    clock.move(seconds=90)
    code = app_code(secret)
    one = start(api, OFF, PW).json()
    assert (
        api.post("/auth/otp/verify", json={"challenge_id": one["challenge_id"], "code": code}).status_code
        == 200
    )
    two = start(api, OFF, PW).json()
    again = api.post("/auth/otp/verify", json={"challenge_id": two["challenge_id"], "code": code})
    assert again.status_code == 401 and again.json()["detail"]["code"] == "otp_invalid"


# ------------------------------------------------------------------------------------------------ the lock


def test_failures_of_every_kind_share_the_sign_in_lock(api):
    tok, secret, _ = enrol(api)
    bad = wrong(secret)
    sent = len(api.mailer.sent)
    for _ in range(3):
        r = api.post("/me/authenticator/remove", headers=auth(tok), json={"code": bad})
        assert r.status_code == 401
    for _ in range(2):
        r = api.post("/me/authenticator/setup", headers=auth(tok), json={"current_code": bad})
        assert r.status_code == 401
    step = start(api, OFF, PW).json()
    for _ in range(3):
        r = api.post("/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": bad})
        assert r.status_code == 401
    for _ in range(2):
        r = api.post(
            "/auth/recovery/verify",
            json={"challenge_id": step["challenge_id"], "recovery_code": "AAAAA-AAAAA-AAAAA-AAAAA"},
        )
        assert r.status_code in (401, 429)
    failures = audit(api, OFF, "auth.otp_failed")
    assert len(failures) == 10
    assert {f.get("method") for f in failures} == {"totp", "recovery"}
    assert {f.get("purpose") for f in failures} >= {"remove", "replace", "login"}
    r = api.post("/auth/login", json={"email": OFF, "password": PW})
    assert r.status_code == 429 and r.json()["detail"]["code"] == "locked"
    assert len(api.mailer.sent) == sent  # no mail after wrong codes
    with api.world.Session() as s:
        assert s.scalar(sa.select(OtpCode.attempts).where(OtpCode.id == step["challenge_id"])) == 5


# ------------------------------------------------------------------------------------------------ recovery


def test_recovery_code_signs_in_once_and_lets_the_app_be_replaced(api):
    _, secret, recovery = enrol(api)
    step = start(api, OFF, PW).json()
    assert step["recovery_allowed"] is True
    r = api.post(
        "/auth/recovery/verify",
        json={"challenge_id": step["challenge_id"], "recovery_code": recovery.lower().replace("-", " ")},
    )
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    tok = r.json()
    fresh = tok["recovery_code"]
    assert fresh != recovery and tok["access_token"]
    [used_notice] = [m for m in api.mailer.sent if m.subject == "Your ASLMS recovery code was used"]
    assert recovery not in used_notice.text and fresh not in used_notice.text
    with api.world.Session() as s:
        row = s.scalar(sa.select(UserSession).order_by(UserSession.started_at.desc()).limit(1))
        assert row.signed_in_with == "recovery_code"
    used = [c for c in rows(api, UserRecoveryCode, OFF) if c.end_reason == "used"]
    assert len(used) == 1
    # the old code is refused afterwards
    step2 = start(api, OFF, PW).json()
    r = api.post(
        "/auth/recovery/verify", json={"challenge_id": step2["challenge_id"], "recovery_code": recovery}
    )
    assert r.status_code == 401 and r.json()["detail"]["code"] == "otp_invalid"
    # in the recovery session the app is replaced without a current code
    state = api.get("/me/authenticator", headers=auth(tok)).json()
    assert state["can_replace_without_code"] is True
    setup = api.post("/me/authenticator/setup", headers=auth(tok))
    assert setup.status_code == 200
    new_secret = app_secret(setup.json())
    done = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": setup.json()["setup_id"], "code": app_code(new_secret)},
    )
    assert done.status_code == 200
    ended = [a for a in rows(api, UserAuthenticator, OFF) if a.end_reason == "replaced"]
    assert len(ended) == 1 and ended[0].secret_ciphertext is None
    # a session opened with the app code needs a current code to replace
    app_tok = sign_in_with_app(api, OFF, PW, new_secret)
    r = api.post("/me/authenticator/setup", headers=auth(app_tok))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_enrolled"
    # a new recovery code for a current app code
    unspend_step(api, OFF)
    r = api.post(
        "/me/authenticator/recovery-code", headers=auth(app_tok), json={"code": app_code(new_secret)}
    )
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert audit(api, OFF, "auth.recovery_code_issued")[-1]["reason"] == "requested"
    # an e-mail challenge takes no recovery code
    other = start(api, USERS["edu_off2"][0], PW).json()
    r = api.post(
        "/auth/recovery/verify", json={"challenge_id": other["challenge_id"], "recovery_code": fresh}
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "no_recovery_code"


# ------------------------------------------------------------------------------------------------ switching off


@pytest.mark.parametrize("email", [OFF, ROOT])
def test_switching_off_with_a_current_code(api, email):
    tok, secret, recovery = enrol(api, email)
    for proof in (PW, recovery):
        r = api.post("/me/authenticator/remove", headers=auth(tok), json={"code": proof})
        assert r.status_code == 422  # only a six-digit app code is taken
    r = api.post("/me/authenticator/remove", headers=auth(tok), json={"code": wrong(secret)})
    assert r.status_code == 401 and len(audit(api, email, "auth.otp_failed")) == 1
    unspend_step(api, email)
    r = api.post("/me/authenticator/remove", headers=auth(tok), json={"code": app_code(secret)})
    assert r.status_code == 204
    assert [m.subject for m in api.mailer.sent][-1] == "Authenticator app switched off for ASLMS"
    assert api.get("/me", headers=auth(tok)).status_code == 200  # the session is kept
    assert all(c.ended_at is not None for c in rows(api, UserRecoveryCode, email))
    assert start(api, email, PW).json()["method"] == "email"
    r = api.post("/me/authenticator/remove", headers=auth(tok), json={"code": app_code(secret)})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_enrolled"


# ------------------------------------------------------------------------------------------------ password reset


def _reset_code(api, email: str) -> tuple[str, str]:
    r = api.post("/auth/password-reset/request", json={"email": email})
    assert r.status_code == 202
    return r.json()["challenge_id"], last_code(api, email)


def test_password_reset_without_the_app_is_unchanged(api):
    cid, code = _reset_code(api, USERS["edu_off2"][0])
    r = api.post(
        "/auth/password-reset/confirm", json={"challenge_id": cid, "code": code, "new_password": NEW_PW}
    )
    assert r.status_code == 204


def test_password_reset_with_the_app_needs_its_code(api, clock):
    _, secret, recovery = enrol(api)
    clock.move(minutes=3)
    cid, code = _reset_code(api, OFF)
    body = {"challenge_id": cid, "code": code, "new_password": NEW_PW}
    r = api.post("/auth/password-reset/confirm", json=body)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "authenticator_code_required"
    assert audit(api, OFF, "auth.otp_failed") == []  # nothing counted, the code still usable
    r = api.post("/auth/password-reset/confirm", json={**body, "authenticator_code": wrong(secret)})
    assert r.status_code == 401
    [failed] = audit(api, OFF, "auth.otp_failed")
    assert (failed["purpose"], failed["method"]) == ("password_reset", "totp")
    r = api.post("/auth/password-reset/confirm", json={**body, "authenticator_code": recovery})
    assert r.status_code == 422  # a recovery code is never taken
    unspend_step(api, OFF)
    r = api.post("/auth/password-reset/confirm", json={**body, "authenticator_code": app_code(secret)})
    assert r.status_code == 204
    assert sign_in_with_app(api, OFF, NEW_PW, secret)["next_step"] == "ready"


def test_an_app_code_alone_never_resets(api):
    _, secret, _ = enrol(api)
    cid, _ = _reset_code(api, OFF)
    unspend_step(api, OFF)
    r = api.post(
        "/auth/password-reset/confirm",
        json={
            "challenge_id": cid,
            "code": app_code(secret),
            "new_password": NEW_PW,
            "authenticator_code": app_code(secret),
        },
    )
    assert r.status_code == 401


# ------------------------------------------------------------------------------------------------ sweep, key


def test_the_session_sweep_ends_stale_setups(api, clock):
    tok = sign_in(api, OFF, PW)
    api.post("/me/authenticator/setup", headers=auth(tok))
    clock.move(minutes=16)
    with api.world.Session() as s:
        sessions.sweep(s, api.app.state.settings, otp.utcnow())
        s.commit()
    [row] = rows(api, UserAuthenticator, OFF)
    assert (
        row.state == AuthenticatorState.ENDED
        and row.end_reason == "abandoned"
        and row.secret_ciphertext is None
    )


def test_a_missing_key_answers_503(world):
    api = make(world, aslms_totp_key=None)
    try:
        tok = sign_in(api, OFF, PW)
        assert api.get("/me/authenticator", headers=auth(tok)).json()["available"] is False
        r = api.post("/me/authenticator/setup", headers=auth(tok))
        assert r.status_code == 503 and r.json()["detail"]["code"] == "authenticator_unavailable"
        assert rows(api, UserAuthenticator, OFF) == []
    finally:
        api.__exit__(None, None, None)


# ------------------------------------------------------------------------------------------------ no secret anywhere


def test_no_secret_code_or_recovery_code_in_audit_logs_or_mail(api, caplog):
    caplog.set_level(logging.DEBUG)
    tok, secret, recovery = enrol(api)
    seen = {base64.b32encode(secret).decode().rstrip("="), recovery, recovery.replace("-", "")}
    unspend_step(api, OFF)
    step = start(api, OFF, PW).json()
    code = app_code(secret)
    seen.add(code)
    assert (
        api.post("/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": code}).status_code
        == 200
    )
    step = start(api, OFF, PW).json()
    r = api.post(
        "/auth/recovery/verify", json={"challenge_id": step["challenge_id"], "recovery_code": recovery}
    )
    fresh = r.json()["recovery_code"]
    seen |= {fresh, fresh.replace("-", "")}
    rtok = r.json()
    setup = api.post("/me/authenticator/setup", headers=auth(rtok)).json()
    secret2 = app_secret(setup)
    seen.add(base64.b32encode(secret2).decode().rstrip("="))
    code2 = app_code(secret2)
    seen.add(code2)
    done = api.post(
        "/me/authenticator/confirm", headers=auth(rtok), json={"setup_id": setup["setup_id"], "code": code2}
    )
    seen.add(done.json()["recovery_code"])
    clock_code = app_code(secret2, 1)
    seen.add(clock_code)
    assert (
        api.post("/me/authenticator/remove", headers=auth(rtok), json={"code": clock_code}).status_code == 204
    )
    with api.world.Session() as s:
        texts = [str(r) for r in s.execute(sa.text("SELECT before::text, after::text FROM audit_log")).all()]
        for a in s.scalars(sa.select(UserAuthenticator)).all():
            assert a.secret_ciphertext is None or secret not in bytes(a.secret_ciphertext)
            if a.state == AuthenticatorState.ENDED:
                assert a.secret_ciphertext is None and a.secret_nonce is None
            assert "***" in repr(a) or base64.b32encode(secret).decode() not in repr(a)
    texts += [r.getMessage() for r in caplog.records]
    texts += [f"{m.subject} {m.text}" for m in api.mailer.sent]
    blob = "\n".join(texts)
    for value in seen:
        if value.isdigit():  # a code: as a word, not inside an id or a time
            assert not re.search(rf"(?<![\w:.-]){value}(?![\w:.-])", blob), value
        else:
            assert value not in blob, value
