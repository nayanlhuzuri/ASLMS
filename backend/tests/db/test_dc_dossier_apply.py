"""The District Court case record (design `manual-case-entry`, round 2, row 294 `courts-and-forums`, "Tests",
`test_dc_dossier_apply_from_samples`): both live CNR samples through the existing apply (the paths of addendum §F.2,
`case_processes`, the `hide_*` flags, the advocate codes and bar numbers, `0` and blank read as absent, the state and
district by their District Court codes only), Current Status from the batch sample and Show Business (§F.3). The case
number of a District Court case is on its establishment code. No call: the samples are applied directly."""

from __future__ import annotations

import sqlalchemy as sa

from aslms.domain.cases import CaseAdvocate, CaseHearing, CaseProcess, CaseStatus, FirstSeenSource
from aslms.domain.courts import Advocate, CaseType, Court, MasterKind
from aslms.integration.napix.hc import rows_of
from aslms.services import masters
from aslms.services.cases import apply_dossier, apply_show_business, apply_status, get_or_create_case
from tests.db.conftest import sample

CNR_2023 = "ASKM010024792023"
CNR_2019 = "ASKM010028022019"


def _court(s) -> Court:
    rep = masters.MasterReport()
    state = masters.assam(s)
    masters.sync_dc_state_master(s, rows_of(sample("dc/dc_state_2026-11-03.json")), state, rep)
    masters.sync_dc_district_master(s, rows_of(sample("dc/dc_district_2026-11-03.json")), state, rep)
    masters.sync_dc_court_complexes(
        s, sample("dc/dc_court_complex_kamrup_metro_2026-11-03.json"), 322, "Kamrup Metro", rep
    )
    court = s.scalar(sa.select(Court).where(Court.est_code == "ASKM01"))
    masters.sync_case_type_master(
        s,
        rows_of(sample("dc/dc_casetype_ASKM01_2026-12-06.json")),
        court,
        rep,
        master=MasterKind.DC_CASE_TYPE,
    )
    return court


def _case(s, court, cnr):
    case, created = get_or_create_case(s, court, cnr=cnr, case_no=None, source=FirstSeenSource.SEARCH)
    assert created
    return case


def test_dc_dossier_apply_from_samples(clean_db):
    with clean_db() as s:
        court = _court(s)
        case = _case(s, court, CNR_2023)
        assert case.ref_no.startswith("ASLMS/ASKM01/CASE/")  # the court part is the establishment code
        data = sample(f"dc/dc_cnr_{CNR_2023}_2026-11-03.json")
        rep = apply_dossier(s, case, data)
        assert case.court_id == court.id and not case.is_provisional
        assert case.ci_cri == 2 and case.court_no == "1"
        assert (case.hide_pet_name, case.hide_res_name, case.hide_party_names) == (False, False, False)
        assert case.goshwara_no is None and case.reason_for_rej is None  # '0' and null read as absent
        assert case.court_est_name == "Dist Judge and Addl Dist Judges"
        assert case.state_id == masters.assam(s).id
        assert case.district_id is None  # 322 matches no district by name: never guessed
        assert case.status == CaseStatus.PENDING and case.case_no_text
        pet = s.scalars(
            sa.select(CaseAdvocate).where(
                CaseAdvocate.case_id == case.id, CaseAdvocate.name_as_listed == "Zenifer Rashul"
            )
        ).one()
        assert (pet.court_adv_code, pet.bar_reg_no) == ("1114", "AS-270-2014")
        adv = s.get(Advocate, pet.advocate_id)
        assert adv.bar_reg_no == "AS-270-2014" and adv.name == "Zenifer Rashul"
        procs = s.scalars(
            sa.select(CaseProcess).where(CaseProcess.case_id == case.id).order_by(CaseProcess.process_id)
        ).all()
        assert [p.process_id for p in procs] == ["PASKM010024792023_1_1", "PASKM010024792023_1_2"]
        assert (
            procs[0].process_title.startswith("Summons to appear")
            and procs[0].raw["process_date"] == "2023-09-29"
        )
        assert rep.counts["case_processes"] == 2
        again = apply_dossier(s, case, data)  # applied twice: nothing added
        assert "case_processes" not in again.counts
        assert s.scalar(sa.select(sa.func.count()).select_from(Advocate)) == 1

        old = _case(s, court, CNR_2019)
        apply_dossier(s, old, sample(f"dc/dc_cnr_{CNR_2019}_2026-11-03.json"))
        title_appeal = s.scalar(
            sa.select(CaseType).where(CaseType.court_id == court.id, CaseType.case_type_code == 46)
        )
        assert title_appeal is not None and old.case_type_id == title_appeal.id
        main = s.scalars(
            sa.select(CaseAdvocate).where(
                CaseAdvocate.case_id == old.id, CaseAdvocate.name_as_listed == "R K Bhuyan"
            )
        ).one()
        assert main.court_adv_code is None and main.bar_reg_no is None and main.advocate_id is None
        assert (
            s.scalar(sa.select(sa.func.count()).select_from(CaseProcess).where(CaseProcess.case_id == old.id))
            == 0
        )
        s.rollback()


def test_dc_current_status_batch_and_show_business(clean_db):
    with clean_db() as s:
        court = _court(s)
        case = _case(s, court, CNR_2019)
        apply_dossier(s, case, sample(f"dc/dc_cnr_{CNR_2019}_2026-11-03.json"))
        block = sample("dc/dc_current_status_batch_2026-12-06.json")["cases2"]
        assert block["cino"] == CNR_2019
        rep = apply_status(s, case, block)
        assert str(case.next_hearing_date) == "2026-12-22" and case.next_purpose == "Judgment"
        assert case.court_no == "1" and case.goshwara_no is None
        assert "next_hearing_date" in rep.status_changes and case.dossier_stale

        other = _case(s, court, CNR_2023)
        apply_dossier(s, other, sample(f"dc/dc_cnr_{CNR_2023}_2026-11-03.json"))
        h = apply_show_business(s, other, sample("dc/dc_show_business_2026-11-03.json"))
        assert h is not None and str(h.business_date) == "2026-11-03"
        assert h.case_number_text == "L A Reference Case/0000049/2023"  # zero-padded, kept as given
        assert h.judge_designation == "District and Sessions Judge Kamrup Metro"
        assert h.business_text is None and h.short_order_text is None
        same = apply_show_business(s, other, sample("dc/dc_show_business_2026-11-03.json"))
        assert same.id == h.id
        n = s.scalar(
            sa.select(sa.func.count())
            .select_from(CaseHearing)
            .where(CaseHearing.case_id == other.id, CaseHearing.business_date == h.business_date)
        )
        assert n == 1
        assert apply_show_business(s, other, {"business_date": ""}) is None
        s.rollback()
