"""Migration 0053 (design `totp-authenticator`, "Data"): `ref_second_factor` and the `authenticator_reset` ticket kind
after up, existing `otp_codes` rows read as `email`; down refused while an authenticator row exists; down on empty
tables, then up again."""

from __future__ import annotations

import pytest
import sqlalchemy as sa
from alembic import command

from tests.db.conftest import alembic_config, head_revision, wipe, wipe_if_migrated

pytestmark = pytest.mark.migration_cycle


def _exists(conn, table: str) -> bool:
    return conn.execute(sa.text("SELECT to_regclass(:t)"), {"t": table}).scalar() is not None


def test_migration_0053_up_refused_down_up(db_url, engine):
    cfg = alembic_config(db_url)
    wipe_if_migrated(db_url)
    try:
        command.downgrade(cfg, "0052")
        with engine.connect() as conn:
            assert not _exists(conn, "user_authenticators") and not _exists(conn, "ref_second_factor")
        # a login with an e-mailed code from before the upgrade
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users (id, email, password_hash, full_name) "
                    "VALUES ('01900000-0000-7000-8000-000000000053', 'm53@example.org', 'x', 'M 53')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO otp_codes (id, user_id, purpose, code_hash, expires_at) VALUES "
                    "('01900000-0000-7000-8000-0000000000c3', '01900000-0000-7000-8000-000000000053', 'login', "
                    "'h', now() + interval '10 minutes')"
                )
            )
        command.upgrade(cfg, "0053")
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT code, label, sort_order FROM ref_second_factor ORDER BY 3")
            ).all()
            assert [tuple(r) for r in rows] == [
                ("email", "E-mail Code", 10),
                ("totp", "Authenticator App", 20),
            ]
            kind = conn.execute(
                sa.text("SELECT label FROM ref_ticket_kind WHERE code = 'authenticator_reset'")
            ).scalar()
            assert kind == "Authenticator App Reset"
            assert conn.execute(sa.text("SELECT method FROM otp_codes")).scalar() == "email"
            assert conn.execute(sa.text("SELECT count(*) FROM auth_settings")).scalar() == 0
        # refused while an authenticator row exists
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO user_authenticators (user_id, state, secret_ciphertext, secret_nonce, "
                    "key_fingerprint, setup_expires_at) VALUES ('01900000-0000-7000-8000-000000000053', 'pending', "
                    "'\\x00'::bytea, '\\x000000000000000000000000'::bytea, 'abcdef01', now())"
                )
            )
        with pytest.raises(RuntimeError, match="cannot downgrade 0053"):
            command.downgrade(cfg, "0052")
        with engine.begin() as conn:
            wipe(conn)
        command.downgrade(cfg, "0052")
        with engine.connect() as conn:
            assert not _exists(conn, "auth_settings") and not _exists(conn, "user_recovery_codes")
            assert (
                conn.execute(
                    sa.text("SELECT count(*) FROM pg_type WHERE typname = 'authenticator_state'")
                ).scalar()
                == 0
            )
        command.upgrade(cfg, "0053")
    finally:
        command.upgrade(cfg, "head")
        wipe_if_migrated(db_url)
    with engine.connect() as conn:
        assert conn.execute(sa.text("SELECT version_num FROM alembic_version")).scalar() == head_revision()
