"""`aslms seed`: the rows the system needs before any NAPIX data arrives. Idempotent: every row is keyed by its
code and only inserted when missing (administrators edit labels; a second run inserts nothing).

Seeded here: the `ref_*` code sets (retired codes switched off) from the Python enums, Secretariat designations, Assam as a state
(LGD 18) with its districts by name (LGD codes are entered later, never guessed), the Gauhati High Court
(NAPIX state code 18, verified live) with its four establishments from the bench master, and the root
Government of Assam office. Department offices, users and counsel codes are created under Administration."""

from __future__ import annotations

import enum
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from aslms.domain.courts import Court, CourtLevel, District, HighCourt, NapixFamily, State
from aslms.domain.org import Designation, Office
from aslms.domain.reference import (
    REF_TABLES,
    RETIRED_CODES,
    AlertKind,
    DocType,
    EventType,
    GeneralRequestKind,
    NoteKind,
    OfficeKind,
    RecordType,
    RefAlertKind,
    RefCaseStage,
    RefDocType,
    RefEventType,
    RefGeneralRequestKind,
    RefNoteKind,
    RefOfficeKind,
    RefPermission,
    RefRecordType,
    RefRole,
    RefSecondFactor,
    RefTicketKind,
    Role,
    SecondFactor,
    Stage,
    TicketKind,
)
from aslms.services import insights_groups, scoring_settings, second_factor
from aslms.services.access_seed import PERMISSION_LABELS, seed_matrix, seed_super_admin


@dataclass
class SeedReport:
    inserted: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def add(self, table: str, n: int = 1) -> None:
        self.inserted[table] = self.inserted.get(table, 0) + n

    @property
    def total(self) -> int:
        return sum(self.inserted.values())


def _label(code: str) -> str:
    return code.replace("_", " ").strip().capitalize()


