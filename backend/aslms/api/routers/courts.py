"""Courts and Forums (design `manual-case-entry`, round 2, row 294 `courts-and-forums`).

`/reference/courts*` serve the pickers of every signed-in person (court master data, no NAPIX call);
`/admin/courts*` and `/admin/case-types*` are the Super Administrator's (`admin.courts`, reserved), loading a NAPIX
court's case types also with `admin.masters_sync`. Every write is audited by `services/courts_admin.py`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, current_user, get_session, require, require_any
from aslms.api.errors import detail
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import courts_admin
from aslms.services.courts_admin import CourtsError

router = APIRouter(tags=["courts"])
admin = require(Permission.ADMIN_COURTS)
loader = require_any(Permission.ADMIN_COURTS, Permission.ADMIN_MASTERS_SYNC)

ERRORS = {400: {"model": schemas.ErrorOut}, 403: {"model": schemas.ErrorOut}}
WRITE_ERRORS = {**ERRORS, 404: {"model": schemas.ErrorOut}, 409: {"model": schemas.ErrorOut}}


def _http(exc: CourtsError) -> HTTPException:
    return HTTPException(exc.http_status, detail(exc.code, str(exc), **exc.extra))


# ------------------------------------------------------------------------------------------------ pickers


@router.get("/reference/courts", response_model=schemas.CourtsOut, responses=ERRORS)
def reference_courts(
    level: str | None = Query(None, description="hc, dc, sc, tribunal or other"),
    family: str | None = Query(None, description="hc, dc or none"),
    district: uuid.UUID | None = Query(None, description="a district's id"),
    q: str | None = Query(None, max_length=100),
    active: bool = True,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> dict:
    try:
        items = courts_admin.reference_courts(
            session, level=level, family=family, district_id=district, q=q, active=active
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    return {"items": items}


@router.get(
    "/reference/courts/{court_id}/case-types",
    response_model=schemas.CourtCaseTypesOut,
    responses={**ERRORS, 404: {"model": schemas.ErrorOut}},
)
def reference_court_case_types(
    court_id: uuid.UUID,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> dict:
    try:
        return courts_admin.court_case_types(session, courts_admin.get_court(session, court_id))
    except CourtsError as exc:
        raise _http(exc) from exc


# ------------------------------------------------------------------------------------------------ administration


@router.get("/admin/courts", response_model=schemas.CourtsPageOut, responses=ERRORS)
def list_courts(
    level: str | None = Query(None, description="hc, dc, sc, tribunal or other"),
    family: str | None = Query(None, description="hc, dc or none"),
    district: uuid.UUID | None = Query(None, description="a district's id"),
    q: str | None = Query(None, max_length=100),
    active: bool | None = Query(None, description="omit for active and inactive rows"),
    limit: int = Query(courts_admin.PAGE_DEFAULT, ge=1, le=courts_admin.PAGE_MAX),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        return courts_admin.list_courts(
            session,
            level=level,
            family=family,
            district_id=district,
            q=q,
            active=active,
            limit=limit,
            offset=offset,
        )
    except CourtsError as exc:
        raise _http(exc) from exc


@router.post(
    "/admin/courts",
    response_model=schemas.CourtAdminOut,
    status_code=status.HTTP_201_CREATED,
    responses=WRITE_ERRORS,
)
def create_forum(
    body: schemas.ForumIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        court = courts_admin.create_forum(
            session,
            actor_of(request, user, session),
            name=body.name,
            level=body.level,
            ref_code=body.ref_code,
            short_name=body.short_name,
            place=body.place,
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.court_row(session, court)
    return row


@router.patch("/admin/courts/{court_id}", response_model=schemas.CourtAdminOut, responses=WRITE_ERRORS)
def update_forum(
    court_id: uuid.UUID,
    body: schemas.ForumPatchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    kw = {k: getattr(body, k) for k in body.model_fields_set}
    try:
        court = courts_admin.update_forum(session, actor_of(request, user, session), court_id, **kw)
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.court_row(session, court)
    return row


@router.post(
    "/admin/courts/{court_id}/deactivate", response_model=schemas.CourtAdminOut, responses=WRITE_ERRORS
)
def deactivate_forum(
    court_id: uuid.UUID,
    body: schemas.CourtReasonIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        court = courts_admin.deactivate_forum(
            session, actor_of(request, user, session), court_id, body.reason
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.court_row(session, court)
    return row


@router.post(
    "/admin/courts/{court_id}/reactivate", response_model=schemas.CourtAdminOut, responses=WRITE_ERRORS
)
def reactivate_forum(
    court_id: uuid.UUID,
    body: schemas.CourtReasonIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        court = courts_admin.reactivate_forum(
            session, actor_of(request, user, session), court_id, body.reason
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.court_row(session, court)
    return row


@router.get(
    "/admin/courts/{court_id}/case-types",
    response_model=schemas.CourtCaseTypesOut,
    responses={**ERRORS, 404: {"model": schemas.ErrorOut}},
)
def admin_case_types(
    court_id: uuid.UUID,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        return courts_admin.court_case_types(
            session, courts_admin.get_court(session, court_id), active_only=False
        )
    except CourtsError as exc:
        raise _http(exc) from exc


@router.post(
    "/admin/courts/{court_id}/case-types",
    response_model=schemas.CourtCaseTypeOut,
    status_code=status.HTTP_201_CREATED,
    responses=WRITE_ERRORS,
)
def create_case_type(
    court_id: uuid.UUID,
    body: schemas.ForumCaseTypeIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    try:
        ct = courts_admin.create_case_type(
            session,
            actor_of(request, user, session),
            court_id,
            short_name=body.short_name,
            full_name=body.full_name,
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.type_row(ct)
    return row


@router.patch("/admin/case-types/{type_id}", response_model=schemas.CourtCaseTypeOut, responses=WRITE_ERRORS)
def update_case_type(
    type_id: uuid.UUID,
    body: schemas.ForumCaseTypePatchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    kw = {k: getattr(body, k) for k in body.model_fields_set}
    try:
        ct = courts_admin.update_case_type(session, actor_of(request, user, session), type_id, **kw)
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.type_row(ct)
    return row


def _set_type_active(
    request: Request, session: Session, user: User, type_id: uuid.UUID, active: bool, reason: str | None
) -> dict:
    try:
        ct = courts_admin.set_case_type_active(
            session, actor_of(request, user, session), type_id, active, reason
        )
    except CourtsError as exc:
        raise _http(exc) from exc
    row = courts_admin.type_row(ct)
    return row


@router.post(
    "/admin/case-types/{type_id}/deactivate", response_model=schemas.CourtCaseTypeOut, responses=WRITE_ERRORS
)
def deactivate_case_type(
    type_id: uuid.UUID,
    request: Request,
    body: schemas.CaseTypeReasonIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    return _set_type_active(request, session, user, type_id, False, body.reason if body else None)


@router.post(
    "/admin/case-types/{type_id}/reactivate", response_model=schemas.CourtCaseTypeOut, responses=WRITE_ERRORS
)
def reactivate_case_type(
    type_id: uuid.UUID,
    request: Request,
    body: schemas.CaseTypeReasonIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(admin),
) -> dict:
    return _set_type_active(request, session, user, type_id, True, body.reason if body else None)


@router.post(
    "/admin/courts/{court_id}/load-case-types",
    response_model=schemas.LoadCaseTypesOut,
    responses=WRITE_ERRORS,
)
def load_case_types(
    court_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(loader),
) -> dict:
    try:
        out = courts_admin.queue_case_types(session, actor_of(request, user, session), court_id)
    except CourtsError as exc:
        raise _http(exc) from exc
    return out
