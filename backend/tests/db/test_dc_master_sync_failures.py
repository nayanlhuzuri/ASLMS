"""`aslms masters sync --dc` when calls fail (design `manual-case-entry`, round 2, row 294 review): a court-complex
call answered 628 and a case-type master the gateway cannot serve are named, counted and skipped, the run goes on to
every other district and establishment, nothing held is changed for the failed ones, and every attempt's
`napix_call_log` row is written in a session of its own, also when the master writes are rolled back. No live call."""

from __future__ import annotations

import asyncio

import httpx
import pytest
import sqlalchemy as sa

from aslms.core.errors import NapixAuthError
from aslms.domain.courts import CaseType, Court, NapixFamily
from aslms.domain.ops import NapixCallLog
from aslms.integration.napix.dc import NapixDistrictCourt
from aslms.services import masters
from aslms.services.napix_store import NapixRecorder
from tests.db.conftest import sample
from tests.db.test_dc_master_sync import MAJULI

TWO_DISTRICTS = {
    "district": {
        "district1": {"dist_code": 322, "dist_name": "Kamrup Metro"},
        "district2": {"dist_code": 706, "dist_name": "Majuli"},
    }
}


def _failing_router(gw, *, auth: bool = False):
    def handle(path, q, request):
        plain = gw.crypto.decrypt(q["request_str"])
        if path == "dc-state-api/state":
            return gw.envelope(sample("dc/dc_state_2026-11-03.json"))
        if path == "dc-district-api/district":
            return gw.envelope(TWO_DISTRICTS)
        if path == "dc-court-complex-api/courtComplex":
            if "dist_code=322" in plain:
                return gw.encrypted_status(628)  # no data for Kamrup Metro: skipped
            return gw.envelope(sample(MAJULI))
        if path == "dc-casetype-master-api/casetypeMaster":
            if "ASMJ02" in plain:
                if auth:
                    return gw.encrypted_status(626)
                return httpx.Response(503, text="upstream down")  # the gateway cannot serve: skipped
            return gw.envelope(sample("dc/dc_casetype_ASJR06_2026-12-06.json"))
        return gw.encrypted_status(628)

    return handle


def _calls(clean_db) -> list[NapixCallLog]:
    with clean_db() as s:
        return s.scalars(sa.select(NapixCallLog).order_by(NapixCallLog.called_at)).all()


def test_failed_calls_skipped_and_logged(clean_db, napix):
    gw, client, _ = napix
    gw.responses = [_failing_router(gw)] * 100
    rec = NapixRecorder(session_factory=clean_db)
    client.on_call = rec.on_call

    async def go():
        async with client:
            with clean_db() as s:

                def commit():
                    rec.flush(s)
                    s.commit()

                rep = await masters.sync_dc_masters(s, NapixDistrictCourt(client, "18"), commit=commit)
                s.commit()
                return rep

    rep = asyncio.run(go())
    assert rep.failed == 2
    assert any(e.startswith("district 322 court complexes: NapixNotFound") for e in rep.errors)
    assert any(e.startswith("establishment ASMJ02 case types: NapixUnavailable") for e in rep.errors)
    with clean_db() as s:
        courts = {
            c.est_code: c for c in s.scalars(sa.select(Court).where(Court.napix_family == NapixFamily.DC))
        }
        assert sorted(courts) == [
            "ASJR06",
            "ASMJ01",
            "ASMJ02",
            "ASMJ03",
            "ASMJ04",
        ]  # Majuli (listed second) read after Kamrup Metro failed

        def types(est):
            return s.scalar(
                sa.select(sa.func.count()).select_from(CaseType).where(CaseType.court_id == courts[est].id)
            )

        assert types("ASMJ02") == 0 and all(types(e) > 0 for e in ("ASJR06", "ASMJ01", "ASMJ03", "ASMJ04"))
    rows = _calls(clean_db)
    assert len(rows) == len(gw.seen)  # every attempt has its row, the failed ones included
    failed = [r for r in rows if not r.ok]
    assert {r.error_family for r in failed} >= {"NapixNotFound", "NapixUnavailable"}
    assert rec.pending == []


def test_call_rows_survive_a_rolled_back_run(clean_db, napix):
    """An auth error stops the run (every later call would fail the same way); the master writes are rolled back
    but the call rows, written apart, stay, the failed one included."""
    gw, client, _ = napix
    gw.responses = [_failing_router(gw, auth=True)] * 100
    rec = NapixRecorder(session_factory=clean_db)
    client.on_call = rec.on_call

    async def go():
        async with client:
            with clean_db() as s:
                try:
                    await masters.sync_dc_masters(
                        s, NapixDistrictCourt(client, "18"), commit=lambda: rec.flush(s)
                    )
                finally:
                    s.rollback()
                    rec.flush(s)

    with pytest.raises(NapixAuthError):
        asyncio.run(go())
    with clean_db() as s:
        assert (
            s.scalar(
                sa.select(sa.func.count()).select_from(Court).where(Court.napix_family == NapixFamily.DC)
            )
            == 0
        )
    rows = _calls(clean_db)
    assert len(rows) == len(gw.seen) and any(not r.ok and r.error_family == "NapixAuthError" for r in rows)