STAGE_PHASE = {
    Stage.COUNSEL_BRIEFED: "counsel",
    Stage.AFFIDAVIT_DRAFTED: "counsel",
    Stage.AFFIDAVIT_VETTED: "counsel",
    Stage.APPEAL_UNDER_CONSIDERATION: "appeal",
    Stage.APPEAL_FILED: "appeal",
    Stage.CONTEMPT_NOTICE: "contempt",
    Stage.CONTEMPT_REPLY_FILED: "contempt",
    # case-stages-extension (decision 3; the same rows as migration 0016)
    Stage.REVIEW_PETITION_FILED: "appeal",
    Stage.APPEAL_DISMISSED: "appeal",
    Stage.APPEAL_ALLOWED: "appeal",
    Stage.FURTHER_APPEAL_FILED: "appeal",
    Stage.COMPLIED_AFTER_DISMISSAL: "appeal",
    Stage.VAKALATNAMA_SUBMITTED: "contempt",
    Stage.CONTEMPT_DISPOSED: "contempt",
}
# labels that differ from the code (design case-stages-extension, decision 1; the same labels as migration 0016)
STAGE_LABELS = {
    Stage.APPEAL_DISMISSED: "Appeal or review dismissed",
    Stage.APPEAL_ALLOWED: "Appeal or review allowed",
    Stage.FURTHER_APPEAL_FILED: "Further appeal filed (higher court)",
    Stage.COMPLIED_AFTER_DISMISSAL: "Complied after dismissal of appeal or review",
}
DOC_GROUP = {
    DocType.CAUSELIST: "court_record",
    DocType.ORDER: "court_record",
    DocType.JUDGMENT: "court_record",
    DocType.PETITION: "court_filing",
    DocType.AFFIDAVIT: "court_filing",
    DocType.COUNTER_AFFIDAVIT: "court_filing",
    DocType.REJOINDER: "court_filing",
    DocType.WRITTEN_SUBMISSION: "court_filing",
    DocType.REPLY: "court_filing",
    DocType.INTERLOCUTORY_APPLICATION: "court_filing",
    DocType.ANNEXURE: "court_filing",
    DocType.INSTRUCTIONS_TO_COUNSEL: "internal",
    DocType.GOVERNMENT_ORDER: "internal",
    DocType.REQUEST_ATTACHMENT: "internal",  # design general-requests, decision 16
    DocType.UPLOADED_ORDER: "court_filing",  # design manual-case-entry, decision 44 (migration 0046)
}
# labels that differ from the code (design documents-uploads, decision 6; new databases only)
DOC_TYPE_LABELS = {
    DocType.COUNTER_AFFIDAVIT: "Affidavit-in-opposition (counter affidavit)",
    DocType.GOVERNMENT_ORDER: "Government order / notification",
    DocType.REQUEST_ATTACHMENT: "Supporting Document",  # design general-requests (migration 0043)
    DocType.UPLOADED_ORDER: "Court Order",  # design manual-case-entry (migration 0046)
}
# labels that differ from the code (design custody-workflow, decision 15; new rows only, plus `hearing` while
# it still carries its generated label)
NOTE_KIND_LABELS = {
    NoteKind.HEARING: "Hearing note",
    NoteKind.HAND_OVER: "Hand-over",
    NoteKind.FILE_NOTING: "Office note",  # design case-workspace-admin, decision 4 (migration 0025)
    NoteKind.CLOSING: "Closing remark",  # design close-case, decision 5 (migration 0035)
    NoteKind.REOPENING: "Reopening remark",  # design close-case, decision 18 (migration 0035)
}
# the full user-type names and their Table 1 descriptions (design portal-ui-polish-2, decisions 7 and 8; the same
# text as migration 0026). Used on insert only: `init` never relabels an existing row, so a name or description an
# administrator set with Edit Name is never undone.
ROLE_LABELS = {
    Role.SUPER_ADMIN: "Super Administrator",
    Role.STATE_OVERSIGHT: "State Oversight Officer",
    Role.DEPT_HEAD: "Head of Department",
    Role.DEPT_ADMIN: "Department Administrator",
    Role.DEPT_OFFICER: "Department Officer",
    Role.DIRECTORATE_USER: "Directorate Officer",
    Role.REFERRAL_REVIEWER: "Referral Reviewer",
    Role.STANDING_COUNSEL: "Standing Counsel",
    Role.CENTRAL_OPERATOR: "Central Operator",
    Role.AUDITOR: "Auditor",
}
ROLE_DESCRIPTIONS = {
    Role.SUPER_ADMIN: "Holds every function and manages access for the whole State.",
    Role.STATE_OVERSIGHT: "Read-only view of all cases, with the State dashboards and reports.",
    Role.DEPT_HEAD: "All cases of the department and its directorates, with approvals and oversight.",
    Role.DEPT_ADMIN: (
        "Manages the department's users, counsel codes and keywords; reviews recommendations and claims cases."
    ),
    Role.DEPT_OFFICER: (
        "Works on cases assigned to them: moves the case, adds notes and documents, and receives alerts."
    ),  # design claim-assign-wording, decision 8 (migration 0030)
    Role.DIRECTORATE_USER: "Works on the cases of their own directorate.",
    Role.REFERRAL_REVIEWER: (
        "Reviews cases with a department officer's reviewing functions, without ownership or the case's movement."
    ),
    Role.STANDING_COUNSEL: "Cases they appear in, with the notes and documents shared with counsel.",
    Role.CENTRAL_OPERATOR: "Looks after unclaimed cases and data quality.",
    Role.AUDITOR: "Read-only case records and the audit log.",
}
ALERT_SEVERITY = {
    AlertKind.HEARING_DUE: "high",
    AlertKind.NEXT_DATE_CHANGED: "high",
    AlertKind.NEW_ORDER: "high",
    AlertKind.COMPLIANCE_DUE: "high",
    AlertKind.OWNERSHIP: "normal",
    AlertKind.NEW_DOCUMENT: "normal",
    AlertKind.NEW_NOTE: "normal",  # design alerts-visibility-roles
    AlertKind.LISTED_TOMORROW: "critical",
    AlertKind.NEXT_DATE_REPORTED: "normal",  # design next-date-direct
    AlertKind.ENTRY_MATCH: "high",  # design manual-case-entry (migration 0046)
    AlertKind.HEARING_UPDATE_DUE: "high",
}
# labels that differ from the code (design alerts-notifications, decision 13; new databases only)
ALERT_KIND_LABELS = {
    AlertKind.OWNERSHIP: "Ownership change",
    AlertKind.NEW_DOCUMENT: "New document",
    AlertKind.ADMIN_TICKET: "Admin ticket",
    AlertKind.WORKFLOW: "Workflow",
    AlertKind.NEXT_DATE_REVIEW: "Next date to review",  # design next-date-extraction
    AlertKind.NEW_NOTE: "New note",  # design alerts-visibility-roles
    AlertKind.LISTED_TOMORROW: "Listed for tomorrow",
    AlertKind.NEXT_DATE_REPORTED: "Next date reported as wrong",  # design next-date-direct, migration 0034
    AlertKind.GENERAL_REQUEST: "General Request",  # design general-requests, migration 0043
    AlertKind.ENTRY_MATCH: "Court Record Found",  # design manual-case-entry, migration 0046
    AlertKind.HEARING_UPDATE_DUE: "Enter What Happened",
}
# design general-requests (migration 0043): the record type's label differs from its code
RECORD_TYPE_LABELS = {RecordType.GRQ: "General request"}
# design general-requests, decision 13: the kinds' labels and descriptions (the same rows as migration 0043; insert only)
GENERAL_REQUEST_KIND_COLUMNS: dict[GeneralRequestKind, tuple[str, str]] = {
    GeneralRequestKind.NEW_USER: ("New User", "Ask for a sign-in for a person who should use ASLMS."),
    GeneralRequestKind.ACCESS_CHANGE: (
        "Change to My Access",
        "Ask for a function, an office or a user type of your own to be changed.",
    ),
    GeneralRequestKind.CASE_DATA: ("Correct Case Data", "Point out case details that look wrong."),
    GeneralRequestKind.PORTAL_PROBLEM: (
        "Problem With the Portal",
        "Report something in ASLMS that does not work.",
    ),
    GeneralRequestKind.OTHER: ("Other", "Anything else for your Department Administrator."),
    # design manual-case-entry, decision 50 (the same row as migration 0046)
    GeneralRequestKind.CASE_TYPE: (
        "Add a Case Type",
        "Ask for a case type missing from a court or forum's list, naming the forum.",
    ),
}
TRACKING_CARD_EVENTS = {
    EventType.CASE_CREATED,
    EventType.CASE_DISPOSED,
    EventType.LISTED,
    EventType.LISTED_SUPPLEMENTARY,
    EventType.NEXT_DATE_CHANGED,
    EventType.STATUS_CHANGED,
    EventType.ORDER_FOUND,
    EventType.ORDER_STORED,
    EventType.CLAIMED,
    EventType.ALLOTTED,
    EventType.CUSTODY_MOVED,
    EventType.STAGE_SET,
    EventType.CASE_TAKEN_OVER,
    EventType.NEXT_DATE_REVIEWED,  # design next-date-extraction
    EventType.NEXT_DATE_ENTERED,
    EventType.LISTING_CHANGED,  # design court-data-freshness: cause-list placement is public court data
    EventType.CASE_CLOSED,  # design close-case, migration 0035
    EventType.CASE_REOPENED,
    EventType.CASE_ENTERED,  # design manual-case-entry, migration 0046
    EventType.HEARING_RECORDED,
    EventType.COURT_RECORD_LINKED,
    EventType.NEXT_HEARING_CHANGED,  # design next-date-direct-followups-2, migration 0052
}
# design manual-case-entry (migration 0046): the labels of the new event types, also their timeline labels
ENTRY_EVENT_LABELS = {
    EventType.CASE_ENTERED: "Case entered by hand",
    EventType.ENTRY_CORRECTED: "Entry corrected",
    EventType.HEARING_RECORDED: "Hearing recorded",
    EventType.COURT_RECORD_FOUND: "Court record found",
    EventType.COURT_RECORD_LINKED: "Linked to the court record",
    EventType.CHAIN_LINKED: "Linked to another stage",
    EventType.CHAIN_ENDED: "Stage link ended",
}
# timeline labels that differ from the label (new rows only)
EVENT_TIMELINE_LABELS = {
    EventType.LISTING_CHANGED: "Cause list corrected",  # design court-data-freshness, migration 0023
    EventType.CUSTODY_MOVED: "Case moved",  # design case-workspace-admin, decision 4 (migration 0025)
    EventType.ALLOTTED: "Assigned",  # design claim-assign-wording, decision 8 (migration 0030)
    EventType.NEXT_DATE_DIFFERS: "Next date differs from the court",  # design next-date-direct, migration 0034
    EventType.CASE_CLOSED: "Case closed",  # design close-case, migration 0035
    EventType.CASE_REOPENED: "Case reopened",
    **ENTRY_EVENT_LABELS,
    # design show-business-new-hearings, decision 10 (migration 0051)
    EventType.HEARING_BUSINESS_RECORDED: "What happened at a hearing",
    EventType.NEXT_HEARING_CHANGED: "Next hearing date changed",  # design next-date-direct-followups-2 (0052)
}
# the office kinds' label, description and sort order (design offices-import, decision 1; the same rows as migration
# 0036). Used on insert; `directorate` is relabelled only while it still reads "Directorate" (`_relabel_office_kinds`).
OFFICE_KIND_COLUMNS: dict[OfficeKind, tuple[str, str | None, int]] = {
    OfficeKind.CENTRAL: ("Central", None, 20),
    OfficeKind.DEPARTMENT: ("Department", None, 30),
    OfficeKind.DIRECTORATE: (
        "Directorate / Commissionerate",
        "Heads of department under a department: directorates, commissionerates, inspectorates, controllers, "
        "registrars, police and similar headquarters.",
        40,
    ),
    OfficeKind.BOARD_CORPORATION: (
        "Board / Corporation",
        "State public sector companies, corporations, boards and federations that act in their own name.",
        41,
    ),
    OfficeKind.STATUTORY_AUTHORITY: (
        "Statutory Authority / Commission",
        "Bodies set up by law: commissions, authorities, tribunals, regulatory and statutory boards and councils.",
        42,
    ),
    OfficeKind.SOCIETY_MISSION: (
        "Society / Mission / Project",
        "Registered societies, missions and externally aided projects.",
        43,
    ),
    OfficeKind.INSTITUTION: ("Institution", "Universities, colleges, training and research institutes.", 44),
    OfficeKind.LOCAL_BODY: ("Local Body", "Municipal corporations and municipal boards.", 45),
    OfficeKind.AUTONOMOUS_COUNCIL: (
        "Autonomous Council",
        "Autonomous and territorial councils under the Sixth Schedule.",
        46,
    ),
    OfficeKind.ADVOCATE_GENERAL: ("Advocate general", None, 50),
    OfficeKind.UNIT: ("Unit", None, 60),
}
OFFICE_KIND_OLD_LABELS = {OfficeKind.DIRECTORATE: "Directorate"}
# event-type labels that differ from the code (new rows only)
EVENT_TYPE_LABELS = {
    EventType.ALLOTTED: "Assigned",  # design claim-assign-wording, decision 8 (migration 0030)
    EventType.NEXT_DATE_DIFFERS: "Next date differs from the court",  # design next-date-direct, migration 0034
    **ENTRY_EVENT_LABELS,
    EventType.HEARING_BUSINESS_RECORDED: "Hearing business recorded",  # design show-business-new-hearings
    EventType.NEXT_HEARING_CHANGED: "Next hearing changed",  # design next-date-direct-followups-2 (0052)
}


