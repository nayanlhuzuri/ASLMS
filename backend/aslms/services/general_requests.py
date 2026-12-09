"""General requests (design `general-requests`): raise, route, resolve, with a track the requester sees.

- **Raising** (decisions 3 to 5): any signed-in login except the Super Administrator (409 `no_higher_level`), at most
  `MAX_OPEN_PER_LOGIN` open requests each. The request belongs to the office it is raised from (one membership, or the
  one chosen). It goes to the department's handlers (active logins holding `requests.handle` in the department), or
  straight to the Super Administrator when the requester is a handler, has no department, has no office yet, or the
  department has no active handler (then a system step `routed` says so).
- **Steps** (decisions 7 to 12): every action locks the request, checks `expected_seq` (the last step number the
  caller saw, `head_alerted` steps left out), the state and the caller's right, writes one step of the track, moves
  the request, links the documents, raises and closes the alerts and writes one audit row, in one transaction.
  Closed and withdrawn are final (database trigger).
- **Visibility in SQL** (decision 20): the requester, the handlers of the request's department (both levels, every
  state), the Super Administrator (`admin.requests`), and the Head of Department for the requests they were alerted
  about while they still hold that head membership (decision 27). Anyone else gets 404.
- **Documents** (decision 16): kind `admin`, type `request_attachment`, checked and scanned before anything is
  written; at most 5 per step and 20 per request; never deleted.
- **Alerts** (decision 18): one case-less kind `general_request`; the data never carries the subject, the description,
  remarks or documents.
- **The daily job** (decisions 23 and 27): resolved requests close themselves after `GENERAL_REQUEST_REOPEN_DAYS`; a
  request still open `GENERAL_REQUEST_HEAD_ALERT_DAYS` after its raise or latest reopen alerts the department's Head of
  Department once per open period, and moves nowhere."""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import ColumnElement, and_, exists, false, func, or_, select, true
from sqlalchemy.orm import Session

from aslms.domain.alerts import Alert, AlertStatus, Severity
from aslms.domain.cases import Case
from aslms.domain.documents import Document
from aslms.domain.general_requests import (
    GeneralRequest,
    GeneralRequestDocument,
    GeneralRequestHeadAlert,
    GeneralRequestLevel,
    GeneralRequestOutcome,
    GeneralRequestStatus,
    GeneralRequestStep,
    GeneralRequestStepKind,
)
from aslms.domain.ops import JobRun, JobStatus
from aslms.domain.org import Designation, Office, User, UserMembership
from aslms.domain.reference import (
    AlertKind,
    DocType,
    GeneralRequestKind,
    Permission,
    RecordType,
    RefGeneralRequestKind,
    Role,
)
from aslms.services import access, admin_files, list_search, memberships
from aslms.services import list_sort as ls
from aslms.services.access import Conflict, Forbidden, Member
from aslms.services.admin_files import IncomingFile
from aslms.services.audit import Actor, snapshot, write_audit
from aslms.services.refno import allocate_ref_no

log = logging.getLogger(__name__)

Status, Level, StepKind, Outcome = (
    GeneralRequestStatus,
    GeneralRequestLevel,
    GeneralRequestStepKind,
    GeneralRequestOutcome,
)

MAX_OPEN_PER_LOGIN = 20
MAX_FILES_PER_STEP = 5
MAX_FILES_PER_REQUEST = 20
MIN_REMARK, MAX_REMARK = 3, 2000
MIN_SUBJECT, MAX_SUBJECT = 5, 150
MIN_DESCRIPTION, MAX_DESCRIPTION = 10, 4000
WAITING_MARKS = (3, 7)  # the fixed marks of the queue counts (decision 22); no alert is attached to them
BATCH = 500
JOB = "general-requests-daily"
SYSTEM = "general-requests"
ALLOWED_TYPES = frozenset({DocType.REQUEST_ATTACHMENT})
ACTIONS = ("remark", "forward", "send_back", "take", "resolve", "reopen", "close", "withdraw")
TABS = ("waiting", "forwarded", "departments", "done")
OPEN_ALERT = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ROUTED_TEXT = (
    "This department has no Department Administrator, so the request went to the Super Administrator."
)
NOTES = {
    "raised_by_admin": "Raised by the department's administrator, so it went to the Super Administrator.",
    "no_department": "No department, so it went to the Super Administrator.",
    "no_office": "No office yet, so it went to the Super Administrator.",
}
STEP_LABELS = {
    StepKind.RAISED: "Raised",
    StepKind.ROUTED: "Routed to the Super Administrator",
    StepKind.FORWARDED: "Forwarded to the Super Administrator",
    StepKind.SENT_BACK: "Sent Back to the Department Administrator",
    StepKind.TAKEN: "Taken to the State Level",
    StepKind.REMARK: "Remark",
    StepKind.RESOLVED: "Resolved",
    StepKind.REOPENED: "Reopened",
    StepKind.CLOSED: "Closed",
    StepKind.AUTO_CLOSED: "Closed Automatically",
    StepKind.WITHDRAWN: "Withdrawn",
    StepKind.HEAD_ALERTED: "Head of Department Alerted",
}
AUDIT_ACTIONS = {
    StepKind.RAISED: "general_request.raised",
    StepKind.ROUTED: "general_request.routed",
    StepKind.FORWARDED: "general_request.forwarded",
    StepKind.SENT_BACK: "general_request.sent_back",
    StepKind.TAKEN: "general_request.taken",
    StepKind.REMARK: "general_request.remark_added",
    StepKind.RESOLVED: "general_request.resolved",
    StepKind.REOPENED: "general_request.reopened",
    StepKind.CLOSED: "general_request.closed",
    StepKind.AUTO_CLOSED: "general_request.auto_closed",
    StepKind.WITHDRAWN: "general_request.withdrawn",
    StepKind.HEAD_ALERTED: "general_request.head_alerted",
}
LEVEL_LABELS = {Level.DEPARTMENT: "With Department Administrator", Level.STATE: "With Super Administrator"}
OUTCOME_LABELS = {Outcome.DONE: "Resolved: Done", Outcome.NOT_POSSIBLE: "Resolved: Not Possible"}
REMARK_STEPS = frozenset(
    {
        StepKind.FORWARDED,
        StepKind.SENT_BACK,
        StepKind.TAKEN,
        StepKind.REMARK,
        StepKind.RESOLVED,
        StepKind.REOPENED,
    }
)
OPENING_STEPS = (StepKind.RAISED, StepKind.REOPENED)


