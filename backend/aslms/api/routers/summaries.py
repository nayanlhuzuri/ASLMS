"""Similar Cases and the AI summaries of a case and of its judgments and final orders (design `similar-and-summaries`,
"API", decisions 6, 7, 9 and 17 to 24). Every route needs the cases router's read guard (`cases.view_scope` or
`cases.view_all`, then the case page's own rule) and `assistant.use`; the order routes also need "What the Order Says"'s
rule (`documents.view` and the order's PDF openable). An unknown case and a case the caller may not see both answer
404 "no such case". Reads and passage views are not audited; a summary request is (`summary.requested`). No NAPIX
call."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, get_session, require, require_any
from aslms.api.errors import detail
from aslms.domain.cases import Case
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import cited_writing, similar_cases, visibility
from aslms.services import summaries as sm
from aslms.services.cases import CaseNotFound, resolve_case_ref
from aslms.services.visibility import NotVisibleCase

router = APIRouter(prefix="/cases", tags=["cases"])

read = require_any(Permission.CASES_VIEW_SCOPE, Permission.CASES_VIEW_ALL)
use = require(Permission.ASSISTANT_USE)
NOT_FOUND = (NotVisibleCase, CaseNotFound)
ERRORS = {
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
    429: {"model": schemas.ErrorOut},
}


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, NOT_FOUND):
        return HTTPException(status.HTTP_404_NOT_FOUND, "no such case")
    if isinstance(exc, sm.NotSummarised):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail("not_summarised", str(exc)))
    if isinstance(exc, sm.VersionNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail("not_found", str(exc)))
    if isinstance(exc, sm.SummariesOff):
        return HTTPException(status.HTTP_409_CONFLICT, detail("summaries_off", str(exc)))
    if isinstance(exc, sm.TooManyRequests):
        return HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail("too_many_requests", str(exc), retry_after=exc.retry_after),
            headers={"Retry-After": str(exc.retry_after)},
        )
    raise exc


HANDLED = (*NOT_FOUND, sm.SummaryError, sm.VersionNotFound)


def _case(session: Session, ref: str) -> Case:
    try:
        return resolve_case_ref(session, ref)
    except CaseNotFound as exc:
        raise _http(exc) from exc


def live_key(request: Request) -> str | None:
    """The research index's live model key through the configured connector (None when it does not serve)."""
    from aslms.api.routers.assistant import _connector
    from aslms.services.assistant_ollama import OllamaConnector

    conn = _connector(request)
    if not isinstance(conn, OllamaConnector) or not getattr(conn, "research_on", False):
        return None
    key, _reason = conn.embed_key()
    return key


# ------------------------------------------------------------------------------------------------ similar cases


