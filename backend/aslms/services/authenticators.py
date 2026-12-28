"""A login's authenticator app (design `totp-authenticator`, decisions 6 and 9 to 18): set-up and confirmation, the
code check with its window and replay rule, the one recovery code, replacing the app, switching it off, the reset by
the Super Administrator (ticket or command line), the sweep of abandoned set-ups and the notice e-mails.

- Every accepted code moves `last_used_step` under the login's `users` row lock, then the authenticator row lock, so
  each code is used once.
- Wrong codes of a signed-in step (replace, remove, a new recovery code) write `auth.otp_failed` and count toward the
  sign-in lock; wrong set-up codes write `auth.authenticator_setup_failed` and do not (decision 6). Failures are
  raised after their writes are flushed; the router returns them, so they commit.
- Nothing here logs, audits or mails a secret, a code or a recovery code; the secret leaves the server once, in the
  set-up answer, and the recovery code once, in the answer that issues it."""

from __future__ import annotations

import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session
from uuid6 import uuid7

from aslms.core.config import Settings
from aslms.domain.auth_methods import (
    AuthenticatorEndReason,
    AuthenticatorState,
    RecoveryCodeEndReason,
    UserAuthenticator,
    UserRecoveryCode,
)
from aslms.domain.org import SignInProof, User, UserSession
from aslms.domain.reference import SecondFactor
from aslms.services import otp, second_factor, totp
from aslms.services.audit import Actor, write_audit
from aslms.services.mailer import Mailer, MailError, mask_address
from aslms.services.otp import OtpError
from aslms.services.second_factor import CheckResult

log = logging.getLogger(__name__)

RECOVERY_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: 5 bits a character
RECOVERY_LENGTH = 20  # 100 bits
RECOVERY_GROUP = 5
_RECOVERY_READS = {"I": "1", "L": "1", "O": "0"}
_hasher = PasswordHasher()  # argon2id, as the passwords; independent of the TOTP key (decision 11)
REPLAYED_MESSAGE = "This code was already used; wait for the next one."
WRONG_MESSAGE = "the code is wrong"


class AuthenticatorError(OtpError):
    """A refused authenticator step (HTTP status and code for the router)."""


class NotEnrolled(AuthenticatorError):
    http_status = 409
    code = "not_enrolled"


class AlreadyEnrolled(AuthenticatorError):
    http_status = 409
    code = "already_enrolled"


class MethodDisabled(AuthenticatorError):
    http_status = 409
    code = "method_disabled"


class SetupExpired(AuthenticatorError):
    http_status = 410
    code = "setup_expired"


class TooManySetups(AuthenticatorError):
    http_status = 429
    code = "too_many_setups"


class NoRecoveryCode(AuthenticatorError):
    http_status = 409
    code = "no_recovery_code"


class CodeInvalid(AuthenticatorError):
    """A wrong or replayed app code (401 `otp_invalid`), the same code as a wrong sign-in code."""

    http_status = 401
    code = "otp_invalid"


# ------------------------------------------------------------------------------------------------ recovery codes


def new_recovery_code() -> str:
    """20 characters of Crockford base32 from the operating system's random source (100 bits)."""
    return "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_LENGTH))


def format_recovery(code: str) -> str:
    """`XXXXX-XXXXX-XXXXX-XXXXX`."""
    return "-".join(code[i : i + RECOVERY_GROUP] for i in range(0, len(code), RECOVERY_GROUP))


def normalise_recovery(raw: str | None) -> str | None:
    """Case, dashes and spaces ignored; I and L read as 1, O as 0. None when it cannot be a recovery code."""
    text = "".join(ch for ch in str(raw or "").upper() if ch not in "- \t\r\n")
    text = "".join(_RECOVERY_READS.get(ch, ch) for ch in text)
    if len(text) != RECOVERY_LENGTH or any(ch not in RECOVERY_ALPHABET for ch in text):
        return None
    return text


def hash_recovery(code: str) -> str:
    return _hasher.hash(code)