# design totp-authenticator (the same rows as migration 0053)
SECOND_FACTOR_COLUMNS = {
    SecondFactor.EMAIL: ("E-mail Code", "A 6-digit code e-mailed to the login's address"),
    SecondFactor.TOTP: (
        "Authenticator App",
        "A 6-digit code from an authenticator app on the person's phone",
    ),
}
TICKET_KIND_COLUMNS = {
    TicketKind.AUTHENTICATOR_RESET: (
        "Authenticator App Reset",
        "Reset a login's authenticator app after a lost phone; decided by the Super Administrator",
    ),
}


def _extra_columns(model: type, member: enum.Enum) -> dict:
    if model is RefSecondFactor:
        label, description = SECOND_FACTOR_COLUMNS[member]
        return {"label": label, "description": description}
    if model is RefTicketKind and member in TICKET_KIND_COLUMNS:
        label, description = TICKET_KIND_COLUMNS[member]
        return {"label": label, "description": description}
    if model is RefCaseStage:
        out = {"phase": STAGE_PHASE.get(member, "main")}
        if member in STAGE_LABELS:
            out["label"] = STAGE_LABELS[member]
        return out
    if model is RefDocType:
        out = {"doc_group": DOC_GROUP.get(member, "internal")}
        if member in DOC_TYPE_LABELS:
            out["label"] = DOC_TYPE_LABELS[member]
        return out
    if model is RefAlertKind:
        out = {"default_severity": ALERT_SEVERITY.get(member, "normal")}
        if member in ALERT_KIND_LABELS:
            out["label"] = ALERT_KIND_LABELS[member]
        return out
    if model is RefPermission:
        label, description = PERMISSION_LABELS[member]
        return {"label": label, "description": description, "module": member.module}
    if model is RefRole:
        return {"label": ROLE_LABELS[member], "description": ROLE_DESCRIPTIONS[member]}
    if model is RefOfficeKind and member in OFFICE_KIND_COLUMNS:
        label, description, sort_order = OFFICE_KIND_COLUMNS[member]
        return {"label": label, "description": description, "sort_order": sort_order}
    if model is RefRecordType and member in RECORD_TYPE_LABELS:
        return {"label": RECORD_TYPE_LABELS[member]}
    if model is RefGeneralRequestKind:
        label, description = GENERAL_REQUEST_KIND_COLUMNS[member]
        return {"label": label, "description": description}
    if model is RefNoteKind and member in NOTE_KIND_LABELS:
        return {"label": NOTE_KIND_LABELS[member]}
    if model is RefEventType:
        out = {
            "timeline_label": EVENT_TIMELINE_LABELS.get(member, _label(member.value)),
            "is_tracking_card": member in TRACKING_CARD_EVENTS,
        }
        if member in EVENT_TYPE_LABELS:
            out["label"] = EVENT_TYPE_LABELS[member]
        return out
    return {}


