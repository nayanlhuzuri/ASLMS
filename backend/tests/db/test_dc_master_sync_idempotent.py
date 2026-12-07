"""Applying the District Court masters twice changes nothing (design `manual-case-entry`, round 2: idempotence)."""

from __future__ import annotations

import sqlalchemy as sa

from aslms.domain.courts import Court, District, NapixFamily
from aslms.services import masters
from tests.db.conftest import sample
from tests.db.test_dc_master_sync import KAMRUP_METRO, MAJULI, _places


def _snapshot(s):
    courts = s.execute(
        sa.select(Court.id, Court.est_code, Court.ref_code, Court.is_active, Court.district_id)
        .where(Court.napix_family == NapixFamily.DC)
        .order_by(Court.est_code)
    ).all()
    dists = s.execute(
        sa.select(District.id, District.name, District.dc_dist_code).order_by(District.name)
    ).all()
    return [tuple(r) for r in courts], [tuple(r) for r in dists]


def test_dc_master_sync_twice_changes_nothing(clean_db):
    with clean_db() as s:
        rep = masters.MasterReport()
        _places(s, rep)
        masters.sync_dc_court_complexes(s, sample(KAMRUP_METRO), 322, "Kamrup Metro", rep)
        masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep)
        first = _snapshot(s)
        assert first[0]
        rep2 = masters.MasterReport()
        _places(s, rep2)
        masters.sync_dc_court_complexes(s, sample(KAMRUP_METRO), 322, "Kamrup Metro", rep2)
        masters.sync_dc_court_complexes(s, sample(MAJULI), 706, "Majuli", rep2)
        assert _snapshot(s) == first
        s.rollback()
