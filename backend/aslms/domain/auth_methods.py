"""Group 1 (continued) — the authenticator app and the sign-in method settings (design `totp-authenticator`,
migration 0053; docs/schema/schema.md, "Authenticator app")."""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from aslms.db.base import Base, CreatedByMixin, TableClass, TimestampMixin, pg_enum, uuid_fk, uuid_pk


class AuthenticatorState(enum.StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    ENDED = "ended"


class AuthenticatorEndReason(enum.StrEnum):
    ABANDONED = "abandoned"
    REPLACED = "replaced"
    REMOVED = "removed"
    RESET_BY_TICKET = "reset_by_ticket"
    RESET_BY_CLI = "reset_by_cli"


class RecoveryCodeEndReason(enum.StrEnum):
    USED = "used"
    REPLACED = "replaced"
    AUTHENTICATOR_ENDED = "authenticator_ended"


class AuthSettings(TimestampMixin, CreatedByMixin, Base):
    """The optional sign-in methods people may switch on, versioned like `scoring_settings` (decision 4): a save
    inserts a new version and closes the previous one; never updated in place, never deleted. `email` is the base
    method and is never listed. An empty table means `{totp}`. Written only by `services/second_factor.py`."""

    __tablename__ = "auth_settings"
    __table_class__ = TableClass.MASTER
    __table_args__ = (
        CheckConstraint("is_current = (valid_to IS NULL)", name="current"),
        CheckConstraint("NOT ('email' = ANY(methods_enabled))", name="no_email"),
        CheckConstraint("char_length(reason) BETWEEN 3 AND 500", name="reason"),
        Index("ix_auth_settings_current", "is_current", unique=True, postgresql_where=text("is_current")),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    version: Mapped[int] = mapped_column(Integer, nullable=False, unique=True)
    methods_enabled: Mapped[list[str]] = mapped_column(
        ARRAY(String(40)), nullable=False, server_default=text("'{}'::character varying[]")
    )
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    valid_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserAuthenticator(TimestampMixin, CreatedByMixin, Base):
    """One authenticator app of a login (decisions 6 to 15): `pending` while being set up, `active` once confirmed
    (a login with an active row signs in with the app only), `ended` with a reason. The secret is AES-256-GCM under
    `ASLMS_TOTP_KEY` with associated data `aslms-totp:<id>`, wiped when the row ends. Never deleted; written only by
    `services/authenticators.py`."""

    __tablename__ = "user_authenticators"
    __table_class__ = TableClass.MASTER
    __table_args__ = (
        CheckConstraint(
            "(state = 'ended') = (secret_ciphertext IS NULL) AND (state = 'ended') = (secret_nonce IS NULL) "
            "AND (state = 'ended') = (key_fingerprint IS NULL)",
            name="secret",
        ),
        CheckConstraint(
            "(state = 'ended') = (ended_at IS NOT NULL) AND (ended_at IS NULL) = (end_reason IS NULL)",
            name="ended",
        ),
        CheckConstraint("state <> 'active' OR confirmed_at IS NOT NULL", name="active"),
        CheckConstraint("state <> 'pending' OR setup_expires_at IS NOT NULL", name="pending"),
        CheckConstraint(
            "end_reason IS DISTINCT FROM 'reset_by_ticket' OR ticket_id IS NOT NULL", name="ticket"
        ),
        CheckConstraint("algorithm = 'SHA1' AND digits = 6 AND period_seconds = 30", name="params"),
        Index(
            "ix_user_authenticators_one_active",
            "user_id",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
        Index(
            "ix_user_authenticators_one_pending",
            "user_id",
            unique=True,
            postgresql_where=text("state = 'pending'"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    state: Mapped[AuthenticatorState] = mapped_column(
        pg_enum(AuthenticatorState, "authenticator_state"), nullable=False
    )
    secret_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    secret_nonce: Mapped[bytes | None] = mapped_column(LargeBinary)
    key_fingerprint: Mapped[str | None] = mapped_column(CHAR(8))
    algorithm: Mapped[str] = mapped_column(String(10), nullable=False, server_default="SHA1")
    digits: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("6"))
    period_seconds: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("30"))
    setup_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    setup_attempts: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_step: Mapped[int | None] = mapped_column(BigInteger)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[AuthenticatorEndReason | None] = mapped_column(
        pg_enum(AuthenticatorEndReason, "authenticator_end_reason"), nullable=True
    )
    ticket_id: Mapped[uuid.UUID | None] = uuid_fk("admin_tickets.id", nullable=True)

    def __repr__(self) -> str:  # never the secret
        return f"<UserAuthenticator {self.id} user={self.user_id} state={self.state}>"


class UserRecoveryCode(TimestampMixin, Base):
    """The one live recovery code of a login with the app (decision 11): its argon2id hash only. The code itself is
    never stored, logged or audited. Never deleted; written only by `services/authenticators.py`."""

    __tablename__ = "user_recovery_codes"
    __table_class__ = TableClass.DERIVED
    __table_args__ = (
        CheckConstraint("(ended_at IS NULL) = (end_reason IS NULL)", name="ended"),
        Index(
            "ix_user_recovery_codes_live",
            "user_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
    )
    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = uuid_fk("users.id")
    authenticator_id: Mapped[uuid.UUID] = uuid_fk("user_authenticators.id")
    code_hash: Mapped[str] = mapped_column(Text, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[RecoveryCodeEndReason | None] = mapped_column(
        pg_enum(RecoveryCodeEndReason, "recovery_code_end_reason"), nullable=True
    )

    def __repr__(self) -> str:  # never the hash
        return f"<UserRecoveryCode {self.id} user={self.user_id}>"


__all__ = [
    "AuthSettings",
    "AuthenticatorEndReason",
    "AuthenticatorState",
    "RecoveryCodeEndReason",
    "UserAuthenticator",
    "UserRecoveryCode",
]