def seed_ref_tables(session: Session, report: SeedReport) -> None:
    """Inserts missing codes. `ref_permission` rows are upserted on code: their label and description follow
    `PERMISSION_LABELS` (DB_STANDARD §0; label editing by administrators is not built)."""
    for table, (model, enum_cls) in REF_TABLES.items():
        existing = set(session.scalars(select(model.code)).all())
        for order, member in enumerate(enum_cls, start=1):
            if member.value in existing:
                if model is RefPermission:
                    _refresh_permission_label(session, member, report)
                continue
            columns = {"code": member.value, "label": _label(member.value), "sort_order": order * 10}
            columns.update(_extra_columns(model, member))
            session.add(model(**columns))
            report.add(table)
    session.flush()
    _retire_codes(session, report)
    _relabel_note_kinds(session, report)
    _relabel_office_kinds(session, report)


def _retire_codes(session: Session, report: SeedReport) -> None:
    """Retired codes stay as rows (old rows still point at them) with `is_active = false` (design
    custody-workflow, decisions 15 and 22)."""
    for table, codes in RETIRED_CODES.items():
        model = REF_TABLES[table][0]
        for row in session.scalars(
            select(model).where(model.code.in_(codes), model.is_active.is_(True))
        ).all():
            row.is_active = False
            report.add(f"{table}_retired")
    session.flush()


