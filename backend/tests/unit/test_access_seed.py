"""The default type matrix after design alerts-visibility-roles (decisions 13 and 17): the department head recalls
files, the Auditor has no Case Assistant and reads private records State-wide, and State oversight and the central
operator do not."""

from __future__ import annotations

import re

from aslms.core.titlecase import is_title_case
from aslms.domain.reference import Permission as P
from aslms.domain.reference import Role
from aslms.services.access_seed import DEFAULT_MATRIX, PERMISSION_GROUPS, PERMISSION_LABELS


def test_default_matrix_head_recalls_auditor_has_no_assistant_and_private_sight():
    assert P.CUSTODY_RECALL in DEFAULT_MATRIX[Role.DEPT_HEAD]
    assert P.CUSTODY_RECALL in DEFAULT_MATRIX[Role.DEPT_ADMIN]
    auditor = DEFAULT_MATRIX[Role.AUDITOR]
    assert P.ASSISTANT_USE not in auditor
    assert {P.CASES_VIEW_ALL, P.AUDIT_VIEW, P.CASES_VIEW_PRIVATE_ALL} <= auditor
    assert {P.CASES_VIEW_SCOPE, P.DOCUMENTS_VIEW, P.DOCUMENTS_DOWNLOAD} <= auditor
    for role in (Role.STATE_OVERSIGHT, Role.CENTRAL_OPERATOR):
        assert P.CASES_VIEW_PRIVATE_ALL not in DEFAULT_MATRIX[role], role
        assert P.ASSISTANT_USE in DEFAULT_MATRIX[role], role
    holders = {role for role, functions in DEFAULT_MATRIX.items() if P.CASES_VIEW_PRIVATE_ALL in functions}
    assert holders == {Role.AUDITOR}
    label, description = PERMISSION_LABELS[P.CASES_VIEW_PRIVATE_ALL]
    assert label == "See Private Records Too" and P.CASES_VIEW_PRIVATE_ALL.module == "cases"
    assert description.startswith("With See All Cases")


def test_permission_labels_are_title_case():
    """Design portal-ui-polish-2, decision 5: every function label and group label is Title Case; descriptions stay
    sentences (each still starts with a capital and ends with a full stop or its retired note)."""
    for permission, (label, description) in PERMISSION_LABELS.items():
        assert is_title_case(label), (permission, label)
        assert not is_title_case(description) or len(description.split()) <= 2, (permission, description)
    for code, label, _members in PERMISSION_GROUPS:
        assert is_title_case(label), (code, label)


def test_descriptions_name_types_in_full():
    """Decision 10: sentences name a user type in full ("Super Administrator", not "super admin")."""
    short = re.compile(r"super admin|dept admin|dept head", re.IGNORECASE)
    for permission, (_label, description) in PERMISSION_LABELS.items():
        assert not short.search(description), (permission, description)


def test_update_from_court_label_title_case_in_case_work_group():
    """Design data-collection-redesign, decision 50: Update Case From the Court, in Case Work, no type default (the
    Super Administrator holds every function), and not the operator's Fetch Court Data Again."""
    label, description = PERMISSION_LABELS[P.CASES_UPDATE_FROM_COURT]
    assert label == "Update Case From the Court" and is_title_case(label)
    assert "hourly allowance" in description and len(description) <= 120
    groups = {code: members for code, _label, members in PERMISSION_GROUPS}
    assert P.CASES_UPDATE_FROM_COURT in groups["case_work"]
    assert all(P.CASES_UPDATE_FROM_COURT not in fns for fns in DEFAULT_MATRIX.values())
    assert P.ADMIN_NAPIX_REFETCH in DEFAULT_MATRIX[Role.CENTRAL_OPERATOR]
