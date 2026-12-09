"""General requests, the rules that need no database (design `general-requests`): the routing table of decision 5,
the kinds' extra-field schemas (decision 13 and 14), the alert and mail wording that never carries the request's text
(decisions 18 and 19), the labels in Title Case with no eOffice words, the seed and the migration holding the same
reference rows, and the registries the backend round fills (audit actions, reserved function, append-only tables)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from aslms.core.titlecase import is_title_case
from aslms.db.base import APPEND_ONLY_TABLES
from aslms.domain.audit_actions import AUDIT_ACTIONS
from aslms.domain.general_requests import GeneralRequestLevel, GeneralRequestStepKind
from aslms.domain.reference import GeneralRequestKind, Permission
from aslms.services import access, alert_rules
from aslms.services import general_requests as gr
from aslms.services.access_seed import DEFAULT_MATRIX
from aslms.services.seed import GENERAL_REQUEST_KIND_COLUMNS

ROOT = Path(__file__).resolve().parents[2]
D, S = GeneralRequestLevel.DEPARTMENT, GeneralRequestLevel.STATE

# (has_office, has_department, holds_handle, department_has_handler) -> (level, reason): the table of decision 5
ROUTES = [
    ((True, True, False, True), (D, None)),  # an officer of a department or a directorate under it
    ((True, True, True, True), (S, "raised_by_admin")),  # the Department Administrator or another holder
    ((True, True, True, False), (S, "raised_by_admin")),
    (
        (True, False, False, False),
        (S, "no_department"),
    ),  # State oversight, the Auditor, a State-level officer
    (
        (True, False, True, False),
        (S, "no_department"),
    ),  # a State-wide membership holding the function: no queue
    ((False, False, False, False), (S, "no_office")),  # a login with No Office Yet
    ((True, True, False, False), (S, "no_handler")),  # a department with no active handler: routed
]


@pytest.mark.parametrize(("facts", "expected"), ROUTES)
def test_route_table(facts, expected):
    has_office, has_department, holds, has_handler = facts
    assert (
        gr.route_decision(
            has_office=has_office,
            has_department=has_department,
            holds_handle=holds,
            department_has_handler=has_handler,
        )
        == expected
    )


def test_every_kind_has_a_schema_entry_and_seed_columns():
    assert set(gr.KINDS) == set(GeneralRequestKind)
    assert set(GENERAL_REQUEST_KIND_COLUMNS) == set(GeneralRequestKind)
    assert gr.KINDS[GeneralRequestKind.NEW_USER] is gr.NewUserDetails
    assert all(v is None for k, v in gr.KINDS.items() if k != GeneralRequestKind.NEW_USER)


def test_new_user_schema_refuses_unknown_keys_and_long_values():
    ok = gr.NewUserDetails.model_validate({"full_name": "  Ritu Das ", "email": "r@x.org"})
    assert ok.full_name == "Ritu Das"
    for bad in (
        {"surname": "x"},
        {"full_name": "x" * 201},
        {"designation_id": "not-a-uuid"},
        {"mobile": "9" * 21},
    ):
        with pytest.raises(ValidationError):
            gr.NewUserDetails.model_validate(bad)


def test_seed_and_migration_hold_the_same_kinds():
    spec = importlib.util.spec_from_file_location(
        "m0043", ROOT / "migrations" / "versions" / "0043_general_requests.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    later = importlib.util.spec_from_file_location(
        "m0046", ROOT / "migrations" / "versions" / "0046_manual_case_entry.py"
    )
    m0046 = importlib.util.module_from_spec(later)
    later.loader.exec_module(m0046)
    kinds = [
        *module.KINDS,
        m0046.REQUEST_KIND,
    ]  # 0046 adds `case_type` (design manual-case-entry, decision 50)
    migration = {code: (label, description) for code, label, description, _ in kinds}
    assert migration == {k.value: v for k, v in GENERAL_REQUEST_KIND_COLUMNS.items()}
    assert [code for code, *_ in kinds] == [k.value for k in GeneralRequestKind]
    assert module.STEP_KINDS == tuple(k.value for k in GeneralRequestStepKind)


def test_registries_carry_the_backend_round():
    for kind in GeneralRequestStepKind:
        assert gr.AUDIT_ACTIONS[kind] in AUDIT_ACTIONS
    assert len({a for a in AUDIT_ACTIONS if a.startswith("general_request.")}) == 12
    assert Permission.ADMIN_REQUESTS in access.RESERVED_FUNCTIONS
    assert Permission.REQUESTS_HANDLE not in access.RESERVED_FUNCTIONS
    enabled = {
        role.value for role, functions in DEFAULT_MATRIX.items() if Permission.REQUESTS_HANDLE in functions
    }
    assert enabled == {"dept_admin"}
    assert not any(Permission.ADMIN_REQUESTS in functions for functions in DEFAULT_MATRIX.values())
    assert {"general_request_steps", "general_request_head_alerts", "general_request_documents"} <= set(
        APPEND_ONLY_TABLES
    )


EOFFICE = ("noting", "dak", "file movement", "e-file", "efile", "put up", "submitted for orders")


def test_labels_are_title_case_with_no_eoffice_words():
    labels = [
        *gr.STEP_LABELS.values(),
        *gr.LEVEL_LABELS.values(),
        *gr.OUTCOME_LABELS.values(),
        "Closed",
        "Withdrawn",
    ]
    for label in labels:
        assert is_title_case(label), label
    words = [
        *labels,
        *gr.NOTES.values(),
        gr.ROUTED_TEXT,
        *(d for _, d in GENERAL_REQUEST_KIND_COLUMNS.values()),
    ]
    for text in words:
        assert not any(w in text.lower() for w in EOFFICE), text


SECRETS = ("4471", "medical", "certificate")


@pytest.mark.parametrize("event", ["queue", "update", "reply", "head"])
@pytest.mark.parametrize("step", [k.value for k in GeneralRequestStepKind])
def test_alert_and_mail_wording_carry_no_request_text(event, step):
    data = {
        "request_id": "x",
        "request_ref": "ASLMS/EDU/GRQ/2026/000012",
        "kind": "other",
        "kind_label": "Other",
        "step": step,
        "level": "state",
        "department_code": "EDU",
        "actor_name": "Edu Admin",
        "actor_designation": "Joint Secretary",
        "event": event,
        "requester_name": "Edu Officer",
        "requester_designation": "Section Officer",
        "days_open": 31,
        "level_label": "With Super Administrator",
        # a stray field that should never be read into the text
        "remark": "medical certificate 4471",
    }
    title, body = alert_rules.render_alert("general_request", None, data)
    assert "ASLMS/EDU/GRQ/2026/000012" in title and len(title) <= 300
    for secret in SECRETS:
        assert secret not in title and secret not in body
    alert = SimpleNamespace(data=data, severity="normal", title=title, body=body)
    subject, text = alert_rules.render_general_request_mail(alert, "http://localhost:3000/")
    assert "http://localhost:3000/requests/ASLMS-EDU-GRQ-2026-000012" in text
    for secret in SECRETS:
        assert secret not in subject and secret not in text