class GeneralRequestError(ValueError):
    """A refused request action. `code` is machine-readable; `http_status` 400 / 403 / 404 / 409."""

    def __init__(self, code: str, message: str, http_status: int = 400, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.extra = extra


class RequestNotFound(GeneralRequestError):
    def __init__(self, what: str = "request") -> None:
        super().__init__("not_found", f"no such {what}", 404)


def _now() -> datetime:
    return datetime.now(UTC)


def _settings(settings=None):
    if settings is not None:
        return settings
    from aslms.core.config import get_settings

    return get_settings()


def _status(req: GeneralRequest) -> Status:
    return Status(req.status)


def _level(req: GeneralRequest) -> Level:
    return Level(req.level)


# ------------------------------------------------------------------------------------------------ text and kinds


class NewUserDetails(BaseModel):
    """The person to be added (decision 14): every field optional; nothing is created from them."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str | None = Field(None, max_length=200)
    email: str | None = Field(None, max_length=254)
    mobile: str | None = Field(None, max_length=20)
    office: str | None = Field(None, max_length=40)
    designation_id: uuid.UUID | None = None


KINDS: dict[GeneralRequestKind, type[BaseModel] | None] = {
    GeneralRequestKind.NEW_USER: NewUserDetails,
    GeneralRequestKind.ACCESS_CHANGE: None,
    GeneralRequestKind.CASE_DATA: None,
    GeneralRequestKind.PORTAL_PROBLEM: None,
    GeneralRequestKind.OTHER: None,
    GeneralRequestKind.CASE_TYPE: None,  # design manual-case-entry, decision 50 (migration 0046)
}


def _text(value: Any, name: str, low: int, high: int) -> str:
    text = str(value or "").strip()
    if not low <= len(text) <= high:
        raise GeneralRequestError("bad_field", f"the {name} is {low} to {high} characters")
    return text


def _remark(value: str | None, *, required: bool) -> str | None:
    text = (value or "").strip() or None
    if required and (text is None or len(text) < MIN_REMARK):
        raise GeneralRequestError(
            "bad_field", f"a remark of {MIN_REMARK} to {MAX_REMARK} characters is required"
        )
    if text is not None and len(text) > MAX_REMARK:
        raise GeneralRequestError("bad_field", f"the remark is at most {MAX_REMARK} characters")
    return text


def _kind(session: Session, value: Any) -> GeneralRequestKind:
    try:
        kind = GeneralRequestKind(str(value or "").strip().lower())
    except ValueError as exc:
        raise GeneralRequestError("bad_field", f"unknown kind {value!r}") from exc
    row = session.get(RefGeneralRequestKind, kind.value)
    if row is None or not row.is_active:
        raise GeneralRequestError("bad_field", f"the kind {kind.value} is not offered")
    return kind


def validate_details(session: Session, kind: GeneralRequestKind, details: Any) -> dict[str, Any] | None:
    """The kind's extra fields through its schema (unknown keys refused); a kind without fields takes none. For
    `new_user`: the e-mail by form only, the office an existing active office code, the designation an active
    designation id. Empty fields stay empty; nothing is made up."""
    schema = KINDS[kind]
    if details in (None, {}):
        return None
    if not isinstance(details, dict):
        raise GeneralRequestError("bad_field", "details is an object")
    if schema is None:
        raise GeneralRequestError("bad_field", f"the kind {kind.value} takes no extra fields")
    try:
        model = schema.model_validate(details)
    except ValidationError as exc:
        msg = "; ".join(
            f"{'.'.join(str(p) for p in e.get('loc', ()))}: {e.get('msg', 'invalid')}" for e in exc.errors()
        )
        raise GeneralRequestError("bad_field", f"the details are not valid: {msg}") from exc
    out = {k: v for k, v in model.model_dump(mode="json").items() if v not in (None, "")}
    if isinstance(model, NewUserDetails):
        if out.get("email"):
            out["email"] = out["email"].lower()
            if not EMAIL_RE.match(out["email"]):
                raise GeneralRequestError("bad_field", "the e-mail address is not valid")
        if out.get("office"):
            from aslms.services.offices import find_office

            office = find_office(session, out["office"])
            if office is None or not office.is_active:
                raise GeneralRequestError("bad_field", f"{out['office']!r} is not an active office")
            out["office"] = office.code
        if out.get("designation_id"):
            d = session.get(Designation, uuid.UUID(out["designation_id"]))
            if d is None or not d.is_active:
                raise GeneralRequestError("bad_field", "the designation is not an active designation")
    return out or None


def kinds(session: Session) -> list[dict[str, Any]]:
    """`GET /requests/kinds`: the active kinds in order, each with the JSON schema of its extra fields (or null)."""
    rows = session.scalars(
        select(RefGeneralRequestKind)
        .where(RefGeneralRequestKind.is_active.is_(True))
        .order_by(RefGeneralRequestKind.sort_order, RefGeneralRequestKind.code)
    ).all()
    out = []
    for r in rows:
        try:
            schema = KINDS.get(GeneralRequestKind(r.code))
        except ValueError:
            continue
        out.append(
            {
                "code": r.code,
                "label": r.label,
                "description": r.description,
                "fields": schema.model_json_schema() if schema is not None else None,
                "links_case": r.code == GeneralRequestKind.CASE_DATA.value,
            }
        )
    return out


def _kind_labels(session: Session) -> dict[str, str]:
    return {r.code: r.label for r in session.scalars(select(RefGeneralRequestKind)).all()}


# ------------------------------------------------------------------------------------------------ routing


@dataclass(frozen=True)
class Route:
    level: Level
    department: Office | None
    reason: str | None  # None (to the department), raised_by_admin, no_department, no_office, no_handler


def department_handler_memberships(
    session: Session, department: Office | None
) -> list[tuple[UserMembership, User]]:
    """The active memberships of active logins in the department's subtree that hold `requests.handle`."""
    if department is None:
        return []
    return [
        (m, u)
        for m, u in access.memberships_holding(session, Permission.REQUESTS_HANDLE)
        if m.department_id == department.id
    ]


def department_handlers(session: Session, department: Office | None) -> list[User]:
    out: dict[uuid.UUID, User] = {}
    for _m, u in department_handler_memberships(session, department):
        out.setdefault(u.id, u)
    return list(out.values())


def route_decision(
    *, has_office: bool, has_department: bool, holds_handle: bool, department_has_handler: bool
) -> tuple[Level, str | None]:
    """Decision 5 as a pure rule: the level a new request goes to and the reason it skips the department (None when
    it goes to the department's handlers). `no_handler` starts at the department and is routed on by a system step."""
    if not has_office:
        return Level.STATE, "no_office"
    if not has_department:
        return Level.STATE, "no_department"
    if holds_handle:
        return Level.STATE, "raised_by_admin"
    if not department_has_handler:
        return Level.STATE, "no_handler"
    return Level.DEPARTMENT, None


def route(session: Session, member: Member | None) -> Route:
    """Decision 5: where a request from this membership goes at the moment of raising."""
    dept = member.department if member is not None else None
    holds = member is not None and member.holds(Permission.REQUESTS_HANDLE)
    level, reason = route_decision(
        has_office=member is not None,
        has_department=dept is not None,
        holds_handle=holds,
        department_has_handler=dept is not None and not holds and bool(department_handlers(session, dept)),
    )
    return Route(level, dept, reason)


def _raising_member(session: Session, user: User, membership_id: Any) -> Member | None:
    """Decisions 3 and 4: the membership the request is raised from (None for a login with No Office Yet)."""
    if access.super_admin_member(session, user) is not None:
        raise Conflict("no_higher_level", "the Super Administrator has no higher level to raise a request to")
    ms = access.members(session, user)
    wanted: uuid.UUID | None = None
    if membership_id not in (None, ""):
        try:
            wanted = membership_id if isinstance(membership_id, uuid.UUID) else uuid.UUID(str(membership_id))
        except ValueError as exc:
            raise GeneralRequestError("bad_membership", "membership_id is not one of your offices") from exc
    if wanted is None:
        if len(ms) > 1:
            raise GeneralRequestError(
                "membership_required", "you work in several offices: choose the office the request is from"
            )
        return ms[0] if ms else None
    found = next((m for m in ms if m.membership_id == wanted), None)
    if found is None:
        raise GeneralRequestError("bad_membership", "membership_id is not one of your active offices")
    return found


def routing(session: Session, user: User, membership_id: Any = None) -> dict[str, Any]:
    """`GET /requests/routing`: where a request from that office would go (the Raise dialog's line)."""
    member = _raising_member(session, user, membership_id)
    r = route(session, member)
    return {
        "level": r.level.value,
        "department": {"code": r.department.code, "name": r.department.name} if r.department else None,
        "reason": r.reason,
    }


# ------------------------------------------------------------------------------------------------ visibility


def _handle_departments(session: Session, user: User | Member) -> list[uuid.UUID]:
    return [
        m.department.id
        for m in access.members(session, user)
        if m.department is not None and m.holds(Permission.REQUESTS_HANDLE)
    ]


def _head_memberships(session: Session, user: User | Member) -> list[uuid.UUID]:
    return [m.membership_id for m in access.members(session, user) if m.role == Role.DEPT_HEAD]


def sees_all(session: Session, user: User | Member) -> bool:
    return access.has(session, user, Permission.ADMIN_REQUESTS)


def visible_condition(session: Session, user: User | Member) -> ColumnElement[bool]:
    """Decisions 20 and 27 (b), over `general_requests`: the requester's own, the handlers' departments, every request
    for `admin.requests`, and the requests a current head membership of the caller was alerted about."""
    if sees_all(session, user):
        return true()
    conds: list[ColumnElement[bool]] = [GeneralRequest.requested_by_user_id == user.id]
    depts = _handle_departments(session, user)
    if depts:
        conds.append(GeneralRequest.department_id.in_(depts))
    heads = _head_memberships(session, user)
    if heads:
        conds.append(
            exists(
                select(GeneralRequestHeadAlert.id).where(
                    GeneralRequestHeadAlert.request_id == GeneralRequest.id,
                    GeneralRequestHeadAlert.head_user_id == user.id,
                    GeneralRequestHeadAlert.head_membership_id.in_(heads),
                )
            )
        )
    return or_(*conds)


def document_condition(session: Session, user: User | Member) -> ColumnElement[bool]:
    """Over `documents`: a document linked to a request the caller may see."""
    return exists(
        select(GeneralRequestDocument.id)
        .join(GeneralRequest, GeneralRequest.id == GeneralRequestDocument.request_id)
        .where(GeneralRequestDocument.document_id == Document.id, visible_condition(session, user))
    )


def resolve(session: Session, ref: str) -> GeneralRequest:
    from aslms.services.cases import ref_no_from_url

    s = (ref or "").strip()
    req = None
    try:
        req = session.get(GeneralRequest, uuid.UUID(s))
    except ValueError:
        ref_no = ref_no_from_url(s)
        if ref_no is not None:
            req = session.scalar(select(GeneralRequest).where(GeneralRequest.ref_no == ref_no))
    if req is None:
        raise RequestNotFound()
    return req


def get(session: Session, user: User | Member, ref: str) -> GeneralRequest:
    req = resolve(session, ref)
    visible = session.scalar(
        select(visible_condition(session, user))
        .select_from(GeneralRequest)
        .where(GeneralRequest.id == req.id)
    )
    if not visible:
        raise RequestNotFound()
    return req


# ------------------------------------------------------------------------------------------------ who acts


def _handler_member(session: Session, user: User | Member, req: GeneralRequest) -> Member | None:
    """The caller's membership that handles the request at its current level, or None."""
    if _level(req) == Level.STATE:
        sa = access.super_admin_member(session, user)
        return sa if sa is not None and sa.holds(Permission.ADMIN_REQUESTS) else None
    return next(
        (
            m
            for m in access.members(session, user)
            if m.department is not None
            and m.department.id == req.department_id
            and m.holds(Permission.REQUESTS_HANDLE)
        ),
        None,
    )


def _state_member(session: Session, user: User | Member) -> Member | None:
    sa = access.super_admin_member(session, user)
    return sa if sa is not None and sa.holds(Permission.ADMIN_REQUESTS) else None


def _is_requester(user: User | Member, req: GeneralRequest) -> bool:
    return req.requested_by_user_id == user.id


def _requester_member(session: Session, user: User | Member, req: GeneralRequest) -> Member | None:
    """The membership the requester acts through: the one the request was raised from while it is active, else the
    login's primary one, else none (No Office Yet)."""
    ms = access.members(session, user)
    return next((m for m in ms if m.membership_id == req.requested_by_membership_id), None) or (
        ms[0] if ms else None
    )


def _has_handler(session: Session, req: GeneralRequest) -> bool:
    dept = session.get(Office, req.department_id) if req.department_id else None
    return bool(department_handlers(session, dept))


def _reopen_until(req: GeneralRequest, settings=None) -> datetime | None:
    if _status(req) != Status.RESOLVED or req.resolved_at is None:
        return None
    return req.resolved_at + timedelta(days=_settings(settings).general_request_reopen_days)


def allowed_actions(
    session: Session, user: User | Member, req: GeneralRequest, *, now: datetime | None = None, settings=None
) -> list[str]:
    """The actions this caller may take now, by the same rules as the actions themselves (the `actions` field). An
    alerted head who is neither requester nor handler gets none."""
    now = now or _now()
    out: set[str] = set()
    requester = _is_requester(user, req)
    status = _status(req)
    if status == Status.OPEN:
        if requester:
            out |= {"remark", "withdraw"}
        if _handler_member(session, user, req) is not None:
            out |= {"remark", "resolve"}
            if _level(req) == Level.DEPARTMENT:
                out.add("forward")
            elif req.department_id is not None and _has_handler(session, req):
                out.add("send_back")
        if _level(req) == Level.DEPARTMENT and _state_member(session, user) is not None:
            if not _has_handler(session, req):
                out.add("take")
    elif status == Status.RESOLVED and requester:
        out.add("close")
        until = _reopen_until(req, settings)
        if until is not None and now <= until:
            out.add("reopen")
    return [a for a in ACTIONS if a in out]


# ------------------------------------------------------------------------------------------------ the track


def track_seq(session: Session, req: GeneralRequest) -> int:
    """The last step number a person's form compares with: `head_alerted` steps change nothing and are left out."""
    return int(
        session.scalar(
            select(func.max(GeneralRequestStep.seq)).where(
                GeneralRequestStep.request_id == req.id, GeneralRequestStep.kind != StepKind.HEAD_ALERTED
            )
        )
        or 0
    )


def _period_seq(session: Session, req: GeneralRequest) -> int:
    return int(
        session.scalar(
            select(func.max(GeneralRequestStep.seq)).where(
                GeneralRequestStep.request_id == req.id, GeneralRequestStep.kind.in_(list(OPENING_STEPS))
            )
        )
        or 0
    )


def _lock(session: Session, req: GeneralRequest, expected_seq: Any) -> None:
    session.execute(select(GeneralRequest.id).where(GeneralRequest.id == req.id).with_for_update())
    session.refresh(req)
    try:
        expected = int(expected_seq)
    except (TypeError, ValueError) as exc:
        raise GeneralRequestError("bad_field", "expected_seq is the last step number you saw") from exc
    current = track_seq(session, req)
    if expected != current:
        raise GeneralRequestError(
            "request_changed",
            "the request has changed since you opened it; read it again",
            409,
            expected_seq=current,
            status=_status(req).value,
            level=_level(req).value,
        )


def _bad_transition(req: GeneralRequest, action: str) -> GeneralRequestError:
    return GeneralRequestError(
        "bad_transition",
        f"{action} is not possible while the request is {_status(req).value} at the {_level(req).value} level",
        409,
        status=_status(req).value,
        level=_level(req).value,
    )


def _add_step(
    session: Session,
    req: GeneralRequest,
    kind: StepKind,
    actor: Actor,
    member: Member | None,
    *,
    from_level: Level | None = None,
    to_level: Level | None = None,
    remark: str | None = None,
    outcome: Outcome | None = None,
) -> GeneralRequestStep:
    req.last_seq = int(req.last_seq or 0) + 1
    step = GeneralRequestStep(
        request_id=req.id,
        seq=req.last_seq,
        kind=kind,
        from_level=from_level,
        to_level=to_level,
        status_after=_status(req),
        outcome=outcome,
        remark=remark,
        acting_membership_id=member.membership_id if member is not None else None,
        **snapshot(actor),
    )
    session.add(step)
    session.flush()
    return step


def _audit(
    session: Session,
    actor: Actor,
    req: GeneralRequest,
    step: GeneralRequestStep,
    *,
    documents: list[Document] | None = None,
    **extra: Any,
) -> None:
    kind = StepKind(step.kind)
    write_audit(
        session,
        actor,
        AUDIT_ACTIONS[kind],
        "general_request",
        req.id,
        after={
            "request_ref": req.ref_no,
            "seq": step.seq,
            "kind": GeneralRequestKind(req.kind).value,
            "step": kind.value,
            "from_level": step.from_level.value if step.from_level else None,
            "to_level": step.to_level.value if step.to_level else None,
            "status": _status(req).value,
            "level": _level(req).value,
            "outcome": step.outcome.value if step.outcome else None,
            "remark": step.remark,
            "documents": [d.ref_no for d in documents or []],
            **extra,
        },
    )


# ------------------------------------------------------------------------------------------------ documents


def _check_files(session: Session, req: GeneralRequest | None, files: list[IncomingFile]) -> None:
    if len(files) > MAX_FILES_PER_STEP:
        raise GeneralRequestError(
            "too_many_files", f"at most {MAX_FILES_PER_STEP} documents with one step", 409
        )
    if req is None or not files:
        return
    held = list(
        session.execute(
            select(Document.sha256)
            .join(GeneralRequestDocument, GeneralRequestDocument.document_id == Document.id)
            .where(GeneralRequestDocument.request_id == req.id)
        ).scalars()
    )
    if len(held) + len(files) > MAX_FILES_PER_REQUEST:
        raise GeneralRequestError(
            "too_many_files", f"a request holds at most {MAX_FILES_PER_REQUEST} documents", 409
        )
    shas = set(held)
    for f in files:
        if admin_files.sha256_of(f) in shas:
            raise GeneralRequestError("duplicate", "this document is already on the request", 409)


@dataclass
class Uploads:
    """What the router hands over for the documents of a step."""

    files: list[IncomingFile]
    scanner: Any = None
    store: Any = None
    max_bytes: int = 20 * 1024 * 1024


def _incoming(uploads: Uploads | None) -> list[IncomingFile]:
    files = list(uploads.files) if uploads is not None else []
    for f in files:
        f.doc_type = DocType.REQUEST_ATTACHMENT.value
    return files


def _inspect(session: Session, actor: Actor, uploads: Uploads | None, files: list[IncomingFile]) -> list[Any]:
    if not files:
        return []
    return admin_files.inspect_files(
        session,
        actor,
        files,
        allowed_types=ALLOWED_TYPES,
        scanner=uploads.scanner,
        max_bytes=uploads.max_bytes,
        max_files=MAX_FILES_PER_STEP,
        error=GeneralRequestError,
    )


def _store(
    session: Session,
    actor: Actor,
    user: User,
    member: Member | None,
    req: GeneralRequest,
    step: GeneralRequestStep,
    uploads: Uploads | None,
    files: list[IncomingFile],
    inspected: list[Any],
) -> list[Document]:
    out: list[Document] = []
    root = None if member is not None else memberships.state_root(session)
    for f, ins in zip(files, inspected, strict=True):
        doc = admin_files.store_file(
            session,
            actor,
            user,
            member,
            f,
            allowed_types=ALLOWED_TYPES,
            scanner=uploads.scanner,
            store=uploads.store,
            max_bytes=uploads.max_bytes,
            inspected=ins,
            office=root,
        )
        session.add(
            GeneralRequestDocument(request_id=req.id, step_id=step.id, document_id=doc.id, **snapshot(actor))
        )
        out.append(doc)
    session.flush()
    return out


# ------------------------------------------------------------------------------------------------ alerts


def _department_code(session: Session, req: GeneralRequest) -> str | None:
    d = session.get(Office, req.department_id) if req.department_id else None
    return d.code if d else None


def _alert_data(
    session: Session, req: GeneralRequest, step: GeneralRequestStep, event: str
) -> dict[str, Any]:
    kind = GeneralRequestKind(req.kind).value
    return {
        "request_id": str(req.id),
        "request_ref": req.ref_no,
        "kind": kind,
        "kind_label": _kind_labels(session).get(kind, kind),
        "step": StepKind(step.kind).value,
        "level": _level(req).value,
        "department_code": _department_code(session, req),
        "actor_name": step.actor_name,
        "actor_designation": step.actor_designation,
        "event": event,
    }


def _raise(
    session: Session,
    req: GeneralRequest,
    step: GeneralRequestStep,
    *,
    event: str,
    key: str,
    office: Office,
    recipients: list[User],
    data: dict[str, Any] | None = None,
    skip: uuid.UUID | None = None,
    now: datetime | None = None,
) -> Alert | None:
    from aslms.services import alerts

    users = [u for u in recipients if u is not None and u.is_active and u.id != skip]
    if not users:
        return None
    severity = alerts.default_severities(session).get(AlertKind.GENERAL_REQUEST) or Severity.NORMAL
    alert, _ = alerts.raise_alert(
        session,
        case=None,
        kind=AlertKind.GENERAL_REQUEST,
        key=key,
        office=office,
        severity=severity,
        data={**_alert_data(session, req, step, event), **(data or {})},
        recipients=users,
        now=now,
    )
    return alert


def _queue_target(session: Session, req: GeneralRequest) -> tuple[Office, list[User]]:
    if _level(req) == Level.DEPARTMENT:
        dept = session.get(Office, req.department_id)
        return dept, department_handlers(session, dept)
    sa = memberships.super_admin_membership(session)
    users = [session.get(User, sa.user_id)] if sa is not None else []
    return memberships.state_root(session), users


def _queue_alert(session: Session, req: GeneralRequest, step: GeneralRequestStep, actor: Actor) -> None:
    office, users = _queue_target(session, req)
    _raise(
        session,
        req,
        step,
        event="queue",
        key=f"general_request:{req.id}:queue:{step.seq}",
        office=office,
        recipients=users,
        skip=actor.user_id,
    )


def _reply_alert(session: Session, req: GeneralRequest, step: GeneralRequestStep, actor: Actor) -> None:
    office, users = _queue_target(session, req)
    _raise(
        session,
        req,
        step,
        event="reply",
        key=f"general_request:{req.id}:remark:{step.seq}",
        office=office,
        recipients=users,
        skip=actor.user_id,
    )


def _open_alerts(session: Session, req: GeneralRequest, events: tuple[str, ...]) -> list[Alert]:
    return list(
        session.scalars(
            select(Alert).where(
                Alert.kind == AlertKind.GENERAL_REQUEST,
                Alert.data["request_id"].astext == str(req.id),
                Alert.data["event"].astext.in_(list(events)),
                Alert.status.in_(list(OPEN_ALERT)),
            )
        ).all()
    )


def _close_alerts(
    session: Session,
    req: GeneralRequest,
    events: tuple[str, ...],
    reason: str,
    actor_user_id: uuid.UUID | None,
) -> None:
    from aslms.services import alerts

    for alert in _open_alerts(session, req, events):
        alerts.close_alert(session, alert, AlertStatus.DONE, reason, actor_user_id=actor_user_id)


def _update_alert(session: Session, req: GeneralRequest, step: GeneralRequestStep, actor: Actor) -> None:
    """The requester's one current update per request: the earlier open one is closed first."""
    requester = session.get(User, req.requested_by_user_id)
    if requester is None or requester.id == actor.user_id:
        return
    _close_alerts(session, req, ("update",), "a newer update", actor.user_id)
    office = session.get(Office, req.department_id) if req.department_id else memberships.state_root(session)
    _raise(
        session,
        req,
        step,
        event="update",
        key=f"general_request:{req.id}:update:{step.seq}",
        office=office,
        recipients=[requester],
    )


# ------------------------------------------------------------------------------------------------ raising


def raise_request(
    session: Session,
    actor: Actor,
    user: User,
    *,
    kind: Any,
    subject: Any,
    description: Any,
    details: Any = None,
    case_ref: str | None = None,
    membership_id: Any = None,
    uploads: Uploads | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """Decisions 3 to 5 and 13 to 16: checks, routing, then the request, its `raised` step (and a system `routed`
    step when the department has no active handler), the documents, the alerts and the audit rows."""
    now = now or _now()
    member = _raising_member(session, user, membership_id)
    k = _kind(session, kind)
    subject_ = _text(subject, "subject", MIN_SUBJECT, MAX_SUBJECT)
    description_ = _text(description, "description", MIN_DESCRIPTION, MAX_DESCRIPTION)
    details_ = validate_details(session, k, details)
    case = None
    if case_ref not in (None, ""):
        if k != GeneralRequestKind.CASE_DATA:
            raise GeneralRequestError("bad_field", "only a Correct Case Data request links a case")
        from aslms.services import visibility
        from aslms.services.cases import CaseNotFound, resolve_case_ref

        try:
            case = resolve_case_ref(session, str(case_ref))
        except CaseNotFound as exc:
            raise GeneralRequestError("bad_case", "no case you may open has this reference") from exc
        if not visibility.can_view_case(session, user, case):
            raise GeneralRequestError("bad_case", "no case you may open has this reference")
    open_now = int(
        session.scalar(
            select(func.count(GeneralRequest.id)).where(
                GeneralRequest.requested_by_user_id == user.id, GeneralRequest.status == Status.OPEN
            )
        )
        or 0
    )
    if open_now >= MAX_OPEN_PER_LOGIN:
        raise Conflict("too_many_open", f"you already have {MAX_OPEN_PER_LOGIN} open requests")
    files = _incoming(uploads)
    _check_files(session, None, files)
    r = route(session, member)
    a = access.actor_as(actor, member)
    inspected = _inspect(session, a, uploads, files)
    office_code = r.department.code if r.department is not None else memberships.state_root(session).code
    req = GeneralRequest(
        ref_no=allocate_ref_no(session, office_code, RecordType.GRQ.value),
        kind=k,
        subject=subject_,
        description=description_,
        details=details_,
        case_id=case.id if case is not None else None,
        status=Status.OPEN,
        level=Level.DEPARTMENT if r.reason == "no_handler" else r.level,
        department_id=r.department.id if r.department is not None else None,
        requested_by_user_id=user.id,
        requested_by_membership_id=member.membership_id if member is not None else None,
        last_seq=0,
        waiting_since=now,
        period_started_at=now,
        **snapshot(a),
    )
    session.add(req)
    session.flush()
    raised = _add_step(session, req, StepKind.RAISED, a, member, to_level=_level(req))
    docs = _store(session, a, user, member, req, raised, uploads, files, inspected)
    _audit(session, a, req, raised, documents=docs, routing=r.reason)
    last = raised
    if r.reason == "no_handler":
        req.level = Level.STATE
        system = Actor.system(SYSTEM)
        last = _add_step(
            session,
            req,
            StepKind.ROUTED,
            system,
            None,
            from_level=Level.DEPARTMENT,
            to_level=Level.STATE,
            remark=ROUTED_TEXT,
        )
        _audit(session, system, req, last)
    _queue_alert(session, req, last, a)
    if StepKind(last.kind) == StepKind.ROUTED:
        _update_alert(session, req, last, Actor.system(SYSTEM))
    return req


# ------------------------------------------------------------------------------------------------ the actions


@dataclass
class Acting:
    req: GeneralRequest
    actor: Actor
    member: Member | None


def _begin(session: Session, user: User, ref: str | GeneralRequest, expected_seq: Any) -> GeneralRequest:
    req = get(session, user, str(ref.id) if isinstance(ref, GeneralRequest) else ref)  # visible, else 404
    _lock(session, req, expected_seq)
    return req


def _as_handler(session: Session, actor: Actor, user: User, req: GeneralRequest) -> Acting:
    member = _handler_member(session, user, req)
    if member is None:
        raise Forbidden("only a handler of the level the request is at may do this")
    return Acting(req, access.actor_as(actor, member), member)


def _as_requester(session: Session, actor: Actor, user: User, req: GeneralRequest) -> Acting:
    if not _is_requester(user, req):
        raise Forbidden("only the person who raised the request may do this")
    member = _requester_member(session, user, req)
    return Acting(req, access.actor_as(actor, member), member)


def add_remark(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None,
    uploads: Uploads | None = None,
) -> GeneralRequest:
    """The requester, or a handler of the current level, while the request is open. A handler's remark alerts the
    requester; the requester's alerts the current level's handlers."""
    text = _remark(remark, required=True)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN:
        raise _bad_transition(req, "a remark")
    handler = _handler_member(session, user, req)
    if handler is not None:
        acting = Acting(req, access.actor_as(actor, handler), handler)
    else:
        acting = _as_requester(session, actor, user, req)
    files = _incoming(uploads)
    _check_files(session, req, files)
    inspected = _inspect(session, acting.actor, uploads, files)
    step = _add_step(session, req, StepKind.REMARK, acting.actor, acting.member, remark=text)
    docs = _store(session, acting.actor, user, acting.member, req, step, uploads, files, inspected)
    _audit(session, acting.actor, req, step, documents=docs)
    if handler is not None:
        _update_alert(session, req, step, acting.actor)
    else:
        _reply_alert(session, req, step, acting.actor)
    return req


def forward(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None,
    uploads: Uploads | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """A department handler sends an open department-level request to the Super Administrator, with a remark."""
    text = _remark(remark, required=True)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN or _level(req) != Level.DEPARTMENT:
        raise _bad_transition(req, "forwarding")
    acting = _as_handler(session, actor, user, req)
    files = _incoming(uploads)
    _check_files(session, req, files)
    inspected = _inspect(session, acting.actor, uploads, files)
    _close_alerts(session, req, ("queue", "reply"), "forwarded", user.id)
    req.level = Level.STATE
    req.waiting_since = now or _now()
    step = _add_step(
        session,
        req,
        StepKind.FORWARDED,
        acting.actor,
        acting.member,
        from_level=Level.DEPARTMENT,
        to_level=Level.STATE,
        remark=text,
    )
    docs = _store(session, acting.actor, user, acting.member, req, step, uploads, files, inspected)
    _audit(session, acting.actor, req, step, documents=docs)
    _queue_alert(session, req, step, acting.actor)
    _update_alert(session, req, step, acting.actor)
    return req


def send_back(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None,
    uploads: Uploads | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """The Super Administrator sends an open State-level request back to its department's handlers, with a remark."""
    text = _remark(remark, required=True)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN or _level(req) != Level.STATE:
        raise _bad_transition(req, "sending back")
    acting = _as_handler(session, actor, user, req)
    if req.department_id is None:
        raise Conflict("no_department", "the request has no department to send it back to")
    if not _has_handler(session, req):
        raise Conflict("no_department_handler", "the department has no active Department Administrator")
    files = _incoming(uploads)
    _check_files(session, req, files)
    inspected = _inspect(session, acting.actor, uploads, files)
    _close_alerts(session, req, ("queue", "reply"), "sent back", user.id)
    req.level = Level.DEPARTMENT
    req.waiting_since = now or _now()
    req.send_back_count = int(req.send_back_count or 0) + 1
    step = _add_step(
        session,
        req,
        StepKind.SENT_BACK,
        acting.actor,
        acting.member,
        from_level=Level.STATE,
        to_level=Level.DEPARTMENT,
        remark=text,
    )
    docs = _store(session, acting.actor, user, acting.member, req, step, uploads, files, inspected)
    _audit(session, acting.actor, req, step, documents=docs)
    _queue_alert(session, req, step, acting.actor)
    _update_alert(session, req, step, acting.actor)
    return req


def take(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None,
    now: datetime | None = None,
) -> GeneralRequest:
    """Decision 10: the Super Administrator takes a department-level request to the State level, only while the
    department has no active handler, so a request is never stranded."""
    text = _remark(remark, required=True)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN or _level(req) != Level.DEPARTMENT:
        raise _bad_transition(req, "taking to the State level")
    member = _state_member(session, user)
    if member is None:
        raise Forbidden("only the Super Administrator may take a request to the State level")
    if _has_handler(session, req):
        raise GeneralRequestError(
            "bad_transition",
            "the department has an active Department Administrator; the request stays with them",
            409,
            status=_status(req).value,
            level=_level(req).value,
        )
    a = access.actor_as(actor, member)
    _close_alerts(session, req, ("queue", "reply"), "taken to the State level", user.id)
    req.level = Level.STATE
    req.waiting_since = now or _now()
    step = _add_step(
        session,
        req,
        StepKind.TAKEN,
        a,
        member,
        from_level=Level.DEPARTMENT,
        to_level=Level.STATE,
        remark=text,
    )
    _audit(session, a, req, step)
    _update_alert(session, req, step, a)
    return req


def resolve_request(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    outcome: Any,
    remark: str | None,
    uploads: Uploads | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """A handler of the current level marks the request Resolved: Done or Resolved: Not Possible, with a remark."""
    text = _remark(remark, required=True)
    try:
        out = Outcome(str(outcome or "").strip().lower())
    except ValueError as exc:
        raise GeneralRequestError("bad_field", "outcome is done or not_possible") from exc
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN:
        raise _bad_transition(req, "resolving")
    acting = _as_handler(session, actor, user, req)
    files = _incoming(uploads)
    _check_files(session, req, files)
    inspected = _inspect(session, acting.actor, uploads, files)
    _close_alerts(session, req, ("queue", "reply", "head"), "resolved", user.id)
    req.status = Status.RESOLVED
    req.outcome = out
    req.resolved_at = now or _now()
    req.resolved_by_user_id = user.id
    step = _add_step(session, req, StepKind.RESOLVED, acting.actor, acting.member, remark=text, outcome=out)
    docs = _store(session, acting.actor, user, acting.member, req, step, uploads, files, inspected)
    _audit(session, acting.actor, req, step, documents=docs)
    _update_alert(session, req, step, acting.actor)
    return req


def reopen(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None,
    uploads: Uploads | None = None,
    now: datetime | None = None,
    settings=None,
) -> GeneralRequest:
    """Decision 11: the requester reopens a resolved request within the window, with a remark; it goes back to the
    level that resolved it (or, a department with no active handler, on to the Super Administrator). A new 30-day
    count starts."""
    now = now or _now()
    text = _remark(remark, required=True)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.RESOLVED:
        raise _bad_transition(req, "reopening")
    acting = _as_requester(session, actor, user, req)
    until = _reopen_until(req, settings)
    if until is None or now > until:
        raise GeneralRequestError(
            "reopen_window_passed", "the time to reopen this request has passed; raise a new request", 409
        )
    files = _incoming(uploads)
    _check_files(session, req, files)
    inspected = _inspect(session, acting.actor, uploads, files)
    _close_alerts(session, req, ("update",), "reopened", user.id)
    req.status = Status.OPEN
    req.outcome = None
    req.resolved_at = None
    req.resolved_by_user_id = None
    req.head_alerted_at = None
    req.period_started_at = now
    req.waiting_since = now
    req.reopen_count = int(req.reopen_count or 0) + 1
    step = _add_step(
        session, req, StepKind.REOPENED, acting.actor, acting.member, to_level=_level(req), remark=text
    )
    docs = _store(session, acting.actor, user, acting.member, req, step, uploads, files, inspected)
    _audit(session, acting.actor, req, step, documents=docs)
    last = step
    if _level(req) == Level.DEPARTMENT and not _has_handler(session, req):
        req.level = Level.STATE
        system = Actor.system(SYSTEM)
        last = _add_step(
            session,
            req,
            StepKind.ROUTED,
            system,
            None,
            from_level=Level.DEPARTMENT,
            to_level=Level.STATE,
            remark=ROUTED_TEXT,
        )
        _audit(session, system, req, last)
    _queue_alert(session, req, last, acting.actor)
    if StepKind(last.kind) == StepKind.ROUTED:
        _update_alert(session, req, last, Actor.system(SYSTEM))
    return req


def close(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """The requester closes a resolved request (final)."""
    text = _remark(remark, required=False)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.RESOLVED:
        raise _bad_transition(req, "closing")
    acting = _as_requester(session, actor, user, req)
    _close_alerts(session, req, ("queue", "reply", "update", "head"), "closed", user.id)
    req.status = Status.CLOSED
    req.closed_at = now or _now()
    step = _add_step(session, req, StepKind.CLOSED, acting.actor, acting.member, remark=text)
    _audit(session, acting.actor, req, step)
    return req


def withdraw(
    session: Session,
    actor: Actor,
    user: User,
    ref: str | GeneralRequest,
    *,
    expected_seq: Any,
    remark: str | None = None,
    now: datetime | None = None,
) -> GeneralRequest:
    """The requester withdraws an open request (final); nothing is deleted."""
    text = _remark(remark, required=False)
    req = _begin(session, user, ref, expected_seq)
    if _status(req) != Status.OPEN:
        raise _bad_transition(req, "withdrawing")
    acting = _as_requester(session, actor, user, req)
    _close_alerts(session, req, ("queue", "reply", "update", "head"), "withdrawn", user.id)
    req.status = Status.WITHDRAWN
    req.withdrawn_at = now or _now()
    step = _add_step(session, req, StepKind.WITHDRAWN, acting.actor, acting.member, remark=text)
    _audit(session, acting.actor, req, step)
    return req


# ------------------------------------------------------------------------------------------------ the daily job

Commit = Callable[[], None] | None


def close_resolved(
    session: Session,
    now: datetime | None = None,
    *,
    dry_run: bool = False,
    settings=None,
    commit: Commit = None,
) -> dict[str, int]:
    """Decision 23: every request resolved more than `GENERAL_REQUEST_REOPEN_DAYS` ago closes itself with a system
    step `auto_closed` and an audit row, in batches of 500; idempotent. `dry_run` counts and writes nothing."""
    now = now or _now()
    days = _settings(settings).general_request_reopen_days
    cutoff = now - timedelta(days=days)
    due = and_(GeneralRequest.status == Status.RESOLVED, GeneralRequest.resolved_at <= cutoff)
    counters = {"candidates": 0, "closed": 0, "failed": 0}
    if dry_run:
        counters["candidates"] = int(session.scalar(select(func.count(GeneralRequest.id)).where(due)) or 0)
        return counters
    system = Actor.system(SYSTEM)
    text = f"Closed automatically {days} days after it was resolved."
    last: tuple[datetime, uuid.UUID] | None = None
    while True:
        stmt = select(GeneralRequest.id, GeneralRequest.resolved_at).where(due)
        if last is not None:
            stmt = stmt.where(
                or_(
                    GeneralRequest.resolved_at > last[0],
                    and_(GeneralRequest.resolved_at == last[0], GeneralRequest.id > last[1]),
                )
            )
        rows = session.execute(
            stmt.order_by(GeneralRequest.resolved_at, GeneralRequest.id).limit(BATCH)
        ).all()
        if not rows:
            break
        last = (rows[-1][1], rows[-1][0])
        for rid, _ in rows:
            counters["candidates"] += 1
            try:
                with session.begin_nested():
                    req = session.get(GeneralRequest, rid)
                    session.execute(
                        select(GeneralRequest.id).where(GeneralRequest.id == rid).with_for_update()
                    )
                    session.refresh(req)
                    if _status(req) != Status.RESOLVED or req.resolved_at is None or req.resolved_at > cutoff:
                        continue
                    _close_alerts(
                        session, req, ("queue", "reply", "update", "head"), "closed automatically", None
                    )
                    req.status = Status.CLOSED
                    req.closed_at = now
                    step = _add_step(session, req, StepKind.AUTO_CLOSED, system, None, remark=text)
                    _audit(session, system, req, step)
                counters["closed"] += 1
            except Exception:  # noqa: BLE001 - one request's failure is counted and logged; the rest go on
                log.exception("general-requests: auto-close failed for %s", rid)
                counters["failed"] += 1
            if commit is not None:
                commit()
    return counters


def alert_heads(
    session: Session,
    now: datetime | None = None,
    *,
    dry_run: bool = False,
    settings=None,
    commit: Commit = None,
) -> dict[str, int]:
    """Decision 27: a department's request still open `GENERAL_REQUEST_HEAD_ALERT_DAYS` after its raise or latest
    reopen alerts the department's Head of Department once per open period. Nothing else moves: no status, level,
    `waiting_since` or handler alert changes. Each request in its own savepoint under `FOR UPDATE`; idempotent (the
    partial index and the `(request, period)` unique key). `dry_run` counts what would be alerted and writes nothing."""
    now = now or _now()
    days = _settings(settings).general_request_head_alert_days
    cutoff = now - timedelta(days=days)
    due = and_(
        GeneralRequest.status == Status.OPEN,
        GeneralRequest.head_alerted_at.is_(None),
        GeneralRequest.period_started_at <= cutoff,
    )
    counters = {
        "candidates": 0,
        "alerted": 0,
        "no_department": 0,
        "no_head": 0,
        "requester_is_head": 0,
        "failed": 0,
    }
    system = Actor.system(SYSTEM)
    text = f"Open for {days} days: the Head of Department has been alerted."
    last: tuple[datetime, uuid.UUID] | None = None
    while True:
        stmt = select(GeneralRequest.id, GeneralRequest.period_started_at).where(due)
        if last is not None:
            stmt = stmt.where(
                or_(
                    GeneralRequest.period_started_at > last[0],
                    and_(GeneralRequest.period_started_at == last[0], GeneralRequest.id > last[1]),
                )
            )
        rows = session.execute(
            stmt.order_by(GeneralRequest.period_started_at, GeneralRequest.id).limit(BATCH)
        ).all()
        if not rows:
            break
        last = (rows[-1][1], rows[-1][0])
        for rid, _ in rows:
            counters["candidates"] += 1
            try:
                with session.begin_nested():
                    outcome = _alert_one_head(
                        session, rid, now=now, cutoff=cutoff, dry_run=dry_run, system=system, text=text
                    )
                if outcome is not None:
                    counters[outcome] += 1
                    if outcome != "alerted":
                        log.info("general-requests: no head alert for %s (%s)", rid, outcome)
            except Exception:  # noqa: BLE001 - counted and logged; the rest go on
                log.exception("general-requests: head alert failed for %s", rid)
                counters["failed"] += 1
            if commit is not None and not dry_run:
                commit()
    return counters


def _alert_one_head(
    session: Session,
    rid: uuid.UUID,
    *,
    now: datetime,
    cutoff: datetime,
    dry_run: bool,
    system: Actor,
    text: str,
) -> str | None:
    req = session.get(GeneralRequest, rid)
    if not dry_run:
        session.execute(select(GeneralRequest.id).where(GeneralRequest.id == rid).with_for_update())
        session.refresh(req)
    if _status(req) != Status.OPEN or req.head_alerted_at is not None or req.period_started_at > cutoff:
        return None
    dept = session.get(Office, req.department_id) if req.department_id else None
    if dept is None:
        return "no_department"
    head = memberships.head_of(session, dept)
    head_user = session.get(User, head.user_id) if head is not None else None
    if head is None or head_user is None or not head_user.is_active:
        return "no_head"
    if head_user.id == req.requested_by_user_id:
        return "requester_is_head"
    if dry_run:
        return "alerted"
    period_seq = _period_seq(session, req)
    step = _add_step(session, req, StepKind.HEAD_ALERTED, system, None, remark=text)
    days_open = max(0, (now - req.period_started_at).days)
    alert = _raise(
        session,
        req,
        step,
        event="head",
        key=f"general_request:{req.id}:head:{period_seq}",
        office=dept,
        recipients=[head_user],
        data={
            "requester_name": req.actor_name,
            "requester_designation": req.actor_designation,
            "days_open": days_open,
            "level_label": LEVEL_LABELS[_level(req)],
        },
        now=now,
    )
    if alert is None:  # the head's login is active (checked above); a missing alert is a broken invariant
        raise RuntimeError("the head alert was not raised")
    session.add(
        GeneralRequestHeadAlert(
            request_id=req.id,
            step_id=step.id,
            period_seq=period_seq,
            head_user_id=head_user.id,
            head_membership_id=head.id,
            alert_id=alert.id,
        )
    )
    req.head_alerted_at = now
    session.flush()
    _audit(session, system, req, step, head_membership_id=str(head.id), days_open=days_open)
    return "alerted"


def run_daily(session: Session, now: datetime | None = None, *, settings=None, commit: Commit = None) -> dict:
    """The 05:20 IST job `general-requests-daily`: the auto-close, then the head alerts; one `job_runs` row with both
    counter sets."""
    from aslms.core.clock import today_ist

    now = now or _now()
    run = JobRun(job=JOB, run_date=today_ist(), started_at=now, counters={})
    session.add(run)
    session.flush()
    if commit is not None:
        commit()
    try:
        closed = close_resolved(session, now, settings=settings, commit=commit)
        heads = alert_heads(session, now, settings=settings, commit=commit)
    except Exception as exc:  # noqa: BLE001 - recorded on the run, then raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = _now()
        session.flush()
        raise
    counters = {"close_resolved": closed, "head_alerts": heads}
    run.counters = counters
    run.status = JobStatus.SUCCEEDED if not (closed["failed"] or heads["failed"]) else JobStatus.PARTIAL
    run.finished_at = _now()
    session.flush()
    return counters


# ------------------------------------------------------------------------------------------------ reading


def status_label(req: GeneralRequest) -> str:
    status = _status(req)
    if status == Status.OPEN:
        return LEVEL_LABELS[_level(req)]
    if status == Status.RESOLVED:
        return OUTCOME_LABELS[Outcome(req.outcome)] if req.outcome else "Resolved"
    return "Closed" if status == Status.CLOSED else "Withdrawn"


def _waiting_days(req: GeneralRequest, now: datetime) -> int | None:
    if _status(req) != Status.OPEN:
        return None
    return max(0, (now - req.waiting_since).days)


def _attachment_counts(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not ids:
        return {}
    return {
        rid: int(n)
        for rid, n in session.execute(
            select(GeneralRequestDocument.request_id, func.count())
            .where(GeneralRequestDocument.request_id.in_(ids))
            .group_by(GeneralRequestDocument.request_id)
        ).all()
    }


def _last_steps(session: Session, ids: list[uuid.UUID]) -> dict[uuid.UUID, GeneralRequestStep]:
    if not ids:
        return {}
    newest = (
        select(GeneralRequestStep.request_id, func.max(GeneralRequestStep.seq).label("seq"))
        .where(GeneralRequestStep.request_id.in_(ids))
        .group_by(GeneralRequestStep.request_id)
        .subquery()
    )
    rows = session.scalars(
        select(GeneralRequestStep).join(
            newest,
            and_(
                GeneralRequestStep.request_id == newest.c.request_id, GeneralRequestStep.seq == newest.c.seq
            ),
        )
    ).all()
    return {s.request_id: s for s in rows}


def _offices(session: Session, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, Office]:
    ids = {i for i in ids if i is not None}
    if not ids:
        return {}
    return {o.id: o for o in session.scalars(select(Office).where(Office.id.in_(ids))).all()}


def items(
    session: Session, rows: list[GeneralRequest], *, now: datetime | None = None
) -> list[dict[str, Any]]:
    now = now or _now()
    ids = [r.id for r in rows]
    labels = _kind_labels(session)
    counts = _attachment_counts(session, ids)
    lasts = _last_steps(session, ids)
    offices = _offices(session, {r.department_id for r in rows})
    out = []
    for r in rows:
        kind = GeneralRequestKind(r.kind).value
        dept = offices.get(r.department_id) if r.department_id else None
        last = lasts.get(r.id)
        out.append(
            {
                "ref_no": r.ref_no,
                "kind": kind,
                "kind_label": labels.get(kind, kind),
                "subject": r.subject,
                "status": _status(r).value,
                "level": _level(r).value,
                "status_label": status_label(r),
                "department": {"code": dept.code, "name": dept.name} if dept else None,
                "requester": {
                    "name": r.actor_name,
                    "designation": r.actor_designation,
                    "office_code": r.actor_office_code,
                },
                "created_at": r.created_at,
                "waiting_since": r.waiting_since,
                "waiting_days": _waiting_days(r, now),
                "last_step": {
                    "kind": StepKind(last.kind).value,
                    "kind_label": STEP_LABELS[StepKind(last.kind)],
                    "at": last.created_at,
                    "actor_name": None if last.actor_user_id is None else last.actor_name,
                }
                if last is not None
                else None,
                "send_back_count": int(r.send_back_count or 0),
                "outcome": Outcome(r.outcome).value if r.outcome else None,
                "attachments": counts.get(r.id, 0),
            }
        )
    return out


def _step_note(req: GeneralRequest, step: GeneralRequestStep) -> str | None:
    """The fixed line shown under the `raised` step when the request went straight to the Super Administrator (a
    request routed for want of a handler was raised to the department level and carries its own `routed` step)."""
    if StepKind(step.kind) != StepKind.RAISED or step.to_level != Level.STATE:
        return None
    if req.department_id is None:
        return NOTES["no_department"] if req.requested_by_membership_id is not None else NOTES["no_office"]
    return NOTES["raised_by_admin"]


def _case_out(session: Session, user: User | Member, req: GeneralRequest) -> dict[str, Any] | None:
    if req.case_id is None:
        return None
    from aslms.services import visibility

    case = session.get(Case, req.case_id)
    if case is None or not visibility.can_view_case(session, user, case):
        return {"hidden": True, "ref_no": None, "case_no_text": None, "title": None}
    parties = " v ".join(p for p in (case.petitioner_summary, case.respondent_summary) if p)
    return {
        "hidden": False,
        "ref_no": case.ref_no,
        "case_no_text": case.case_no_text,
        "title": parties or case.case_no_text or case.cnr or case.ref_no,
    }


def detail(
    session: Session, user: User | Member, req: GeneralRequest, *, now: datetime | None = None, settings=None
) -> dict[str, Any]:
    """`GeneralRequestDetailOut`: the item, the description and details, the linked case by the reader's own
    visibility, the whole track with its documents, the documents, the reopen deadline, the number to send as
    `expected_seq` and the actions this caller may take."""
    now = now or _now()
    out = items(session, [req], now=now)[0]
    steps = list(
        session.scalars(
            select(GeneralRequestStep)
            .where(GeneralRequestStep.request_id == req.id)
            .order_by(GeneralRequestStep.seq)
        ).all()
    )
    docs = session.execute(
        select(Document, GeneralRequestDocument)
        .join(GeneralRequestDocument, GeneralRequestDocument.document_id == Document.id)
        .where(GeneralRequestDocument.request_id == req.id)
        .order_by(GeneralRequestDocument.created_at, Document.ref_no)
    ).all()
    seq_of = {s.id: s.seq for s in steps}
    attachments = [
        {
            "ref_no": d.ref_no,
            "filename": d.original_filename,
            "mime": d.mime,
            "size_bytes": d.size_bytes,
            "step_seq": seq_of.get(link.step_id),
            "uploaded_by": link.actor_name,
            "at": link.created_at,
        }
        for d, link in docs
    ]
    by_step: dict[int | None, list[dict[str, Any]]] = {}
    for a in attachments:
        by_step.setdefault(a["step_seq"], []).append(a)
    track = []
    for s in steps:
        kind = StepKind(s.kind)
        system = s.actor_user_id is None and kind in (
            StepKind.ROUTED,
            StepKind.AUTO_CLOSED,
            StepKind.HEAD_ALERTED,
        )
        track.append(
            {
                "seq": s.seq,
                "kind": kind.value,
                "kind_label": STEP_LABELS[kind],
                "from_level": s.from_level.value if s.from_level else None,
                "to_level": s.to_level.value if s.to_level else None,
                "status_after": Status(s.status_after).value,
                "outcome": s.outcome.value if s.outcome else None,
                "remark": s.remark,
                "note": _step_note(req, s),
                "actor": {"system": True, "name": None, "designation": None, "office_code": None}
                if system
                else {
                    "system": False,
                    "name": s.actor_name,
                    "designation": s.actor_designation,
                    "office_code": s.actor_office_code,
                },
                "at": s.created_at,
                "attachments": by_step.get(s.seq, []),
            }
        )
    actions = allowed_actions(session, user, req, now=now, settings=settings)
    head_view = (
        not _is_requester(user, req)
        and not sees_all(session, user)
        and req.department_id not in _handle_departments(session, user)
    )
    out.update(
        {
            "description": req.description,
            "details": req.details,
            "case": _case_out(session, user, req),
            "steps": track,
            "attachments": attachments,
            "reopen_until": _reopen_until(req, settings),
            "expected_seq": track_seq(session, req),
            "actions": actions,
            "head_view": head_view,
            "reopen_count": int(req.reopen_count or 0),
        }
    )
    return out


def _page(page: Any, page_size: Any) -> tuple[int, int]:
    try:
        p = max(1, int(page or 1))
        size = max(1, min(int(page_size or 25), 100))
    except (TypeError, ValueError) as exc:
        raise GeneralRequestError("bad_field", "page and page_size are numbers") from exc
    return p, size


SORT = ls.SortSpec(
    keys={
        "raised": ls.SortKey("raised", (GeneralRequest.created_at,), "date", "desc"),
        "waiting": ls.SortKey("waiting", (GeneralRequest.waiting_since,), "date", "asc"),
        "subject": ls.SortKey("subject", (GeneralRequest.subject,), "text", "asc"),
        "ref": ls.SortKey("ref", (GeneralRequest.ref_no,), "text", "asc"),
        "kind": ls.SortKey("kind", (GeneralRequest.kind,), "text", "asc"),
        "send_backs": ls.SortKey("send_backs", (GeneralRequest.send_back_count,), "number", "desc"),
    },
    default=(GeneralRequest.created_at.desc(), GeneralRequest.id.desc()),
    tiebreak=GeneralRequest.id,
)
QUEUE_SORT = ls.SortSpec(
    keys=SORT.keys, default=(GeneralRequest.waiting_since.asc(),), tiebreak=GeneralRequest.id
)


def _common_filters(
    stmt, session: Session, *, kind: str | None, q: str | None, department: str | None = None
):
    if kind:
        stmt = stmt.where(GeneralRequest.kind == _kind_filter(kind))
    if department:
        from aslms.services.offices import find_office

        d = find_office(session, department)
        stmt = stmt.where(GeneralRequest.department_id == (d.id if d else None)) if d else stmt.where(false())
    lq = list_search.parse(q)
    if lq is not None:
        stmt = stmt.where(
            list_search.condition(
                lq,
                text=[GeneralRequest.ref_no, GeneralRequest.subject, GeneralRequest.actor_name],
                timestamps=[GeneralRequest.created_at],
            )
        )
    return stmt


def _kind_filter(kind: str) -> GeneralRequestKind:
    try:
        return GeneralRequestKind(kind.strip().lower())
    except ValueError as exc:
        raise GeneralRequestError("bad_field", f"unknown kind {kind!r}") from exc


def _status_filter(status: str | None) -> list[Status] | None:
    if status in (None, "", "all"):
        return None
    try:
        return [Status(status.strip().lower())]
    except ValueError as exc:
        raise GeneralRequestError("bad_field", f"unknown status {status!r}") from exc


def _paged(
    session: Session, stmt, spec: ls.SortSpec, sort: str | None, dir: str | None, page, page_size, now
):  # noqa: A002
    chosen = ls.parse(spec, sort, dir)
    p, size = _page(page, page_size)
    total = int(session.scalar(select(func.count()).select_from(stmt.subquery())) or 0)
    rows = list(
        session.scalars(stmt.order_by(*ls.order_by(spec, chosen)).limit(size).offset((p - 1) * size)).all()
    )
    return {"items": items(session, rows, now=now), "total": total, "page": p}


def list_mine(
    session: Session,
    user: User,
    *,
    status: str | None = None,
    kind: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    dir: str | None = None,  # noqa: A002
    page: Any = 1,
    page_size: Any = 25,
    now: datetime | None = None,
) -> dict[str, Any]:
    """`GET /requests/mine`: the caller's own requests (by login, whatever their memberships now), newest first."""
    stmt = select(GeneralRequest).where(GeneralRequest.requested_by_user_id == user.id)
    statuses = _status_filter(status)
    if statuses:
        stmt = stmt.where(GeneralRequest.status.in_(statuses))
    stmt = _common_filters(stmt, session, kind=kind, q=q)
    return _paged(session, stmt, SORT, sort, dir, page, page_size, now or _now())


def mine_counts(session: Session, user: User) -> dict[str, int]:
    """`GET /requests/mine/counts`: open requests and resolved ones waiting for Close or Reopen (the sidebar count)."""
    rows = dict(
        session.execute(
            select(GeneralRequest.status, func.count())
            .where(
                GeneralRequest.requested_by_user_id == user.id,
                GeneralRequest.status.in_([Status.OPEN, Status.RESOLVED]),
            )
            .group_by(GeneralRequest.status)
        ).all()
    )
    return {"open": int(rows.get(Status.OPEN, 0)), "resolved_waiting": int(rows.get(Status.RESOLVED, 0))}


@dataclass(frozen=True)
class QueueScope:
    state: bool
    departments: tuple[uuid.UUID, ...]


def queue_scope(session: Session, user: User) -> QueueScope:
    if sees_all(session, user):
        return QueueScope(True, ())
    depts = tuple(dict.fromkeys(_handle_departments(session, user)))
    if not depts:
        raise Forbidden("requests.handle or admin.requests is not enabled for you")
    return QueueScope(False, depts)


def _tab_condition(scope: QueueScope, tab: str) -> ColumnElement[bool]:
    done = GeneralRequest.status.in_([Status.RESOLVED, Status.CLOSED, Status.WITHDRAWN])
    is_open = GeneralRequest.status == Status.OPEN
    if scope.state:
        conds = {
            "waiting": and_(is_open, GeneralRequest.level == Level.STATE),
            "departments": and_(is_open, GeneralRequest.level == Level.DEPARTMENT),
            "done": done,
        }
    else:
        mine = GeneralRequest.department_id.in_(scope.departments)
        conds = {
            "waiting": and_(mine, is_open, GeneralRequest.level == Level.DEPARTMENT),
            "forwarded": and_(mine, is_open, GeneralRequest.level == Level.STATE),
            "done": and_(mine, done),
        }
    if tab not in conds:
        raise GeneralRequestError("bad_field", "tab is one of " + ", ".join(conds))
    return conds[tab]


def queue(
    session: Session,
    user: User,
    *,
    tab: str = "waiting",
    kind: str | None = None,
    department: str | None = None,
    status: str | None = None,
    waiting_over_days: Any = None,
    q: str | None = None,
    sort: str | None = None,
    dir: str | None = None,  # noqa: A002
    page: Any = 1,
    page_size: Any = 25,
    now: datetime | None = None,
) -> dict[str, Any]:
    """`GET /admin/requests`: the handler's queue tabs. Department handlers: `waiting` (with the department),
    `forwarded` (with the Super Administrator), `done`; the Super Administrator: `waiting` (State level),
    `departments` (with departments), `done`. Oldest waiting first."""
    now = now or _now()
    scope = queue_scope(session, user)
    stmt = select(GeneralRequest).where(_tab_condition(scope, (tab or "waiting").strip().lower()))
    statuses = _status_filter(status)
    if statuses:
        stmt = stmt.where(GeneralRequest.status.in_(statuses))
    if waiting_over_days not in (None, ""):
        try:
            n = int(waiting_over_days)
        except (TypeError, ValueError) as exc:
            raise GeneralRequestError("bad_field", "waiting_over_days is a number of days") from exc
        if n < 0:
            raise GeneralRequestError("bad_field", "waiting_over_days is a number of days")
        stmt = stmt.where(
            GeneralRequest.status == Status.OPEN, GeneralRequest.waiting_since <= now - timedelta(days=n)
        )
    stmt = _common_filters(stmt, session, kind=kind, q=q, department=department)
    return _paged(session, stmt, QUEUE_SORT, sort, dir, page, page_size, now)


def counts(session: Session, user: User, *, now: datetime | None = None) -> dict[str, Any]:
    """`GET /admin/requests/counts`: the caller's waiting queue with the 3-day and 7-day marks, by kind, and for the
    Super Administrator by department and the departments without an active handler that have requests waiting."""
    now = now or _now()
    scope = queue_scope(session, user)
    waiting = _tab_condition(scope, "waiting")

    def n(*extra) -> int:
        return int(session.scalar(select(func.count(GeneralRequest.id)).where(waiting, *extra)) or 0)

    labels = _kind_labels(session)
    by_kind = [
        {
            "code": GeneralRequestKind(k).value,
            "label": labels.get(GeneralRequestKind(k).value, k),
            "count": int(c),
        }
        for k, c in session.execute(
            select(GeneralRequest.kind, func.count()).where(waiting).group_by(GeneralRequest.kind)
        ).all()
    ]
    out: dict[str, Any] = {
        "waiting": n(),
        "waiting_over_3_days": n(GeneralRequest.waiting_since <= now - timedelta(days=WAITING_MARKS[0])),
        "waiting_over_7_days": n(GeneralRequest.waiting_since <= now - timedelta(days=WAITING_MARKS[1])),
        "by_kind": sorted(by_kind, key=lambda x: x["label"]),
        "by_department": [],
        "departments_without_handler": [],
    }
    if scope.state:
        rows = session.execute(
            select(Office.code, Office.name, func.count(GeneralRequest.id))
            .join(Office, Office.id == GeneralRequest.department_id)
            .where(waiting)
            .group_by(Office.code, Office.name)
            .order_by(Office.code)
        ).all()
        out["by_department"] = [{"code": c, "name": nm, "count": int(k)} for c, nm, k in rows]
        stranded = session.execute(
            select(Office, func.count(GeneralRequest.id))
            .join(Office, Office.id == GeneralRequest.department_id)
            .where(GeneralRequest.status == Status.OPEN, GeneralRequest.level == Level.DEPARTMENT)
            .group_by(Office.id)
            .order_by(Office.code)
        ).all()
        out["departments_without_handler"] = [
            {"code": o.code, "name": o.name, "count": int(k)}
            for o, k in stranded
            if not department_handlers(session, o)
        ]
    return out


def open_document(
    session: Session,
    actor: Actor,
    user: User,
    ref: str,
    doc_ref: str,
    *,
    store,
    disposition: str = "attachment",
):
    """`GET /requests/{ref}/attachments/{doc}/file`: a document of a request the caller may see, audited as
    `document.downloaded`."""
    from aslms.services import documents
    from aslms.services.filetypes import INLINE_MIMES
    from aslms.services.storage import EXT_FOR_MIME

    req = get(session, user, ref)
    disposition = (disposition or "attachment").strip().lower()
    if disposition not in ("inline", "attachment"):
        raise GeneralRequestError("bad_field", "disposition must be inline or attachment")
    try:
        doc = documents.resolve_document_ref(session, doc_ref)
    except LookupError as exc:
        raise RequestNotFound("document") from exc
    linked = session.scalar(
        select(GeneralRequestDocument.id).where(
            GeneralRequestDocument.request_id == req.id, GeneralRequestDocument.document_id == doc.id
        )
    )
    if linked is None:
        raise RequestNotFound("document")
    if disposition == "inline" and doc.mime not in INLINE_MIMES:
        raise GeneralRequestError(
            "inline_not_supported", "inline viewing is offered for PDF, JPEG and PNG only"
        )
    path = store.path(doc.storage_key)
    if not path.is_file():
        raise documents.FileMissing(f"the stored file of {doc.ref_no or doc.id} is missing")
    member = access.primary_member(session, user)
    write_audit(
        session,
        access.actor_as(actor, member),
        "document.downloaded",
        "document",
        doc.id,
        after={
            "ref_no": doc.ref_no,
            "disposition": disposition,
            "original_filename": doc.original_filename,
            "request_ref": req.ref_no,
        },
    )
    name = (
        doc.original_filename
        or f"{(doc.ref_no or str(doc.id)).replace('/', '-')}.{EXT_FOR_MIME.get(doc.mime, 'bin')}"
    )
    return documents.ServedFile(path, doc.mime, documents.safe_filename(name), doc.size_bytes, disposition)


def waiting_list(
    session: Session, *, department: str | None = None, now: datetime | None = None
) -> list[dict]:
    """`aslms general-requests list --waiting`: every open request with its age, oldest first (read-only)."""
    now = now or _now()
    stmt = select(GeneralRequest).where(GeneralRequest.status == Status.OPEN)
    stmt = _common_filters(stmt, session, kind=None, q=None, department=department)
    rows = list(session.scalars(stmt.order_by(GeneralRequest.waiting_since, GeneralRequest.id)).all())
    return items(session, rows, now=now)