def _relabel_note_kinds(session: Session, report: SeedReport) -> None:
    """`hearing` reads "Hearing note" (plan §5.8) and `file_noting` "Office note" (design case-workspace-admin)
    unless an administrator already changed the label."""
    for member, label in NOTE_KIND_LABELS.items():
        row = session.get(RefNoteKind, member.value)
        if row is not None and row.label == _label(member.value) and row.label != label:
            row.label = label
            report.add("ref_note_kind_relabelled")
    session.flush()


def _relabel_office_kinds(session: Session, report: SeedReport) -> None:
    """`directorate` reads "Directorate / Commissionerate" with its description (design offices-import, decision 1)
    unless an administrator already changed the label."""
    for member, old_label in OFFICE_KIND_OLD_LABELS.items():
        label, description, _ = OFFICE_KIND_COLUMNS[member]
        row = session.get(RefOfficeKind, member.value)
        if row is not None and row.label == old_label:
            row.label, row.description = label, description
            report.add("ref_office_kind_relabelled")
    session.flush()


def _refresh_permission_label(session: Session, member: enum.Enum, report: SeedReport) -> None:
    label, description = PERMISSION_LABELS[member]
    row = session.get(RefPermission, member.value)
    if row is not None and (row.label != label or row.description != description):
        row.label, row.description = label, description
        report.add("ref_permission_relabelled")


