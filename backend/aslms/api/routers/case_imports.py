"""Bulk entry from an Excel sheet (design `manual-case-entry`, round 6, decision 49, "API").

Every route needs `cases.enter_bulk` (Enter Cases From a Sheet); the writes also need `cases.enter` in the acting
department's membership, because each row applied is a claim made as the form makes it. An import is read only by
its department's `cases.enter_bulk` holders and the Super Administrator (404 otherwise). The sheet is scanned by
ClamAV before it is read and never stored. No route calls the court: Check the Court Records only queues."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, get_scanner, get_session, require
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import access, case_import
from aslms.services import ownership as own
from aslms.services.scanner import Scanner
from aslms.services.workflow_common import WorkflowError

router = APIRouter(tags=["case-entries"])
bulk = require(Permission.CASES_ENTER_BULK)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ERRORS: dict[int | str, dict] = {
    400: {"model": schemas.ErrorOut},
    403: {"model": schemas.ErrorOut},
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
}
HANDLED = (WorkflowError, access.Forbidden, own.OwnershipError, case_import.NoSuchImport)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, case_import.NoSuchImport):
        return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found", "message": "no such import"})
    if isinstance(exc, case_import.FingerprintChanged):
        return HTTPException(
            exc.http_status, {"code": exc.code, "message": str(exc), "fingerprint": exc.fingerprint}
        )
    if isinstance(exc, WorkflowError):
        return HTTPException(exc.http_status, {"code": exc.code, "message": str(exc)})
    if isinstance(exc, access.Forbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, {"code": exc.code, "message": str(exc)})
    if isinstance(exc, own.OfficeRequired):
        return HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "office_required", "message": str(exc), "candidates": exc.candidates},
        )
    if isinstance(exc, own.OwnershipError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "bad_field", "message": str(exc)})
    raise exc


@router.get("/case-entries/imports", response_model=schemas.CaseImportListOut, responses=ERRORS)
def list_imports(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(bulk),
) -> schemas.CaseImportListOut:
    """The sheets of the caller's departments (every one for the Super Administrator), newest first."""
    items, total = case_import.list_imports(session, user, limit=limit, offset=offset)
    return schemas.CaseImportListOut(
        items=[schemas.CaseImportOut(**case_import.import_brief(session, i)) for i in items], total=total
    )


@router.get(
    "/case-entries/imports/template",
    responses={200: {"content": {XLSX: {}}}, 403: {"model": schemas.ErrorOut}},
    response_class=Response,
)
def template(session: Session = Depends(get_session), user: User = Depends(bulk)) -> Response:
    """The template workbook: the Cases sheet's header row, How to Fill and the court list. No case data."""
    return Response(
        content=case_import.template(session),
        media_type=XLSX,
        headers={"Content-Disposition": 'attachment; filename="ASLMS_Case_Entry_Sheet.xlsx"'},
    )


@router.post(
    "/case-entries/imports",
    response_model=schemas.CaseImportOut,
    status_code=status.HTTP_201_CREATED,
    responses={
        **ERRORS,
        413: {"model": schemas.ErrorOut},
        422: {"model": schemas.ErrorOut},
        503: {"model": schemas.ErrorOut},
    },
)
def check(
    request: Request,
    file: UploadFile = File(...),
    office_code: str | None = Form(None),
    session: Session = Depends(get_session),
    user: User = Depends(bulk),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.CaseImportOut:
    """Check: the sheet scanned, read in memory and every row checked, with no court call; never stored."""
    settings = request.app.state.settings
    max_bytes = settings.case_import_max_bytes
    data = file.file.read(max_bytes + 1)
    actor = actor_of(request, user, session)
    try:
        imp = case_import.check(
            session,
            actor,
            user,
            data=data,
            file_name=file.filename or "",
            settings=settings,
            scanner=scanner,
            office_code=office_code,
        )
    except case_import.ImportRefused as exc:
        if getattr(exc, "audited", False):
            session.commit()  # the refusal's audit row survives the error
        raise _http(exc) from exc
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseImportOut(**case_import.import_brief(session, imp))


@router.get("/case-entries/imports/{import_id}", response_model=schemas.CaseImportDetailOut, responses=ERRORS)
def detail(
    import_id: uuid.UUID,
    state: list[str] | None = Query(None, description="row states to list (repeat the parameter)"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(bulk),
) -> schemas.CaseImportDetailOut:
    """The sheet's status, counts, fingerprint and rows (paged, filtered by state) for the review."""
    try:
        imp = case_import.get_import(session, user, import_id)
        out = case_import.import_detail(session, imp, states=state, limit=limit, offset=offset)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseImportDetailOut(**out)


@router.post(
    "/case-entries/imports/{import_id}/lookups", response_model=schemas.CaseImportLookupsOut, responses=ERRORS
)
def lookups(
    import_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(bulk),
) -> schemas.CaseImportLookupsOut:
    """Check the Court Records: the rows' court lookups queued within the hourly limits; nothing is called here."""
    actor = actor_of(request, user, session)
    try:
        out = case_import.start_lookups(session, actor, user, import_id, settings=request.app.state.settings)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseImportLookupsOut(**out)


@router.post(
    "/case-entries/imports/{import_id}/apply", response_model=schemas.CaseImportAppliedOut, responses=ERRORS
)
def apply(
    import_id: uuid.UUID,
    body: schemas.CaseImportApplyIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(bulk),
) -> schemas.CaseImportAppliedOut:
    """Apply with the fingerprint: each row saved and claimed as the form does it, in one audited transaction."""
    actor = actor_of(request, user, session)
    try:
        result = case_import.apply(
            session,
            actor,
            user,
            import_id,
            expect=body.expect,
            confirm=body.confirm,
            settings=request.app.state.settings,
        )
    except (case_import.FingerprintChanged, case_import.LookupsPending) as exc:
        session.commit()  # the refreshed row states and fingerprint, so the review shows the new plan
        raise _http(exc) from exc
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseImportAppliedOut(
        import_id=result.imp.id, status=result.imp.status.value, counts=result.counts
    )
