"""Shared helpers for the general-request tests (design `general-requests`): raising as a world user, acting with the
current `expected_seq`, a login with No Office Yet, uploads with a `FakeScanner` and a temporary store, and readers of
the track, the audit rows and the alerts of a request."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from sqlalchemy.orm import Session

from aslms.core.config import Settings
from aslms.domain.alerts import Alert, Notification
from aslms.domain.events import AuditLog
from aslms.domain.general_requests import GeneralRequest, GeneralRequestStep
from aslms.domain.org import Channel, User
from aslms.domain.reference import AlertKind
from aslms.services import general_requests as gr
from aslms.services.admin_files import IncomingFile
from aslms.services.audit import Actor
from aslms.services.scanner import FakeScanner
from aslms.services.storage import LocalStore
from aslms.services.users import hash_password
from tests import samplefiles as sf

T0 = datetime(2026, 11, 2, 6, 0, tzinfo=UTC)
SETTINGS = Settings(_env_file=None)
SUBJECT = "Please add a new officer"
DESCRIPTION = "A new section officer joined the Home department and needs a sign-in."


def raise_as(s: Session, world, key: str, **kw) -> GeneralRequest:
    actor, user = world.actor(s, key)
    kw.setdefault("kind", "other")
    kw.setdefault("subject", SUBJECT)
    kw.setdefault("description", DESCRIPTION)
    return gr.raise_request(s, actor, user, **kw)


def act(s: Session, world, key: str, fn, req: GeneralRequest, **kw) -> GeneralRequest:
    """Calls a step function as the world user `key` with the request's current `expected_seq`."""
    actor, user = world.actor(s, key)
    kw.setdefault("expected_seq", gr.track_seq(s, req))
    return fn(s, actor, user, req, **kw)


def act_user(s: Session, user: User, fn, req: GeneralRequest, **kw) -> GeneralRequest:
    from aslms.services import access

    kw.setdefault("expected_seq", gr.track_seq(s, req))
    return fn(s, access.actor_for(user), user, req, **kw)


def no_office_login(s: Session, email: str = "new.person@example.org") -> User:
    u = User(email=email, password_hash=hash_password("correct-horse-battery-7"), full_name="New Person")
    s.add(u)
    s.flush()
    return u


def uploads(tmp_path: Path, *files: tuple[str, bytes], scanner: FakeScanner | None = None) -> gr.Uploads:
    return gr.Uploads(
        files=[IncomingFile(data=data, filename=name) for name, data in files],
        scanner=scanner or FakeScanner(),
        store=LocalStore(tmp_path / "store"),
        max_bytes=20 * 1024 * 1024,
    )


def pdf(text: str) -> tuple[str, bytes]:
    return (f"{text[:10].replace(' ', '_')}.pdf", sf.text_pdf([text]))


def steps(s: Session, req: GeneralRequest) -> list[str]:
    return [
        st.kind.value
        for st in s.scalars(
            sa.select(GeneralRequestStep)
            .where(GeneralRequestStep.request_id == req.id)
            .order_by(GeneralRequestStep.seq)
        )
    ]


def audit_actions(s: Session, req: GeneralRequest) -> list[str]:
    return [
        a.action
        for a in s.scalars(
            sa.select(AuditLog)
            .where(AuditLog.entity_type == "general_request", AuditLog.entity_id == req.id)
            .order_by(AuditLog.created_at, AuditLog.id)
        )
    ]


def alerts_of(s: Session, req: GeneralRequest, event: str | None = None) -> list[Alert]:
    stmt = sa.select(Alert).where(
        Alert.kind == AlertKind.GENERAL_REQUEST, Alert.data["request_id"].astext == str(req.id)
    )
    if event is not None:
        stmt = stmt.where(Alert.data["event"].astext == event)
    return list(s.scalars(stmt.order_by(Alert.created_at, Alert.id)))


def recipients(s: Session, alert: Alert) -> set:
    return set(
        s.scalars(
            sa.select(Notification.user_id).where(
                Notification.alert_id == alert.id, Notification.channel == Channel.IN_APP
            )
        )
    )


def system_actor() -> Actor:
    return Actor.system("test")


def seed_ref_tables_present(engine):
    """A context in which `aslms seed` leaves out the `ref_*` tables a database below migration 0043 does not have yet
    (`ref_general_request_kind`), and below 0053 `ref_second_factor` and the Sign-In Security version (`auth_settings`,
    design totp-authenticator), for the migration tests that run today's seed on an older schema."""
    from contextlib import ExitStack
    from unittest.mock import patch

    from aslms.services import seed as seed_module

    stack = ExitStack()
    with engine.connect() as conn:
        missing = [
            t
            for t in seed_module.REF_TABLES
            if not conn.execute(sa.text("select to_regclass(:t) is not null"), {"t": f"public.{t}"}).scalar()
        ]
    if missing:
        stack.enter_context(patch.dict(seed_module.REF_TABLES))
        for t in missing:
            del seed_module.REF_TABLES[t]
    with engine.connect() as conn:
        has_auth_settings = conn.execute(
            sa.text("select to_regclass('public.auth_settings') is not null")
        ).scalar()
    if not has_auth_settings:
        stack.enter_context(patch.object(seed_module.second_factor, "seed_default", lambda s, report: None))
    return stack