DESIGNATIONS = [
    ("CS", "Chief Secretary"),
    ("ADDL_CS", "Additional Chief Secretary"),
    ("PR_SECY", "Principal Secretary"),
    ("COMM_SECY", "Commissioner & Secretary"),
    ("SECY", "Secretary"),
    ("JT_SECY", "Joint Secretary"),
    ("DY_SECY", "Deputy Secretary"),
    ("U_SECY", "Under Secretary"),
    ("DIR", "Director"),
    ("ADDL_DIR", "Additional Director"),
    ("JT_DIR", "Joint Director"),
    ("DY_DIR", "Deputy Director"),
    ("ASST_DIR", "Assistant Director"),
    ("SO", "Section Officer"),
    ("ASO", "Assistant Section Officer"),
    ("LEGAL_OFFICER", "Legal Officer"),
    ("SC", "Standing Counsel"),
    ("GA", "Government Advocate"),
]


def seed_designations(session: Session, report: SeedReport) -> None:
    existing = set(session.scalars(select(Designation.code)).all())
    for order, (code, name) in enumerate(DESIGNATIONS, start=1):
        if code not in existing:
            session.add(Designation(code=code, name=name, sort_order=order * 10))
            report.add("designations")
    session.flush()


ASSAM_LGD_CODE = 18
# Current district names; `ecourts_name` is the spelling the NAPIX district master uses where it differs.
ASSAM_DISTRICTS: list[tuple[str, str | None]] = [
    ("Bajali", None),
    ("Baksa", None),
    ("Barpeta", None),
    ("Biswanath", None),
    ("Bongaigaon", None),
    ("Cachar", None),
    ("Charaideo", None),
    ("Chirang", None),
    ("Darrang", None),
    ("Dhemaji", None),
    ("Dhubri", None),
    ("Dibrugarh", None),
    ("Dima Hasao", None),
    ("Goalpara", None),
    ("Golaghat", None),
    ("Hailakandi", None),
    ("Hojai", None),
    ("Jorhat", None),
    ("Kamrup", None),
    ("Kamrup Metropolitan", "Kamrup(M)"),
    ("Karbi Anglong", None),
    ("Kokrajhar", None),
    ("Lakhimpur", None),
    ("Majuli", None),
    ("Morigaon", None),
    ("Nagaon", None),
    ("Nalbari", None),
    ("Sivasagar", "Sibsagar"),
    ("Sonitpur", None),
    ("South Salmara-Mankachar", None),
    ("Sribhumi", "Karimganj"),
    ("Tamulpur", None),
    ("Tinsukia", None),
    ("Udalguri", None),
    ("West Karbi Anglong", None),
]


def seed_places(session: Session, report: SeedReport) -> State:
    state = session.scalar(select(State).where(State.name == "Assam"))
    if state is None:
        state = State(name="Assam", lgd_code=ASSAM_LGD_CODE)
        session.add(state)
        session.flush()
        report.add("states")
    existing = set(session.scalars(select(District.name).where(District.state_id == state.id)).all())
    for name, ecourts_name in ASSAM_DISTRICTS:
        if name not in existing:
            session.add(District(state_id=state.id, name=name, ecourts_name=ecourts_name))
            report.add("districts")
    session.flush()
    return state


