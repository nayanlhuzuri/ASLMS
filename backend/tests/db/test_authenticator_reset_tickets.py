"""Design `totp-authenticator`, decisions 14 and 15: an Authenticator App Reset is a ticket the Super Administrator
decides (or applies at once), raised by a holder of `users.reset_password` in scope or by the person from a session;
the Super Administrator's own app is reset only from the command line; no other path ends another login's app. The
CLI's status and rekey commands."""

from __future__ import annotations

import ast
import base64
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from aslms.api.main import create_app
from aslms.cli.main import app as cli_app
from aslms.core.config import Settings
from aslms.domain.alerts import Alert
from aslms.domain.auth_methods import AuthenticatorState, UserAuthenticator
from aslms.domain.org import User
from aslms.domain.reference import AlertKind
from aslms.domain.tickets import AdminTicket, TicketStatus
from aslms.services import totp
from aslms.services.mailer import RecordingMailer
from tests.db.auth_support import app_code, app_secret, sign_in, start, unspend_step
from tests.db.world import PW, USERS

JWT = "test-secret-of-at-least-thirty-two-characters"
KEY = base64.urlsafe_b64encode(b"r" * 32).decode()
OFF = USERS["edu_off1"][0]
REASON = "phone lost while on tour"
BACKEND = Path(__file__).resolve().parents[2]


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


def url(ref: str) -> str:
    """A ticket reference as the path takes it (slashes as dashes)."""
    return ref.replace("/", "-")


def auth(tok: dict) -> dict:
    return {"Authorization": f"Bearer {tok['access_token']}"}


def as_(api, key: str) -> dict:
    return auth(sign_in(api, USERS[key][0], PW))


def enrol(api, key: str) -> tuple[dict, bytes]:
    tok = sign_in(api, USERS[key][0], PW)
    setup = api.post("/me/authenticator/setup", headers=auth(tok)).json()
    secret = app_secret(setup)
    r = api.post(
        "/me/authenticator/confirm",
        headers=auth(tok),
        json={"setup_id": setup["setup_id"], "code": app_code(secret)},
    )
    assert r.status_code == 200, r.text
    return tok, secret


def uid(api, key: str):
    with api.world.Session() as s:
        return str(s.scalar(sa.select(User.id).where(User.email == USERS[key][0])))


def test_a_department_admin_raises_and_the_super_admin_approves(api):
    tok, secret = enrol(api, "edu_off1")
    admin = as_(api, "edu_admin")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=admin,
        json={"user_id": uid(api, "edu_off1"), "reason": REASON},
    )
    assert r.status_code == 202, r.text
    t = r.json()
    assert t["kind"] == "authenticator_reset" and t["status"] == "open" and t["can_attach"] is False
    assert t["target"]["user_name"] == "Edu Off1" and t["payload"]["reason"] == REASON
    assert api.mailer.sent[-1].to == OFF and t["ref_no"] in api.mailer.sent[-1].text
    with api.world.Session() as s:
        alert = s.scalar(sa.select(Alert).where(Alert.kind == AlertKind.ADMIN_TICKET))
        assert alert is not None and alert.data["ticket_ref"] == t["ref_no"]
    # a second open ticket
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=admin,
        json={"user_id": uid(api, "edu_off1"), "reason": REASON},
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ticket_open"
    root = as_(api, "root")
    r = api.post(f"/admin/tickets/{url(t['ref_no'])}/approve", headers=root, json={})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "bad_field"
    r = api.post(
        f"/admin/tickets/{url(t['ref_no'])}/approve", headers=root, json={"remark": "checked by phone"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "approved" and r.json()["result"]["sessions_ended"] >= 1
    assert api.get("/me", headers=auth(tok)).status_code == 401  # every session of the login ended
    with api.world.Session() as s:
        row = s.scalars(sa.select(UserAuthenticator)).one()
        assert row.state == AuthenticatorState.ENDED and row.end_reason == "reset_by_ticket"
        assert row.ticket_id is not None and row.secret_ciphertext is None
        after = s.execute(
            sa.text("SELECT after FROM audit_log WHERE action = 'auth.authenticator_reset'")
        ).scalar()
        assert after["by"] == "ticket" and after["ticket_ref"] == t["ref_no"]
    assert [m.subject for m in api.mailer.sent if m.to == OFF][-1].startswith("Authenticator app reset")
    assert start(api, OFF, PW).json()["method"] == "email"


def test_scope_and_refusals(api):
    enrol(api, "edu_off1")
    enrol(api, "edu_head")
    enrol(api, "root")
    health = as_(api, "health_admin")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=health,
        json={"user_id": uid(api, "edu_off1"), "reason": REASON},
    )
    assert r.status_code == 404
    edu = as_(api, "edu_admin")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=edu,
        json={"user_id": uid(api, "edu_head"), "reason": REASON},
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_delegable"
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=edu,
        json={"user_id": uid(api, "root"), "reason": REASON},
    )
    assert r.status_code in (403, 404)
    root_tok = sign_in_root_with_app(api)
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=root_tok,
        json={"user_id": uid(api, "root"), "reason": REASON},
    )
    assert r.status_code == 403 and r.json()["detail"]["code"] == "super_admin_cli_only"
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=edu,
        json={"user_id": uid(api, "edu_off2"), "reason": REASON},
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_enrolled"
    off = as_(api, "edu_off2")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=off,
        json={"user_id": uid(api, "edu_off1"), "reason": REASON},
    )
    assert r.status_code == 403  # no users.reset_password