def recovery_matches(code_hash: str, raw: str | None) -> bool:
    code = normalise_recovery(raw)
    if code is None:
        return False
    try:
        return _hasher.verify(code_hash, code)
    except (VerifyMismatchError, VerificationError):
        return False
    except Exception:  # noqa: BLE001 - a malformed hash never verifies
        return False


# ------------------------------------------------------------------------------------------------ reading


def active(session: Session, user: User, *, lock: bool = False) -> UserAuthenticator | None:
    stmt = select(UserAuthenticator).where(
        UserAuthenticator.user_id == user.id, UserAuthenticator.state == AuthenticatorState.ACTIVE
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return session.scalar(stmt)


def pending(session: Session, user: User, *, lock: bool = False) -> UserAuthenticator | None:
    stmt = select(UserAuthenticator).where(
        UserAuthenticator.user_id == user.id, UserAuthenticator.state == AuthenticatorState.PENDING
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return session.scalar(stmt)


def live_recovery(session: Session, user: User, *, lock: bool = False) -> UserRecoveryCode | None:
    stmt = select(UserRecoveryCode).where(
        UserRecoveryCode.user_id == user.id, UserRecoveryCode.ended_at.is_(None)
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return session.scalar(stmt)


def available(session: Session, settings: Settings) -> bool:
    """A person may set the app up now: the method is on for new set-ups and the key is usable."""
    return second_factor.can_set_up(session, SecondFactor.TOTP) and totp.available(settings)


def state(
    session: Session, user: User, settings: Settings, session_row: UserSession | None = None
) -> dict[str, Any]:
    """`GET /me/authenticator`: never the secret."""
    row = active(session, user)
    pend = pending(session, user) if row is None else None
    by_recovery = (
        session_row is not None
        and session_row.signed_in_with is not None
        and SignInProof(session_row.signed_in_with) == SignInProof.RECOVERY_CODE
    )
    return {
        "available": available(session, settings),
        "state": "active" if row is not None else ("pending" if pend is not None else "none"),
        "confirmed_at": row.confirmed_at if row is not None else None,
        "last_used_at": row.last_used_at if row is not None else None,
        "has_recovery_code": row is not None and live_recovery(session, user) is not None,
        "can_replace_without_code": row is not None and by_recovery,
    }


def admin_summary(session: Session, user: User) -> dict[str, Any]:
    """The authenticator line of `GET /admin/users/{id}` (never the secret)."""
    from aslms.domain.reference import TicketKind
    from aslms.domain.tickets import AdminTicket, TicketStatus

    row = active(session, user)
    ticket = session.scalar(
        select(AdminTicket.ref_no).where(
            AdminTicket.kind == TicketKind.AUTHENTICATOR_RESET,
            AdminTicket.status == TicketStatus.OPEN,
            AdminTicket.target_user_id == user.id,
        )
    )
    return {
        "enabled": row is not None,
        "confirmed_at": row.confirmed_at if row is not None else None,
        "last_used_at": row.last_used_at if row is not None else None,
        "open_reset_ticket": ticket,
    }


# ------------------------------------------------------------------------------------------------ the code check


def check_code(
    session: Session, user: User, code: str | None, settings: Settings, *, now: datetime | None = None
) -> CheckResult:
    """Decision 9: a code of the login's active authenticator for t-1, t or t+1, above `last_used_step`; on success
    `last_used_step` and `last_used_at` move (under the `users` row lock, then the authenticator row lock). Never
    raises on a wrong code; `reason` is `invalid`, `replayed` or `not_enrolled`. 503 when the key is unusable."""
    now = now or otp.utcnow()
    otp.lock_user(session, user.id)
    row = active(session, user, lock=True)
    if row is None:
        return CheckResult(False, "not_enrolled")
    secret = totp.decrypt(row, settings)
    step = totp.match(secret, code, now, row.last_used_step)
    if step is None:
        replayed = totp.match(secret, code, now, None) is not None
        return CheckResult(False, "replayed" if replayed else "invalid")
    row.last_used_step = step
    row.last_used_at = now
    session.flush()
    return CheckResult(True, step=step, drift=totp.drift(step, now))


def _message(reason: str | None) -> str:
    return REPLAYED_MESSAGE if reason == "replayed" else WRONG_MESSAGE


def require_code(
    session: Session, actor: Actor, user: User, code: str | None, purpose: str, settings: Settings
) -> CheckResult:
    """A current app code for a signed-in step (replace, remove, a new recovery code): 429 `locked` while locked;
    409 `not_enrolled` without an app; a wrong or replayed code writes `auth.otp_failed` `{purpose, method}`,
    counted toward the lock, then 401 `otp_invalid`."""
    from aslms.services import auth

    otp.lock_user(session, user.id)
    auth._refuse_if_locked(session, user, settings)
    result = check_code(session, user, code, settings)
    if result.ok:
        return result
    if result.reason == "not_enrolled":
        raise NotEnrolled("the authenticator app is not switched on for this login")
    auth.failed_as(
        session,
        user,
        actor,
        "auth.otp_failed",
        {"purpose": purpose, "method": SecondFactor.TOTP.value},
        settings,
    )
    raise CodeInvalid(_message(result.reason))


# ------------------------------------------------------------------------------------------------ ending rows


def _end(row: UserAuthenticator, reason: AuthenticatorEndReason, now: datetime, by: uuid.UUID | None) -> None:
    row.state = AuthenticatorState.ENDED
    row.secret_ciphertext = None
    row.secret_nonce = None
    row.key_fingerprint = None
    row.ended_at = now
    row.end_reason = reason
    row.updated_by = by


def _end_recovery(
    session: Session, user: User, reason: RecoveryCodeEndReason, now: datetime
) -> UserRecoveryCode | None:
    live = live_recovery(session, user, lock=True)
    if live is not None:
        live.ended_at = now
        live.end_reason = reason
        session.flush()
    return live


def _issue_recovery(session: Session, user: User, row: UserAuthenticator) -> str:
    """A new recovery code for the login (the live one must be ended first); returned once, formatted."""
    code = new_recovery_code()
    session.add(UserRecoveryCode(user_id=user.id, authenticator_id=row.id, code_hash=hash_recovery(code)))
    session.flush()
    return format_recovery(code)


def end_abandoned(session: Session, now: datetime | None = None) -> int:
    """Pending set-ups past `setup_expires_at` end `abandoned` with their secret wiped (the 5-minute session sweep;
    no audit row: the setup row is its own record)."""
    now = now or otp.utcnow()
    result = session.execute(
        update(UserAuthenticator)
        .where(
            UserAuthenticator.state == AuthenticatorState.PENDING,
            UserAuthenticator.setup_expires_at <= now,
        )
        .values(
            state=AuthenticatorState.ENDED,
            secret_ciphertext=None,
            secret_nonce=None,
            key_fingerprint=None,
            ended_at=now,
            end_reason=AuthenticatorEndReason.ABANDONED,
        )
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


# ------------------------------------------------------------------------------------------------ set-up


@dataclass
class SetupStart:
    setup_id: uuid.UUID
    otpauth_uri: str
    key_text: str
    qr_data_uri: str
    issuer: str
    account: str
    expires_in: int
    attempts: int

    def __repr__(self) -> str:  # never the secret
        return f"<SetupStart {self.setup_id}>"


def _setups_wait(session: Session, user: User, settings: Settings, now: datetime) -> int:
    since = now - timedelta(hours=1)
    rows = session.scalars(
        select(UserAuthenticator.created_at)
        .where(UserAuthenticator.user_id == user.id, UserAuthenticator.created_at > since)
        .order_by(UserAuthenticator.created_at.desc())
    ).all()
    cap = settings.auth_totp_setups_per_hour
    if len(rows) < cap:
        return 0
    oldest = rows[cap - 1]
    return max(1, int((oldest + timedelta(hours=1) - now).total_seconds() + 0.999))


def start_setup(
    session: Session,
    actor: Actor,
    user: User,
    settings: Settings,
    *,
    current_code: str | None = None,
    session_row: UserSession | None = None,
) -> SetupStart:
    """Decisions 6 and 12: a `pending` authenticator with a new 160-bit secret, encrypted; the URI, the key text and
    the QR code returned once. With an active app (a replacement) it needs a current app code or a session opened by
    a recovery code (409 `already_enrolled` otherwise). A new set-up ends an older pending one (`abandoned`). At most
    `AUTH_TOTP_SETUPS_PER_HOUR` an hour (429 `too_many_setups`)."""
    now = otp.utcnow()
    otp.lock_user(session, user.id)
    current = active(session, user, lock=True)
    if current is None and not second_factor.can_set_up(session, SecondFactor.TOTP):
        raise MethodDisabled("the authenticator app cannot be switched on just now")
    totp.current_key(settings)  # 503 before anything is written
    wait = _setups_wait(session, user, settings, now)
    if wait:
        raise TooManySetups("too many set-ups in the last hour; try again later", retry_after=wait)
    if current is not None:
        by_recovery = (
            session_row is not None
            and session_row.user_id == user.id
            and session_row.signed_in_with is not None
            and SignInProof(session_row.signed_in_with) == SignInProof.RECOVERY_CODE
        )
        if not by_recovery:
            if not (current_code or "").strip():
                raise AlreadyEnrolled(
                    "the authenticator app is already switched on; give a code from it to replace it"
                )
            require_code(session, actor, user, current_code, "replace", settings)
    old = pending(session, user, lock=True)
    if old is not None:
        _end(old, AuthenticatorEndReason.ABANDONED, now, actor.user_id)
        session.flush()
    secret = totp.new_secret()
    row_id = uuid7()
    ciphertext, nonce, fp = totp.encrypt(secret, row_id, settings)
    row = UserAuthenticator(
        id=row_id,
        user_id=user.id,
        state=AuthenticatorState.PENDING,
        secret_ciphertext=ciphertext,
        secret_nonce=nonce,
        key_fingerprint=fp,
        setup_expires_at=now + timedelta(minutes=settings.auth_totp_setup_minutes),
        setup_attempts=0,
        created_at=now,
        created_by=actor.user_id,
        updated_by=actor.user_id,
    )
    session.add(row)
    session.flush()
    write_audit(
        session,
        actor,
        "auth.authenticator_setup_started",
        "user",
        user.id,
        after={"authenticator_id": str(row.id), "replacing": current is not None},
    )
    issuer = settings.auth_totp_issuer
    link = totp.uri(secret, user.email, issuer)
    return SetupStart(
        setup_id=row.id,
        otpauth_uri=link,
        key_text=totp.key_text(secret),
        qr_data_uri=totp.qr_svg_data_uri(link),
        issuer=issuer,
        account=user.email,
        expires_in=settings.auth_totp_setup_minutes * 60,
        attempts=settings.auth_totp_setup_attempts,
    )


def confirm_setup(
    session: Session,
    actor: Actor,
    user: User,
    setup_id: uuid.UUID | str,
    code: str | None,
    settings: Settings,
    mailer: Mailer | None,
    *,
    session_row: UserSession | None = None,
) -> tuple[str, UserAuthenticator]:
    """Decision 6: a first code activates the app (window and replay), ends an older active one as `replaced`,
    issues the recovery code (returned once), spends every live e-mailed sign-in code of the login and mails a
    notice. A wrong code writes `auth.authenticator_setup_failed` (not counted toward the lock); after
    `AUTH_TOTP_SETUP_ATTEMPTS` wrong codes, or past its time, the set-up answers 410 `setup_expired`."""
    from aslms.services import auth, users

    now = otp.utcnow()
    otp.lock_user(session, user.id)
    try:
        sid = uuid.UUID(str(setup_id))
    except (TypeError, ValueError):
        raise SetupExpired("this set-up has ended; start again") from None
    row = session.get(UserAuthenticator, sid, with_for_update=True, populate_existing=True)
    if row is None or row.user_id != user.id or AuthenticatorState(row.state) != AuthenticatorState.PENDING:
        raise SetupExpired("this set-up has ended; start again")
    if row.setup_expires_at <= now:
        _end(row, AuthenticatorEndReason.ABANDONED, now, actor.user_id)
        session.flush()
        raise SetupExpired("this set-up has ended; start again")
    secret = totp.decrypt(row, settings)
    step = totp.match(secret, code, now, None)
    if step is None:
        row.setup_attempts = (row.setup_attempts or 0) + 1
        left = max(0, settings.auth_totp_setup_attempts - row.setup_attempts)
        if left == 0:
            _end(row, AuthenticatorEndReason.ABANDONED, now, actor.user_id)
        session.flush()
        write_audit(
            session,
            actor,
            "auth.authenticator_setup_failed",
            "user",
            user.id,
            after={"authenticator_id": str(row.id), "attempts": int(row.setup_attempts)},
        )
        raise CodeInvalid(WRONG_MESSAGE, attempts_left=left)
    old = active(session, user, lock=True)
    if old is not None:
        _end(old, AuthenticatorEndReason.REPLACED, now, actor.user_id)
        session.flush()
    _end_recovery(session, user, RecoveryCodeEndReason.AUTHENTICATOR_ENDED, now)
    row.state = AuthenticatorState.ACTIVE
    row.confirmed_at = now
    row.last_used_step = step
    row.last_used_at = now
    row.updated_by = actor.user_id
    session.flush()
    recovery = _issue_recovery(session, user, row)
    users.end_codes(session, user, now, purposes=auth.SIGN_IN_PURPOSES)
    proof = (
        SignInProof(session_row.signed_in_with).value
        if session_row is not None and session_row.signed_in_with is not None
        else None
    )
    write_audit(
        session,
        actor,
        "auth.authenticator_enrolled",
        "user",
        user.id,
        after={"authenticator_id": str(row.id), "replaced": old is not None, "signed_in_with": proof},
    )
    write_audit(
        session,
        actor,
        "auth.recovery_code_issued",
        "user",
        user.id,
        after={"authenticator_id": str(row.id), "reason": "enrolment"},
    )
    if old is None:
        _notice(
            mailer,
            user,
            settings,
            "Authenticator app switched on for ASLMS",
            "The authenticator app was switched on for your ASLMS login. From your next sign-in, ASLMS asks for "
            "the code from the app instead of an e-mailed code.",
        )
    else:
        _notice(
            mailer,
            user,
            settings,
            "Authenticator app replaced for ASLMS",
            "A new authenticator app was set up for your ASLMS login; the codes of the previous app no longer work.",
        )
    return recovery, row


# ------------------------------------------------------------------------------------------------ recovery code


def new_recovery_code_for(
    session: Session, actor: Actor, user: User, code: str | None, settings: Settings
) -> str:
    """Decision 11: a current app code issues a new recovery code and ends the old one (`replaced`)."""
    require_code(session, actor, user, code, "recovery_code", settings)
    now = otp.utcnow()
    row = active(session, user, lock=True)
    _end_recovery(session, user, RecoveryCodeEndReason.REPLACED, now)
    recovery = _issue_recovery(session, user, row)
    write_audit(
        session,
        actor,
        "auth.recovery_code_issued",
        "user",
        user.id,
        after={"authenticator_id": str(row.id), "reason": "requested"},
    )
    return recovery


def use_recovery_code(
    session: Session, actor: Actor, user: User, raw: str | None, settings: Settings, mailer: Mailer | None
) -> str | None:
    """Decision 11: a right recovery code is spent (`used`) and a new one issued (returned once), audited
    `auth.recovery_code_used` and `auth.recovery_code_issued`, with a notice of use that carries no code. None for
    a wrong code (the caller counts it)."""
    now = otp.utcnow()
    otp.lock_user(session, user.id)
    row = active(session, user, lock=True)
    live = live_recovery(session, user, lock=True)
    if row is None or live is None:
        raise NoRecoveryCode("there is no recovery code for this sign-in")
    if not recovery_matches(live.code_hash, raw):
        return None
    live.ended_at = now
    live.end_reason = RecoveryCodeEndReason.USED
    session.flush()
    recovery = _issue_recovery(session, user, row)
    write_audit(
        session, actor, "auth.recovery_code_used", "user", user.id, after={"authenticator_id": str(row.id)}
    )
    write_audit(
        session,
        actor,
        "auth.recovery_code_issued",
        "user",
        user.id,
        after={"authenticator_id": str(row.id), "reason": "used"},
    )
    _notice(
        mailer,
        user,
        settings,
        "Your ASLMS recovery code was used",
        "Your recovery code was just used to sign in to ASLMS, and a new recovery code was shown on screen. If "
        "this was not you, tell your administrator at once.",
    )
    return recovery


def has_live_recovery(session: Session, user: User) -> bool:
    return active(session, user) is not None and live_recovery(session, user) is not None


# ------------------------------------------------------------------------------------------------ switching off


def remove(
    session: Session, actor: Actor, user: User, code: str | None, settings: Settings, mailer: Mailer | None
) -> UserAuthenticator:
    """Decision 13: any login, signed in, with a current app code (no password or recovery code stands in). The
    app ends `removed` with its recovery code; the next sign-in uses the e-mailed code; the session is kept."""
    require_code(session, actor, user, code, "remove", settings)
    now = otp.utcnow()
    row = active(session, user, lock=True)
    _end(row, AuthenticatorEndReason.REMOVED, now, actor.user_id)
    session.flush()
    _end_recovery(session, user, RecoveryCodeEndReason.AUTHENTICATOR_ENDED, now)
    write_audit(
        session, actor, "auth.authenticator_removed", "user", user.id, after={"authenticator_id": str(row.id)}
    )
    _notice(
        mailer,
        user,
        settings,
        "Authenticator app switched off for ASLMS",
        "The authenticator app was switched off for your ASLMS login. From your next sign-in, ASLMS e-mails you a "
        "code again. If this was not you, change your password and tell your administrator.",
    )
    return row


# ------------------------------------------------------------------------------------------------ reset


def reset(
    session: Session,
    actor: Actor,
    user: User,
    settings: Settings,
    mailer: Mailer | None,
    *,
    by: str,
    reason: str,
    ticket: Any = None,
) -> dict[str, Any]:
    """Decisions 14 and 15: the active app ends `reset_by_ticket` (with the ticket) or `reset_by_cli`, with its
    recovery code; every session of the login ends; a notice is mailed; audited `auth.authenticator_reset`. 409
    `not_enrolled` when the app is no longer active (a ticket's approval answers `ticket_stale`)."""
    from aslms.services import sessions as sessions_service
    from aslms.services import users

    if by not in ("ticket", "cli"):
        raise ValueError("by is ticket or cli")
    now = otp.utcnow()
    otp.lock_user(session, user.id)
    row = active(session, user, lock=True)
    if row is None:
        raise NotEnrolled("the authenticator app is not switched on for this login")
    end_reason = (
        AuthenticatorEndReason.RESET_BY_TICKET if by == "ticket" else AuthenticatorEndReason.RESET_BY_CLI
    )
    _end(row, end_reason, now, actor.user_id)
    if ticket is not None:
        row.ticket_id = ticket.id
    session.flush()
    _end_recovery(session, user, RecoveryCodeEndReason.AUTHENTICATOR_ENDED, now)
    open_sessions = len(sessions_service.open_rows(session, user.id))
    users.end_sessions(session, user, now)
    session.flush()
    ticket_ref = getattr(ticket, "ref_no", None)
    result = {"authenticator_id": str(row.id), "sessions_ended": open_sessions}
    write_audit(
        session,
        actor,
        "auth.authenticator_reset",
        "user",
        user.id,
        after={**result, "by": by, "ticket_ref": ticket_ref, "reason": reason},
    )
    source = f"on ticket {ticket_ref}" if ticket_ref else "from the server"
    _notice(
        mailer,
        user,
        settings,
        "Authenticator app reset for ASLMS",
        f"The authenticator app of your ASLMS login was reset by the Super Administrator {source}, and every open "
        "sign-in was ended. Sign in again with the code ASLMS e-mails you; you may then set the app up again.",
    )
    return result


def reset_requested_notice(
    mailer: Mailer | None, user: User, settings: Settings, requested_by: str, ticket_ref: str
) -> None:
    """Decision 14: the person is told when a reset of their app is requested (a guard against deception)."""
    _notice(
        mailer,
        user,
        settings,
        "A reset of your ASLMS authenticator app was requested",
        f"A reset of your authenticator app was requested by {requested_by} (ticket {ticket_ref}). If you did not "
        "ask for it, tell your administrator.",
    )


# ------------------------------------------------------------------------------------------------ notices


def _notice(mailer: Mailer | None, user: User, settings: Settings, subject: str, body: str) -> None:
    """Decision 18: a notice e-mail with the time; never a secret, a key or a code. A failure is logged with the
    masked address and never blocks."""
    if mailer is None:
        return
    when = otp.utcnow().astimezone(ZoneInfo(settings.timezone)).strftime("%d %b %Y, %H:%M IST")
    text = f"Dear {user.full_name},\n\n{body}\n\n    Time: {when}\n"
    try:
        mailer.send(user.email, subject, text)
    except MailError as exc:
        log.warning("authenticator notice to %s not sent: %s", mask_address(user.email), exc)


def counts_by_type(session: Session) -> list[tuple[str, int, int]]:
    """(user type, logins, logins with the app) for `aslms users authenticator-status`; never a secret."""
    from aslms.domain.org import UserMembership

    users_by_role = dict(
        session.execute(
            select(UserMembership.role, func.count(func.distinct(UserMembership.user_id)))
            .where(UserMembership.is_active, UserMembership.is_primary)
            .group_by(UserMembership.role)
        ).all()
    )
    app_by_role = dict(
        session.execute(
            select(UserMembership.role, func.count(func.distinct(UserMembership.user_id)))
            .join(UserAuthenticator, UserAuthenticator.user_id == UserMembership.user_id)
            .where(
                UserMembership.is_active,
                UserMembership.is_primary,
                UserAuthenticator.state == AuthenticatorState.ACTIVE,
            )
            .group_by(UserMembership.role)
        ).all()
    )
    out = []
    for role, n in sorted(users_by_role.items(), key=lambda kv: str(kv[0])):
        code = role.value if hasattr(role, "value") else str(role)
        out.append((code, int(n), int(app_by_role.get(role, 0))))
    return out


def rekey(session: Session, settings: Settings, *, apply: bool) -> dict[str, int]:
    """Decision 10: every live row (pending or active) under the current key; rows already under it are left.
    The dry run counts only. Returns `{rows, rekeyed, current}`."""
    key = totp.current_key(settings)
    fp = totp.fingerprint(key)
    rows = session.scalars(
        select(UserAuthenticator).where(UserAuthenticator.state != AuthenticatorState.ENDED).with_for_update()
    ).all()
    stale = [r for r in rows if r.key_fingerprint != fp]
    if apply:
        for r in stale:
            secret = totp.decrypt(r, settings)
            r.secret_ciphertext, r.secret_nonce, r.key_fingerprint = totp.encrypt(secret, r.id, settings)
        session.flush()
    return {"rows": len(rows), "rekeyed": len(stale) if apply else 0, "stale": len(stale)}


__all__ = [
    "AlreadyEnrolled",
    "AuthenticatorError",
    "CodeInvalid",
    "MethodDisabled",
    "NoRecoveryCode",
    "NotEnrolled",
    "SetupExpired",
    "SetupStart",
    "TooManySetups",
    "active",
    "admin_summary",
    "check_code",
    "confirm_setup",
    "end_abandoned",
    "format_recovery",
    "new_recovery_code",
    "new_recovery_code_for",
    "normalise_recovery",
    "recovery_matches",
    "rekey",
    "remove",
    "require_code",
    "reset",
    "start_setup",
    "state",
    "use_recovery_code",
]