GAUHATI_HC_NAPIX_STATE_CODE = 18  # NAPIX state master, verified live 1 Oct 2026
# est_code, bench master bench_id, bench_name — from docs/specs/samples/bench_master_2026-09-03.json
# the court's code in case numbers (design case-ref-court-prefix, decision 2): one code for the whole High Court
GAUHATI_HC_REF_CODE = "GHC"
GAUHATI_HC_COURTS = [
    ("GAHC01", 1, "Principal Seat at Guwahati"),
    ("GAHC02", 2, "Kohima Bench"),
    ("GAHC03", 3, "Aizawl Bench"),
    ("GAHC04", 4, "Itanagar Bench"),
]


def seed_courts(session: Session, report: SeedReport) -> HighCourt:
    hc = session.scalar(select(HighCourt).where(HighCourt.napix_state_code == GAUHATI_HC_NAPIX_STATE_CODE))
    if hc is None:
        hc = HighCourt(napix_state_code=GAUHATI_HC_NAPIX_STATE_CODE, name="Gauhati High Court")
        session.add(hc)
        session.flush()
        report.add("high_courts")
    existing = set(session.scalars(select(Court.est_code)).all())
    for est_code, bench_no, bench_name in GAUHATI_HC_COURTS:
        if est_code not in existing:
            session.add(
                Court(
                    est_code=est_code,
                    name=f"Gauhati High Court, {bench_name}",
                    high_court_id=hc.id,
                    napix_bench_no=bench_no,
                    bench_location=bench_name,
                    court_level=CourtLevel.HC,
                    ref_code=GAUHATI_HC_REF_CODE,
                    napix_family=NapixFamily.HC,
                )
            )
            report.add("courts")
    session.flush()
    return hc


# design manual-case-entry, decisions 24 and 27: the Supreme Court of India, a forum without a NAPIX family (no
# est_code), numbered on `SCI` (the decisions log reserves the code; DB_STANDARD v1.6 §3)
SUPREME_COURT = {
    "ref_code": "SCI",
    "name": "Supreme Court of India",
    "short_name": "Supreme Court",
    "bench_location": "New Delhi",
}


def seed_supreme_court(session: Session, report: SeedReport) -> None:
    """Inserts the Supreme Court once, keyed by its code; skipped with a note when an office or another court already
    holds `SCI` (never renamed). Rows without a family are otherwise written only by `services/courts_admin.py`."""
    code = SUPREME_COURT["ref_code"]
    if session.scalar(select(Court.id).where(Court.ref_code == code).limit(1)) is not None:
        return
    if session.scalar(select(Office.id).where(Office.code == code).limit(1)) is not None:
        report.notes.append(f"Supreme Court not seeded: an office holds the code {code}")
        return
    session.add(Court(est_code=None, napix_family=None, court_level=CourtLevel.SC, **SUPREME_COURT))
    session.flush()
    report.add("courts")


ROOT_OFFICE_CODE = "GOA"


def seed_offices(session: Session, report: SeedReport) -> Office:
    root = session.scalar(select(Office).where(Office.code == ROOT_OFFICE_CODE))
    if root is None:
        root = Office(
            code=ROOT_OFFICE_CODE, name="Government of Assam", kind=OfficeKind.STATE, path=ROOT_OFFICE_CODE
        )
        session.add(root)
        session.flush()
        report.add("offices")
    return root


def seed_all(session: Session) -> SeedReport:
    report = SeedReport()
    seed_ref_tables(session, report)
    seed_designations(session, report)
    seed_places(session, report)
    seed_courts(session, report)
    root = seed_offices(session, report)
    seed_supreme_court(session, report)
    seed_matrix(session, report)
    seed_super_admin(session, report, root)
    scoring_settings.seed_default(session, report)
    second_factor.seed_default(session, report)  # design totp-authenticator, decision 3
    # design state-insights, decisions 14 to 16: the groupings (the same lists as migration 0039)
    insights_groups.seed(session, report)
    return report