@router.get("/{ref}/similar", response_model=schemas.SimilarCasesOut, responses=ERRORS)
def similar(
    ref: str,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SimilarCasesOut:
    """Similar Cases of a case the caller may open (decision 6)."""
    case = _case(session, ref)
    try:
        visibility.require_visible(session, user, case)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    out = similar_cases.for_case(session, user, case, request.app.state.settings, live_key(request))
    session.rollback()
    return schemas.SimilarCasesOut(**out)


@router.get("/{ref}/similar/{case_id}/passage", response_model=schemas.AssistantPassageOut, responses=ERRORS)
def similar_passage(
    ref: str,
    case_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.AssistantPassageOut:
    """The passage view of a Similar Cases item's matching passage (decision 7)."""
    case = _case(session, ref)
    try:
        visibility.require_visible(session, user, case)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    item = similar_cases.item_of(session, user, case, request.app.state.settings, live_key(request), case_id)
    session.rollback()
    if item is None or not item.get("passage") or not item["passage"]["citation"].get("src"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail("not_found", "no such passage"))
    return schemas.AssistantPassageOut(
        **cited_writing.passage_from_citation(session, item["passage"]["citation"])
    )


# ------------------------------------------------------------------------------------------------ summaries


def _read(session: Session, request: Request, user: User, ref: str, order_id: uuid.UUID | None):
    case = _case(session, ref)
    try:
        return schemas.SummaryOut(**sm.read(session, request.app.state.settings, user, case, order_id))
    except HANDLED as exc:
        raise _http(exc) from exc


def _request(session: Session, request: Request, user: User, ref: str, order_id: uuid.UUID | None):
    case = _case(session, ref)
    actor = actor_of(request, user, session)
    try:
        out = sm.request(session, actor, user, request.app.state.settings, case, order_id)
    except HANDLED as exc:
        raise _http(exc) from exc
    session.commit()
    return schemas.SummaryOut(**out)


def _versions(session: Session, user: User, ref: str, order_id: uuid.UUID | None):
    case = _case(session, ref)
    try:
        return schemas.SummaryVersionListOut(items=sm.versions(session, user, case, order_id))
    except HANDLED as exc:
        raise _http(exc) from exc


def _version(
    session: Session,
    request: Request,
    user: User,
    ref: str,
    order_id: uuid.UUID | None,
    version_id: uuid.UUID,
):
    case = _case(session, ref)
    wait_hours = int(getattr(request.app.state.settings, "summary_wait_hours", 24))
    try:
        return schemas.SummaryVersionOut(
            **sm.version(session, user, case, order_id, version_id, wait_hours=wait_hours)
        )
    except HANDLED as exc:
        raise _http(exc) from exc


def _passage(
    session: Session,
    user: User,
    ref: str,
    order_id: uuid.UUID | None,
    version_id: uuid.UUID,
    label: str,
    sentence: int | None,
):
    case = _case(session, ref)
    try:
        out = sm.passage(session, user, case, order_id, version_id, label, sentence)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.AssistantPassageOut(**out)


SENTENCE = Query(
    None, alias="ref", ge=0, le=1000, description="a sentence's position (0-based) in the version"
)


@router.get("/{ref}/summary", response_model=schemas.SummaryOut, responses=ERRORS)
def case_summary(
    ref: str,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryOut:
    """The case's AI summary and its state (decision 17)."""
    return _read(session, request, user, ref, None)


@router.post("/{ref}/summary/request", response_model=schemas.SummaryOut, responses=ERRORS)
def case_summary_request(
    ref: str,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryOut:
    """A person's request for the case's summary (decision 19); audited when a request is made."""
    return _request(session, request, user, ref, None)


@router.get("/{ref}/summary/versions", response_model=schemas.SummaryVersionListOut, responses=ERRORS)
def case_summary_versions(
    ref: str,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryVersionListOut:
    """Every version of the case's summary, newest first (decision 18)."""
    return _versions(session, user, ref, None)


@router.get(
    "/{ref}/summary/versions/{version_id}", response_model=schemas.SummaryVersionOut, responses=ERRORS
)
def case_summary_version(
    ref: str,
    version_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryVersionOut:
    """One version of the case's summary in full."""
    return _version(session, request, user, ref, None, version_id)


@router.get(
    "/{ref}/summary/versions/{version_id}/sources/{label}/passage",
    response_model=schemas.AssistantPassageOut,
    responses=ERRORS,
)
def case_summary_passage(
    ref: str,
    version_id: uuid.UUID,
    label: str,
    sentence: int | None = SENTENCE,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.AssistantPassageOut:
    """The passage view of a court-order source of a version (decision 23)."""
    return _passage(session, user, ref, None, version_id, label, sentence)


@router.get("/{ref}/orders/{order_id}/summary", response_model=schemas.SummaryOut, responses=ERRORS)
def order_summary(
    ref: str,
    order_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryOut:
    """A judgment's or final order's AI summary and its state."""
    return _read(session, request, user, ref, order_id)


@router.post("/{ref}/orders/{order_id}/summary/request", response_model=schemas.SummaryOut, responses=ERRORS)
def order_summary_request(
    ref: str,
    order_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryOut:
    """A person's request for an order's summary; audited when a request is made."""
    return _request(session, request, user, ref, order_id)


@router.get(
    "/{ref}/orders/{order_id}/summary/versions",
    response_model=schemas.SummaryVersionListOut,
    responses=ERRORS,
)
def order_summary_versions(
    ref: str,
    order_id: uuid.UUID,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryVersionListOut:
    """Every version of an order's summary, newest first."""
    return _versions(session, user, ref, order_id)


@router.get(
    "/{ref}/orders/{order_id}/summary/versions/{version_id}",
    response_model=schemas.SummaryVersionOut,
    responses=ERRORS,
)
def order_summary_version(
    ref: str,
    order_id: uuid.UUID,
    version_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.SummaryVersionOut:
    """One version of an order's summary in full."""
    return _version(session, request, user, ref, order_id, version_id)


@router.get(
    "/{ref}/orders/{order_id}/summary/versions/{version_id}/sources/{label}/passage",
    response_model=schemas.AssistantPassageOut,
    responses=ERRORS,
)
def order_summary_passage(
    ref: str,
    order_id: uuid.UUID,
    version_id: uuid.UUID,
    label: str,
    sentence: int | None = SENTENCE,
    session: Session = Depends(get_session),
    user: User = Depends(read),
    _use: User = Depends(use),
) -> schemas.AssistantPassageOut:
    """The passage view of a court-order source of an order summary's version."""
    return _passage(session, user, ref, order_id, version_id, label, sentence)
