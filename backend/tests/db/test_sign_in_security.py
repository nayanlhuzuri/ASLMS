"""Design `totp-authenticator`, decisions 2 to 4: Sign-In Security, the Super Administrator's reserved setting of which
optional methods people may switch on, kept as audited versions; `method_for` follows the login's active app whatever
the setting; the catalogue's counts."""

from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from aslms.api.main import create_app
from aslms.core.config import Settings
from aslms.domain.auth_methods import AuthenticatorState, AuthSettings, UserAuthenticator
from aslms.domain.org import PermissionEffect
from aslms.domain.reference import Permission, Role, SecondFactor
from aslms.services import access, second_factor
from aslms.services.access import ReservedFunction
from aslms.services.mailer import RecordingMailer
from tests.db.auth_support import sign_in
from tests.db.world import PW, USERS

JWT = "test-secret-of-at-least-thirty-two-characters"
KEY = base64.urlsafe_b64encode(b"s" * 32).decode()


@pytest.fixture()
def api(world):
    app = create_app(Settings(_env_file=None, aslms_jwt_secret=JWT, aslms_totp_key=KEY), world.Session)
    app.state.mailer = RecordingMailer()
    client = TestClient(app)
    client.__enter__()
    client.world = world
    yield client
    client.__exit__(None, None, None)


def as_(api, key: str) -> dict:
    return {"Authorization": f"Bearer {sign_in(api, USERS[key][0], PW)['access_token']}"}


def test_only_the_super_admin_reads_and_changes_the_methods(api):
    root = as_(api, "root")
    r = api.get("/admin/sign-in-security", headers=root)
    assert r.status_code == 200
    body = r.json()
    assert body["current"]["version"] == 1 and body["current"]["methods_enabled"] == ["totp"]
    by_code = {m["code"]: m for m in body["methods"]}
    assert by_code["email"] == {
        "code": "email",
        "label": "E-mail Code",
        "available": True,
        "enabled": True,
        "always_on": True,
        "needs": None,
        "logins_using": len(USERS),
    }
    assert by_code["totp"]["enabled"] is True and by_code["totp"]["logins_using"] == 0
    assert by_code["sms"]["available"] is False and by_code["sms"]["enabled"] is False
    assert len(by_code["sms"]["needs"]) == 3
    for key in ("edu_admin", "oversight", "edu_auditor"):
        assert api.get("/admin/sign-in-security", headers=as_(api, key)).status_code == 403
        r = api.put(
            "/admin/sign-in-security",
            headers=as_(api, key),
            json={"methods_enabled": [], "reason": "not mine"},
        )
        assert r.status_code == 403


def test_saves_are_versions_audited_and_checked(api):
    root = as_(api, "root")
    for methods, code in (
        (["sms"], "method_not_available"),
        (["email"], "bad_field"),
        (["fax"], "bad_field"),
    ):
        r = api.put(
            "/admin/sign-in-security", headers=root, json={"methods_enabled": methods, "reason": "trying"}
        )
        assert r.status_code == 422 and r.json()["detail"]["code"] == code, methods
    r = api.put("/admin/sign-in-security", headers=root, json={"methods_enabled": [], "reason": "ab"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_field"
    r = api.put(
        "/admin/sign-in-security", headers=root, json={"methods_enabled": ["totp"], "reason": "same again"}
    )
    assert r.status_code == 200 and r.json()["current"]["version"] == 1  # the same list writes nothing
    r = api.put(
        "/admin/sign-in-security", headers=root, json={"methods_enabled": [], "reason": "pause new set-ups"}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["current"]["version"] == 2 and body["current"]["methods_enabled"] == []
    assert body["current"]["reason"] == "pause new set-ups" and body["current"]["changed_by"] == "Root"
    assert [h["version"] for h in body["history"]] == [2, 1] and body["history"][1]["valid_to"] is not None
    with api.world.Session() as s:
        rows = list(s.scalars(sa.select(AuthSettings).order_by(AuthSettings.version)))
        assert [(r.version, r.is_current) for r in rows] == [(1, False), (2, True)]
        audits = s.execute(
            sa.text("SELECT before, after FROM audit_log WHERE action = 'auth.settings_changed'")
        ).all()
        assert len(audits) == 1
        assert audits[0].before["methods_enabled"] == ["totp"] and audits[0].after["methods_enabled"] == []


def test_the_function_is_reserved(world):
    with world.Session() as s:
        assert Permission.ADMIN_SIGN_IN_SECURITY in access.RESERVED_FUNCTIONS
        assert access.has(s, world.user(s, "root"), Permission.ADMIN_SIGN_IN_SECURITY)
        for key in ("oversight", "edu_admin", "central_op", "edu_auditor", "edu_head"):
            assert not access.has(s, world.user(s, key), Permission.ADMIN_SIGN_IN_SECURITY), key
        actor, root = world.actor(s, "root")
        with pytest.raises(ReservedFunction):
            access.set_override(
                s,
                actor,
                root,
                world.membership(s, "edu_admin"),
                Permission.ADMIN_SIGN_IN_SECURITY,
                PermissionEffect.GRANT,
            )
        with pytest.raises(ReservedFunction):
            access.set_matrix(s, actor, root, Role.DEPT_ADMIN, Permission.ADMIN_SIGN_IN_SECURITY, True)
        s.rollback()


def test_an_empty_table_means_totp(world):
    with world.Session() as s:
        s.execute(sa.delete(AuthSettings))
        current = second_factor.current_settings(s)
        assert (current["version"], current["methods_enabled"]) == (0, ["totp"])
        assert second_factor.can_set_up(s, SecondFactor.TOTP) and not second_factor.can_set_up(s, "email")
        actor, root = world.actor(s, "root")
        after, changed = second_factor.save_settings(s, actor, root, [], "first saved version")
        assert changed and after["version"] == 1
        s.rollback()


def test_method_for_follows_the_active_app(world):
    with world.Session() as s:
        user = world.user(s, "edu_off1")
        assert second_factor.method_for(s, user) == SecondFactor.EMAIL
        row = UserAuthenticator(
            id=uuid.uuid4(),
            user_id=user.id,
            state=AuthenticatorState.ACTIVE,
            secret_ciphertext=b"x" * 36,
            secret_nonce=b"n" * 12,
            key_fingerprint="abcdef01",
            confirmed_at=datetime.now(UTC),
        )
        s.add(row)
        s.flush()
        assert second_factor.method_for(s, user) == SecondFactor.TOTP
        actor, root = world.actor(s, "root")
        second_factor.save_settings(s, actor, root, [], "pause new set-ups")
        assert second_factor.method_for(s, user) == SecondFactor.TOTP  # switching off stops new set-ups only
        assert not second_factor.can_set_up(s, SecondFactor.TOTP)
        totp_row = next(m for m in second_factor.catalogue(s) if m["code"] == "totp")
        assert totp_row["enabled"] is False and totp_row["logins_using"] == 1
        s.rollback()
