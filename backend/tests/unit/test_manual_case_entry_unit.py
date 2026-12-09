"""Round 3 of manual case entry (design `manual-case-entry`, Tests, Unit): the typed record's minimum rule, the CNR
pattern, the seeded functions and the registered audit actions."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from aslms.domain.audit_actions import AUDIT_ACTIONS
from aslms.domain.reference import Permission as P
from aslms.domain.reference import Role
from aslms.services import case_entry
from aslms.services.access_seed import DEFAULT_MATRIX
from aslms.services.workflow_common import WorkflowError

COURT = uuid.uuid4()
TYPE = uuid.uuid4()


def _values(**kw):
    return {"court_id": COURT, **kw}


def test_entry_values_model_minimum_rule():
    ok = case_entry.parse_values(_values(case_type_id=TYPE, number=12, year=2024))
    assert ok.number == 12 and ok.status == "pending"
    cnr = case_entry.parse_values(_values(cnr="gahc010000012024"))
    assert cnr.cnr == "GAHC010000012024"  # upper-cased
    for bad_values in (
        _values(),  # nothing
        _values(case_type_id=TYPE, number=12),  # number without year
        _values(number=12, year=2024),  # no case type and no CNR
        _values(case_type_id=TYPE, year=2024),
    ):
        with pytest.raises(WorkflowError) as exc:
            case_entry.parse_values(bad_values)
        assert exc.value.code == "bad_values"


def test_entry_values_cnr_pattern_and_year_and_status_rules():
    for cnr in ("GAHC01", "1234GAHC00000000", "GAHC0100000120", "GAHC 10000012024"):
        with pytest.raises(WorkflowError):
            case_entry.parse_values(_values(cnr=cnr))
    with pytest.raises(WorkflowError):
        case_entry.parse_values(_values(case_type_id=TYPE, number=1, year=2999))
    with pytest.raises(WorkflowError):  # a pending case has no decision date
        case_entry.parse_values(_values(cnr="GAHC010000012024", decision_date=date(2024, 1, 1)))
    with pytest.raises(WorkflowError):  # a disposed case has no next hearing
        case_entry.parse_values(
            _values(cnr="GAHC010000012024", status="disposed", next_hearing_date=date(2030, 1, 1))
        )
    with pytest.raises(WorkflowError):  # unknown field refused
        case_entry.parse_values(_values(cnr="GAHC010000012024", surprise=1))
    with pytest.raises(WorkflowError):  # zero number
        case_entry.parse_values(_values(case_type_id=TYPE, number=0, year=2024))


def test_entry_values_blank_strings_are_absent():
    v = case_entry.parse_values(_values(cnr="  ", case_type_id=TYPE, number=3, year=2024, subject=" "))
    assert v.cnr is None and v.subject is None


def test_new_permissions_seeded():
    holders = {r for r, perms in DEFAULT_MATRIX.items() if P.CASES_ENTER in perms}
    assert holders == {Role.DEPT_ADMIN, Role.DEPT_OFFICER}
    assert not any(P.ADMIN_COURTS in perms for perms in DEFAULT_MATRIX.values())


def test_audit_actions_registered():
    for code in (
        "case_entry.created",
        "case_entry.corrected",
        "case_entry.hearing_updated",
        "case_entry.ask_holder",
    ):
        assert code in AUDIT_ACTIONS


def test_round3_texts_follow_the_wording_rules():
    """The wording guards for the new texts: the alert kind, document type and request kind labels in Title Case, and
    the rendered alert titles and bodies of the two new kinds with no "allot" and no custody-sense "file"."""
    import re
    from types import SimpleNamespace

    from aslms.core.titlecase import is_title_case
    from aslms.domain.reference import AlertKind, DocType, GeneralRequestKind
    from aslms.services import alert_rules
    from aslms.services.seed import ALERT_KIND_LABELS, DOC_TYPE_LABELS, GENERAL_REQUEST_KIND_COLUMNS

    labels = [
        ALERT_KIND_LABELS[AlertKind.ENTRY_MATCH],
        ALERT_KIND_LABELS[AlertKind.HEARING_UPDATE_DUE],
        DOC_TYPE_LABELS[DocType.UPLOADED_ORDER],
        GENERAL_REQUEST_KIND_COLUMNS[GeneralRequestKind.CASE_TYPE][0],
    ]
    assert all(is_title_case(label) for label in labels), labels
    allot = re.compile(r"\ballot(s|ted|ting|ment|ments)?\b", re.IGNORECASE)
    file_word = re.compile(r"\bfiles?\b", re.IGNORECASE)
    case = SimpleNamespace(case_no_text="OA/12/2026", cnr=None, ref_no="ASLMS/CATG/CASE/2026/000001")
    for kind, data in (
        (AlertKind.ENTRY_MATCH, {"cnr": "ASKM010024792023"}),
        (AlertKind.ENTRY_MATCH, {}),
        (AlertKind.HEARING_UPDATE_DUE, {"hearing_date": "2026-12-01"}),
        (
            AlertKind.OWNERSHIP,
            {"event": "ask_holder", "from_office_name": "Revenue", "remark": "Our land case"},
        ),
    ):
        title, body = alert_rules.render_alert(kind, case, data)
        for text in (title, body or ""):
            assert not allot.search(text) and not file_word.search(text), (kind, text)