def sign_in_root_with_app(api) -> dict:
    """The root's app was set up in this test: its secret is not kept, so a direct session is taken instead."""
    # the test reads the secret through the service with the test key
    with api.world.Session() as s:
        root = s.scalar(sa.select(User).where(User.email == USERS["root"][0]))
        row = s.scalars(
            sa.select(UserAuthenticator).where(
                UserAuthenticator.user_id == root.id, UserAuthenticator.state == AuthenticatorState.ACTIVE
            )
        ).one()
        secret = bytes(totp.decrypt(row, api.app.state.settings))
    unspend_step(api, USERS["root"][0])
    step = start(api, USERS["root"][0], PW).json()
    v = api.post("/auth/otp/verify", json={"challenge_id": step["challenge_id"], "code": app_code(secret)})
    assert v.status_code == 200, v.text
    return auth(v.json())


def test_approval_after_the_person_switched_off_is_stale(api):
    tok, secret = enrol(api, "edu_off1")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=as_(api, "edu_admin"),
        json={"user_id": uid(api, "edu_off1"), "reason": REASON},
    )
    ref = r.json()["ref_no"]
    unspend_step(api, OFF)
    assert (
        api.post("/me/authenticator/remove", headers=auth(tok), json={"code": app_code(secret)}).status_code
        == 204
    )
    r = api.post(
        f"/admin/tickets/{url(ref)}/approve", headers=as_(api, "root"), json={"remark": "checked by phone"}
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ticket_stale"
    with api.world.Session() as s:
        t = s.scalar(sa.select(AdminTicket).where(AdminTicket.ref_no == ref))
        assert t.status == TicketStatus.OPEN
        assert (
            s.execute(
                sa.text("SELECT count(*) FROM audit_log WHERE action = 'ticket.approve_refused'")
            ).scalar()
            == 1
        )


def test_the_super_admin_resets_a_department_admin_at_once(api):
    tok, _ = enrol(api, "edu_admin")
    r = api.post(
        "/admin/tickets/authenticator-reset",
        headers=as_(api, "root"),
        json={"user_id": uid(api, "edu_admin"), "reason": REASON},
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "approved" and r.json()["result"]["sessions_ended"] >= 1
    assert api.get("/me", headers=auth(tok)).status_code == 401
    with api.world.Session() as s:
        acts = list(
            s.scalars(
                sa.text(
                    "SELECT action FROM audit_log WHERE action IN ('ticket.opened', 'ticket.approved', "
                    "'auth.authenticator_reset') ORDER BY created_at, id"
                )
            )
        )
        assert sorted(acts) == ["auth.authenticator_reset", "ticket.approved", "ticket.opened"]


def test_the_person_raises_from_a_session_and_sees_the_ticket(api):
    tok, _ = enrol(api, "edu_off1")
    r = api.post("/me/authenticator/reset-request", headers=auth(tok), json={"reason": REASON})
    assert r.status_code == 202, r.text
    ref = r.json()["ref_no"]
    assert r.json()["can_withdraw"] is True
    assert api.get(f"/admin/tickets/{url(ref)}", headers=auth(tok)).status_code == 200
    listed = api.get("/admin/tickets", headers=auth(tok)).json()
    assert [i["ref_no"] for i in listed["items"]] == [ref]
    other = as_(api, "edu_off2")
    assert api.get(f"/admin/tickets/{url(ref)}", headers=other).status_code == 404
    assert api.get("/admin/tickets", headers=other).json()["items"] == []
    r = api.post(f"/admin/tickets/{url(ref)}/withdraw", headers=auth(tok), json={})
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"


def test_user_details_show_the_authenticator(api):
    enrol(api, "edu_off1")
    r = api.get(f"/admin/users/{uid(api, 'edu_off1')}", headers=as_(api, "edu_admin"))
    assert r.status_code == 200
    a = r.json()["authenticator"]
    assert a["enabled"] is True and a["confirmed_at"] and a["open_reset_ticket"] is None
    assert "secret" not in r.text and "key_text" not in r.text


def test_only_the_ticket_or_the_cli_ends_another_logins_app():
    """A scan of the package: `authenticators.reset` is called only by the ticket kind and the CLI command; no
    router reaches it, and `/me/authenticator/remove` acts on the caller's own login."""
    callers = []
    for path in (BACKEND / "aslms").rglob("*.py"):
        tree = ast.parse(path.read_text("utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "reset"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "authenticators"
            ):
                callers.append(path.relative_to(BACKEND).as_posix())
    assert sorted(callers) == ["aslms/cli/users.py", "aslms/services/tickets.py", "aslms/services/tickets.py"]
    routers = (BACKEND / "aslms" / "api" / "routers").rglob("*.py")
    for path in routers:
        text = path.read_text("utf-8")
        assert "authenticators.reset(" not in text and "authenticators._end(" not in text, path


# ------------------------------------------------------------------------------------------------ CLI


def test_cli_reset_status_and_rekey(api, monkeypatch):
    enrol(api, "root")
    enrol(api, "edu_off1")
    settings = api.app.state.settings
    monkeypatch.setattr("aslms.core.config.get_settings", lambda: settings)
    monkeypatch.setattr("aslms.cli.ops.get_settings", lambda: settings)
    monkeypatch.setattr("aslms.cli.users._mailer", lambda s: api.mailer)
    monkeypatch.setattr("aslms.cli.users.session_scope", _scope(api))
    monkeypatch.setattr("aslms.db.session.session_scope", _scope(api))
    runner = CliRunner()
    r = runner.invoke(cli_app, ["users", "authenticator-status"])
    assert r.exit_code == 0, r.output
    assert "2 of" in r.output
    r = runner.invoke(cli_app, ["users", "authenticator-status", "--email", OFF])
    assert r.exit_code == 0 and "app on" in r.output
    r = runner.invoke(cli_app, ["users", "reset-authenticator", "--email", OFF, "--reason", REASON])
    assert r.exit_code != 0 and "Authenticator App Reset ticket" in r.output
    # rekey: the rows are under KEY; a new key with KEY as the previous one
    new_key = base64.urlsafe_b64encode(b"n" * 32).decode()
    rotated = settings.model_copy(
        update={"aslms_totp_key": _secret(new_key), "aslms_totp_key_previous": _secret(KEY)}
    )
    monkeypatch.setattr("aslms.cli.ops.get_settings", lambda: rotated)
    r = runner.invoke(cli_app, ["ops", "totp-rekey"])
    assert r.exit_code == 0 and "2 of 2" in r.output
    with api.world.Session() as s:
        assert {a.key_fingerprint for a in s.scalars(sa.select(UserAuthenticator))} == {
            totp.fingerprint(totp.parse_key(KEY))
        }
    r = runner.invoke(cli_app, ["ops", "totp-rekey", "--apply"])
    assert r.exit_code == 0 and "re-encrypted 2 of 2" in r.output
    with api.world.Session() as s:
        rows = list(s.scalars(sa.select(UserAuthenticator)))
        assert {a.key_fingerprint for a in rows} == {totp.fingerprint(totp.parse_key(new_key))}
        for a in rows:
            assert len(totp.decrypt(a, rotated)) == 20  # still opens under the new key
        assert s.execute(
            sa.text("SELECT after FROM audit_log WHERE action = 'auth.totp_rekeyed'")
        ).scalar() == {"rows": 2}
    monkeypatch.setattr("aslms.core.config.get_settings", lambda: rotated)
    r = runner.invoke(
        cli_app, ["users", "reset-authenticator", "--email", USERS["root"][0], "--reason", REASON]
    )
    assert r.exit_code == 0, r.output
    with api.world.Session() as s:
        after = s.execute(
            sa.text("SELECT after FROM audit_log WHERE action = 'auth.authenticator_reset'")
        ).scalar()
        assert after["by"] == "cli" and after["ticket_ref"] is None
    assert KEY not in r.output and new_key not in r.output


def _secret(value: str):
    from pydantic import SecretStr

    return SecretStr(value)


def _scope(api):
    from contextlib import contextmanager

    @contextmanager
    def scope(*_a, **_k):
        s = api.world.Session()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    return scope
