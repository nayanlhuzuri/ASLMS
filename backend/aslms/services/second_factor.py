"""The second step of sign-in as a method layer (design `totp-authenticator`, decisions 2 to 4).

- `METHODS` holds one handler per built method, keyed by code, in the pattern of the ticket `KINDS`: `email` (today's
  e-mailed code, the base method) and `totp` (the authenticator app, optional). A third method is one handler plus
  one reference row, with no change to sign-in, reset or enrolment.
- `PLANNED` names the methods that are provisions only: `sms`, with no handler and no reference row; the setting
  refuses it with 422 `method_not_available`.
- `method_for(session, user)` is the one question sign-in, password reset and the profile ask: `totp` while the login
  has an active authenticator, otherwise `email`.
- `auth_settings` (versioned) holds the optional methods people may switch on; an empty table means `{totp}`.
  Switching a method off stops new set-ups only. Written only here, by the Super Administrator
  (`admin.sign_in_security`, reserved), audited `auth.settings_changed`."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aslms.core.config import Settings
from aslms.domain.auth_methods import AuthenticatorState, AuthSettings, UserAuthenticator
from aslms.domain.org import OtpCode, OtpPurpose, User
from aslms.domain.reference import Permission, RefSecondFactor, SecondFactor
from aslms.services import access, otp
from aslms.services.audit import Actor, write_audit
from aslms.services.mailer import Mailer

DEFAULT_METHODS: tuple[str, ...] = (SecondFactor.TOTP.value,)
DEFAULT_REASON = "Owner's decision of 30 Oct 2026"
REASON_MIN, REASON_MAX = 3, 500


class SignInSecurityError(ValueError):
    """A refused setting (422): `method_not_available` for a planned method, `bad_field` otherwise."""

    http_status = 422

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CheckResult:
    """The outcome of a code check. `reason` is `invalid`, `replayed`, `expired`, `spent` or `unknown` when not ok;
    `step` and `drift` are set for an accepted authenticator code."""

    ok: bool
    reason: str | None = None
    attempts_left: int = 0
    step: int | None = None
    drift: int | None = None


@dataclass(frozen=True)
class Planned:
    label: str
    needs: list[str] = field(default_factory=list)


class EmailMethod:
    """Today's 6-digit code e-mailed to the login's address (design `otp-and-profile`): the base method."""

    code = SecondFactor.EMAIL
    label = "E-mail Code"
    sends_code = True
    optional = False

    @staticmethod
    def start(
        session: Session, user: User, purpose: OtpPurpose, mailer: Mailer, settings: Settings
    ) -> OtpCode:
        return otp.issue(session, user, purpose, mailer, settings)

    @staticmethod
    def check(session: Session, user: User, challenge: OtpCode, code: str, settings: Settings) -> CheckResult:
        result = otp.verify(session, challenge.id, code, (OtpPurpose(challenge.purpose),), settings)
        return CheckResult(result.ok, result.reason, result.attempts_left)


class TotpMethod:
    """The authenticator app (decisions 5 and 9): the challenge sends nothing; the code is checked against the
    login's active authenticator, within the challenge's validity and tries."""

    code = SecondFactor.TOTP
    label = "Authenticator App"
    sends_code = False
    optional = True

    @staticmethod
    def start(
        session: Session, user: User, purpose: OtpPurpose, mailer: Mailer, settings: Settings
    ) -> OtpCode:
        del mailer
        return otp.issue_challenge(session, user, purpose, SecondFactor.TOTP, settings)

    @staticmethod
    def check(session: Session, user: User, challenge: OtpCode, code: str, settings: Settings) -> CheckResult:
        from aslms.services import authenticators

        now = otp.utcnow()
        otp.lock_user(session, user.id)
        row = otp.lock_code(session, challenge.id)
        if row.consumed_at is not None:
            return CheckResult(False, "spent")
        if row.expires_at <= now:
            return CheckResult(False, "expired")
        result = authenticators.check_code(session, user, code, settings, now=now)
        if result.ok:
            row.consumed_at = now
            session.flush()
            return CheckResult(
                True, None, settings.otp_max_attempts - row.attempts, result.step, result.drift
            )
        row.attempts = (row.attempts or 0) + 1
        if row.attempts >= settings.otp_max_attempts:
            row.consumed_at = now
        session.flush()
        return CheckResult(False, result.reason, max(0, settings.otp_max_attempts - row.attempts))


METHODS: dict[SecondFactor, type[EmailMethod] | type[TotpMethod]] = {
    SecondFactor.EMAIL: EmailMethod,
    SecondFactor.TOTP: TotpMethod,
}
SMS_NEEDS = [
    "an SMS gateway connection (row 27)",
    "verified mobile numbers (row 34)",
    "DLT registration of the sender and message templates",
]
SMS_SENTENCE = (
    "Needs an SMS gateway connection (row 27), verified mobile numbers (row 34) and DLT registration of the "
    "sender and message templates."
)
PLANNED: dict[str, Planned] = {"sms": Planned(label="Text Message (SMS)", needs=SMS_NEEDS)}


def handler(method: SecondFactor | str) -> type[EmailMethod] | type[TotpMethod]:
    return METHODS[SecondFactor(method)]


def optional_codes() -> list[str]:
    return [m.value for m, h in METHODS.items() if h.optional]


# ------------------------------------------------------------------------------------------------ the question


def active_authenticator(session: Session, user: User | uuid.UUID) -> UserAuthenticator | None:
    uid = user if isinstance(user, uuid.UUID) else user.id
    return session.scalar(
        select(UserAuthenticator).where(
            UserAuthenticator.user_id == uid, UserAuthenticator.state == AuthenticatorState.ACTIVE
        )
    )


def method_for(session: Session, user: User) -> SecondFactor:
    """Decision 2: `totp` while the login has an active authenticator, otherwise `email`."""
    return SecondFactor.TOTP if active_authenticator(session, user) is not None else SecondFactor.EMAIL


# ------------------------------------------------------------------------------------------------ the setting


def current_row(session: Session, *, lock: bool = False) -> AuthSettings | None:
    stmt = select(AuthSettings).where(AuthSettings.is_current.is_(True))
    if lock:
        stmt = stmt.with_for_update()
    return session.scalar(stmt)


def _summary(row: AuthSettings | None, session: Session | None = None) -> dict[str, Any]:
    if row is None:
        return {
            "version": 0,
            "methods_enabled": list(DEFAULT_METHODS),
            "reason": DEFAULT_REASON,
            "changed_by": None,
            "valid_from": None,
        }
    changed_by = None
    if session is not None and row.created_by is not None:
        who = session.get(User, row.created_by)
        changed_by = who.full_name if who is not None else None
    return {
        "version": row.version,
        "methods_enabled": sorted(row.methods_enabled or []),
        "reason": row.reason,
        "changed_by": changed_by,
        "valid_from": row.valid_from,
    }


def current_settings(session: Session) -> dict[str, Any]:
    """The current version; the default (`{totp}`, version 0) on an empty table."""
    return _summary(current_row(session), session)


def can_set_up(session: Session, method: SecondFactor | str) -> bool:
    """Whether a person may switch the method on now (decision 4): it is built, optional and enabled."""
    try:
        m = SecondFactor(method)
    except ValueError:
        return False
    h = METHODS.get(m)
    return bool(h and h.optional and m.value in current_settings(session)["methods_enabled"])


def validate(session: Session, methods: list[str] | None, reason: str | None) -> tuple[list[str], str]:
    """Decisions 3 and 4: only built optional methods with a reference row; `sms` 422 `method_not_available`;
    `email` (the base method) or an unknown code 422 `bad_field`; a reason of 3 to 500 characters."""
    codes: list[str] = []
    for raw in methods or []:
        code = str(raw or "").strip().lower()
        if code in PLANNED:
            raise SignInSecurityError(
                "method_not_available", f"{PLANNED[code].label} is not available: {SMS_SENTENCE}"
            )
        if code == SecondFactor.EMAIL.value:
            raise SignInSecurityError("bad_field", "the e-mailed code is always on and is not listed")
        if code not in optional_codes() or session.get(RefSecondFactor, code) is None:
            raise SignInSecurityError("bad_field", f"unknown sign-in method {code!r}")
        if code not in codes:
            codes.append(code)
    text = (reason or "").strip()
    if not REASON_MIN <= len(text) <= REASON_MAX:
        raise SignInSecurityError(
            "bad_field", f"a reason of {REASON_MIN} to {REASON_MAX} characters is required"
        )
    return sorted(codes), text


def _insert(session: Session, version: int, methods: list[str], reason: str, user_id) -> AuthSettings:
    row = AuthSettings(
        version=version,
        methods_enabled=list(methods),
        reason=reason,
        is_current=True,
        created_by=user_id,
        updated_by=user_id,
    )
    session.add(row)
    session.flush()
    return row


def save_settings(
    session: Session, actor: Actor, user: User, methods: list[str] | None, reason: str | None
) -> tuple[dict[str, Any], bool]:
    """A new version closing the previous one, audited `auth.settings_changed` (before and after). The current
    settings and whether anything changed: an identical list writes nothing (as `scoring_settings`)."""
    access.require(session, user, Permission.ADMIN_SIGN_IN_SECURITY)
    codes, text = validate(session, methods, reason)
    row = current_row(session, lock=True)
    before = _summary(row, session)
    if codes == before["methods_enabled"]:
        return before, False
    if row is not None:
        row.is_current = False
        row.valid_to = datetime.now(UTC)
        row.updated_by = actor.user_id
        session.flush()
    new = _insert(session, before["version"] + 1, codes, text, actor.user_id)
    after = _summary(new, session)
    keep = ("version", "methods_enabled", "reason")
    write_audit(
        session,
        actor,
        "auth.settings_changed",
        "auth_settings",
        new.id,
        before={k: before[k] for k in keep},
        after={k: after[k] for k in keep},
    )
    return after, True


def history(session: Session, limit: int = 50) -> list[dict[str, Any]]:
    rows = session.scalars(select(AuthSettings).order_by(AuthSettings.version.desc()).limit(limit)).all()
    return [{**_summary(r, session), "valid_to": r.valid_to} for r in rows]


def logins_using_app(session: Session) -> int:
    return int(
        session.scalar(
            select(func.count())
            .select_from(UserAuthenticator)
            .where(UserAuthenticator.state == AuthenticatorState.ACTIVE)
        )
        or 0
    )


def catalogue(session: Session) -> list[dict[str, Any]]:
    """Each method with `available` (built), `enabled` (people may switch it on, or always on), `always_on`,
    `needs` (a planned method's requirements) and `logins_using` (logins signing in with it now)."""
    enabled = set(current_settings(session)["methods_enabled"])
    app = logins_using_app(session)
    active_logins = int(session.scalar(select(func.count()).select_from(User).where(User.is_active)) or 0)
    labels = {r.code: r.label for r in session.scalars(select(RefSecondFactor)).all()}
    out: list[dict[str, Any]] = []
    for m, h in METHODS.items():
        if m == SecondFactor.EMAIL:
            using = max(0, active_logins - app)
        elif m == SecondFactor.TOTP:
            using = app
        else:  # pragma: no cover - a third method counts its own logins
            using = 0
        out.append(
            {
                "code": m.value,
                "label": labels.get(m.value, h.label),
                "available": True,
                "enabled": (not h.optional) or m.value in enabled,
                "always_on": not h.optional,
                "needs": None,
                "logins_using": using,
            }
        )
    for code, planned in PLANNED.items():
        out.append(
            {
                "code": code,
                "label": planned.label,
                "available": False,
                "enabled": False,
                "always_on": False,
                "needs": list(planned.needs),
                "logins_using": 0,
            }
        )
    return out


def seed_default(session: Session, report) -> None:
    """Version 1 (`{totp}`, the owner's decision) when the table is empty (`aslms seed`)."""
    if session.scalar(select(func.count()).select_from(AuthSettings)):
        return
    _insert(session, 1, list(DEFAULT_METHODS), DEFAULT_REASON, None)
    report.add("auth_settings")


__all__ = [
    "METHODS",
    "PLANNED",
    "CheckResult",
    "EmailMethod",
    "Planned",
    "SignInSecurityError",
    "TotpMethod",
    "active_authenticator",
    "can_set_up",
    "catalogue",
    "current_settings",
    "handler",
    "history",
    "method_for",
    "save_settings",
    "seed_default",
]
