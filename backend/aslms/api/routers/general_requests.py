"""`/requests/*` and `/admin/requests/*`: general requests (design `general-requests`, "API"). Any signed-in login
raises and reads its own requests; the department's handlers (`requests.handle`) and the Super Administrator
(`admin.requests`) work the queue. Every read applies `general_requests.visible_condition`; a request the caller may not
see answers 404. Every action carries `expected_seq` (409 `request_changed` when the request moved on).

Raising is multipart: the `request` form field holds the JSON `{kind, subject, description, details?, case_ref?,
membership_id?}` and `files` the uploaded parts (at most 5). Remark, Forward, Send Back, Resolve and Reopen are
multipart too (`expected_seq`, `remark`, `outcome` for Resolve, and `files`); Take, Close and Withdraw take JSON."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, current_user, get_scanner, get_session, require_any
from aslms.api.errors import HANDLED, http_error, list_error
from aslms.api.routers.documents import _serve
from aslms.api.routers.tickets import _read, _upload_http
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import general_requests as gr
from aslms.services.admin_files import IncomingFile
from aslms.services.documents import FileMissing, UploadRefused
from aslms.services.list_search import ListSearchError
from aslms.services.list_sort import ListSortError
from aslms.services.scanner import Scanner
from aslms.services.storage import LocalStore

router = APIRouter(prefix="/requests", tags=["requests"])
admin_router = APIRouter(prefix="/admin/requests", tags=["requests"])
handlers = require_any(Permission.REQUESTS_HANDLE, Permission.ADMIN_REQUESTS)


def _uploads(request: Request, files: list[UploadFile] | None, scanner: Scanner) -> gr.Uploads:
    settings = request.app.state.settings
    max_bytes = settings.upload_max_bytes
    return gr.Uploads(
        files=[IncomingFile(data=_read(up, max_bytes), filename=up.filename or "") for up in files or []],
        scanner=scanner,
        store=LocalStore(settings.storage_dir),
        max_bytes=max_bytes,
    )


def _detail(session: Session, user: User, req) -> schemas.GeneralRequestDetailOut:
    return schemas.GeneralRequestDetailOut(**gr.detail(session, user, req))


def _act(session: Session, user: User, fn, *args, **kwargs) -> schemas.GeneralRequestDetailOut:
    """Runs one action and answers the request page; an audited upload refusal is committed before answering."""
    try:
        req = fn(*args, **kwargs)
    except UploadRefused as exc:
        if exc.audited:
            session.commit()  # the refusal's audit row survives; nothing else was written
        raise _upload_http(exc) from exc
    except HANDLED as exc:
        raise http_error(exc) from exc
    return _detail(session, user, req)


# ------------------------------------------------------------------------------------------------ the requester


@router.get("/kinds", response_model=schemas.GeneralRequestKindsOut)
def request_kinds(
    session: Session = Depends(get_session), user: User = Depends(current_user)
) -> schemas.GeneralRequestKindsOut:
    return schemas.GeneralRequestKindsOut(items=gr.kinds(session))


@router.get("/routing", response_model=schemas.GeneralRequestRoutingOut)
def request_routing(
    membership_id: str | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.GeneralRequestRoutingOut:
    try:
        return schemas.GeneralRequestRoutingOut(**gr.routing(session, user, membership_id))
    except HANDLED as exc:
        raise http_error(exc) from exc


@router.post("", status_code=status.HTTP_201_CREATED, response_model=schemas.GeneralRequestDetailOut)
def raise_request(
    request: Request,
    body: str = Form(..., alias="request"),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    try:
        raw = json.loads(body)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"code": "bad_field", "message": "request is not JSON"}
        ) from exc
    if not isinstance(raw, dict):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, {"code": "bad_field", "message": "request is an object"}
        )
    unknown = set(raw) - {"kind", "subject", "description", "details", "case_ref", "membership_id"}
    if unknown:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "bad_field", "message": "unknown fields: " + ", ".join(sorted(unknown))},
        )
    uploads = _uploads(request, files, scanner)
    return _act(
        session,
        user,
        gr.raise_request,
        session,
        actor_of(request, user, session),
        user,
        kind=raw.get("kind"),
        subject=raw.get("subject"),
        description=raw.get("description"),
        details=raw.get("details"),
        case_ref=raw.get("case_ref"),
        membership_id=raw.get("membership_id"),
        uploads=uploads,
    )


@router.get("/mine", response_model=schemas.GeneralRequestListOut)
def my_requests(
    status_: str | None = Query(None, alias="status"),
    kind: str | None = None,
    q: str | None = None,
    sort: str | None = None,
    dir: str | None = None,  # noqa: A002
    page: int = 1,
    page_size: int = 25,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.GeneralRequestListOut:
    try:
        out = gr.list_mine(
            session, user, status=status_, kind=kind, q=q, sort=sort, dir=dir, page=page, page_size=page_size
        )
    except (ListSortError, ListSearchError) as exc:
        raise list_error(exc) from exc
    except HANDLED as exc:
        raise http_error(exc) from exc
    return schemas.GeneralRequestListOut(**out)


@router.get("/mine/counts", response_model=schemas.GeneralRequestMineCountsOut)
def my_request_counts(
    session: Session = Depends(get_session), user: User = Depends(current_user)
) -> schemas.GeneralRequestMineCountsOut:
    return schemas.GeneralRequestMineCountsOut(**gr.mine_counts(session, user))


@router.get("/{ref}", response_model=schemas.GeneralRequestDetailOut)
def get_request(
    ref: str, session: Session = Depends(get_session), user: User = Depends(current_user)
) -> schemas.GeneralRequestDetailOut:
    try:
        req = gr.get(session, user, ref)
    except HANDLED as exc:
        raise http_error(exc) from exc
    return _detail(session, user, req)


# ------------------------------------------------------------------------------------------------ the steps


@router.post("/{ref}/remarks", response_model=schemas.GeneralRequestDetailOut)
def add_remark(
    ref: str,
    request: Request,
    expected_seq: int = Form(...),
    remark: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.add_remark,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=expected_seq,
        remark=remark,
        uploads=_uploads(request, files, scanner),
    )


@router.post("/{ref}/forward", response_model=schemas.GeneralRequestDetailOut)
def forward(
    ref: str,
    request: Request,
    expected_seq: int = Form(...),
    remark: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.forward,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=expected_seq,
        remark=remark,
        uploads=_uploads(request, files, scanner),
    )


@router.post("/{ref}/send-back", response_model=schemas.GeneralRequestDetailOut)
def send_back(
    ref: str,
    request: Request,
    expected_seq: int = Form(...),
    remark: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.send_back,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=expected_seq,
        remark=remark,
        uploads=_uploads(request, files, scanner),
    )


@router.post("/{ref}/take", response_model=schemas.GeneralRequestDetailOut)
def take(
    ref: str,
    body: schemas.GeneralRequestStepIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.take,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=body.expected_seq,
        remark=body.remark,
    )


@router.post("/{ref}/resolve", response_model=schemas.GeneralRequestDetailOut)
def resolve(
    ref: str,
    request: Request,
    expected_seq: int = Form(...),
    outcome: str | None = Form(None),
    remark: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.resolve_request,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=expected_seq,
        outcome=outcome,
        remark=remark,
        uploads=_uploads(request, files, scanner),
    )


@router.post("/{ref}/reopen", response_model=schemas.GeneralRequestDetailOut)
def reopen(
    ref: str,
    request: Request,
    expected_seq: int = Form(...),
    remark: str | None = Form(None),
    files: list[UploadFile] | None = File(None),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
    scanner: Scanner = Depends(get_scanner),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.reopen,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=expected_seq,
        remark=remark,
        uploads=_uploads(request, files, scanner),
    )


@router.post("/{ref}/close", response_model=schemas.GeneralRequestDetailOut)
def close(
    ref: str,
    body: schemas.GeneralRequestStepIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.close,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=body.expected_seq,
        remark=body.remark,
    )


@router.post("/{ref}/withdraw", response_model=schemas.GeneralRequestDetailOut)
def withdraw(
    ref: str,
    body: schemas.GeneralRequestStepIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.GeneralRequestDetailOut:
    return _act(
        session,
        user,
        gr.withdraw,
        session,
        actor_of(request, user, session),
        user,
        ref,
        expected_seq=body.expected_seq,
        remark=body.remark,
    )


@router.get("/{ref}/attachments/{doc}/file")
def attachment_file(
    ref: str,
    doc: str,
    request: Request,
    disposition: str = Query("attachment", pattern="^(inline|attachment)$"),
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> FileResponse:
    settings = request.app.state.settings
    try:
        served = gr.open_document(
            session,
            actor_of(request, user, session),
            user,
            ref,
            doc,
            store=LocalStore(settings.storage_dir),
            disposition=disposition,
        )
    except FileMissing as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, {"code": "file_missing", "message": str(exc)}
        ) from exc
    except HANDLED as exc:
        raise http_error(exc) from exc
    return _serve(served)


# ------------------------------------------------------------------------------------------------ the handlers' queue


@admin_router.get("", response_model=schemas.GeneralRequestListOut)
def request_queue(
    tab: str = "waiting",
    kind: str | None = None,
    department: str | None = None,
    status_: str | None = Query(None, alias="status"),
    waiting_over_days: int | None = None,
    q: str | None = None,
    sort: str | None = None,
    dir: str | None = None,  # noqa: A002
    page: int = 1,
    page_size: int = 25,
    session: Session = Depends(get_session),
    user: User = Depends(handlers),
) -> schemas.GeneralRequestListOut:
    try:
        out = gr.queue(
            session,
            user,
            tab=tab,
            kind=kind,
            department=department,
            status=status_,
            waiting_over_days=waiting_over_days,
            q=q,
            sort=sort,
            dir=dir,
            page=page,
            page_size=page_size,
        )
    except (ListSortError, ListSearchError) as exc:
        raise list_error(exc) from exc
    except HANDLED as exc:
        raise http_error(exc) from exc
    return schemas.GeneralRequestListOut(**out)


@admin_router.get("/counts", response_model=schemas.GeneralRequestCountsOut)
def request_queue_counts(
    session: Session = Depends(get_session), user: User = Depends(handlers)
) -> schemas.GeneralRequestCountsOut:
    try:
        return schemas.GeneralRequestCountsOut(**gr.counts(session, user))
    except HANDLED as exc:
        raise http_error(exc) from exc
