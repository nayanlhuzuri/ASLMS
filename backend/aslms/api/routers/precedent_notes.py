"""Precedent notes (design `precedent-notes`, "API"): an officer's issue, the AI note of how the High Court decided it,
written in the background from the orders' own text, its versions, and the passage view of a citation. Every route
needs `assistant.use` and serves only the caller's own notes: anyone else, the Super Administrator included, gets 404.
Errors carry `{code, message}`; 429 `precedent_limit` adds `resets_at` and `Retry-After`."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, get_session, require
from aslms.api.routers.assistant import _connector
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import precedent_notes as pn

router = APIRouter(prefix="/assistant/precedent-notes", tags=["assistant"])
use = require(Permission.ASSISTANT_USE)

ERRORS = {
    400: {"model": schemas.ErrorOut},
    403: {"model": schemas.ErrorOut},
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
    429: {"model": schemas.ErrorOut},
    503: {"model": schemas.ErrorOut},
}


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, pn.PrecedentNoteNotFound):
        return HTTPException(
            status.HTTP_404_NOT_FOUND, {"code": "not_found", "message": str(exc) or "not found"}
        )
    if isinstance(exc, pn.PrecedentError):
        extra = dict(exc.extra)
        retry = extra.get("retry_after")
        return HTTPException(
            exc.http_status,
            {"code": exc.code, "message": str(exc), **extra},
            headers={"Retry-After": str(retry)} if retry else None,
        )
    raise exc


HANDLED = (pn.PrecedentError, pn.PrecedentNoteNotFound)


def _queued(session: Session, note, version) -> schemas.PrecedentRequestOut:
    return schemas.PrecedentRequestOut(
        note=schemas.PrecedentNoteOut(**pn.note_out(note)),
        version=schemas.PrecedentQueuedOut(
            version=version.version, state="queued", position=pn.position(session, version)
        ),
    )


@router.post("", status_code=202, response_model=schemas.PrecedentRequestOut, responses=ERRORS)
def request_note(
    body: schemas.PrecedentNoteIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(use),
) -> schemas.PrecedentRequestOut:
    """A new precedent note: stored with its first version `queued`, written in the background (the portal polls the
    note). Audited (`precedent_note.requested`, counts only, never the issue's text)."""
    actor = actor_of(request, user, session)
    try:
        note, version = pn.request(
            session,
            actor,
            user,
            issue=body.issue,
            filters=body.filters.as_dict() if body.filters is not None else None,
            cases=body.cases,
            settings=request.app.state.settings,
            connector=_connector(request),
        )
        out = _queued(session, note, version)
    except HANDLED as exc:
        raise _http(exc) from exc
    session.commit()
    return out


@router.get("", response_model=schemas.PrecedentNoteListOut, responses=ERRORS)
def list_notes(
    cursor: str | None = Query(None, max_length=120),
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: User = Depends(use),
) -> schemas.PrecedentNoteListOut:
    """The caller's own notes, newest activity first, with the latest version's state."""
    try:
        return schemas.PrecedentNoteListOut(**pn.notes(session, user, cursor=cursor, limit=limit))
    except HANDLED as exc:
        raise _http(exc) from exc


@router.get("/{note_id}", response_model=schemas.PrecedentNoteViewOut, responses=ERRORS)
def read_note(
    note_id: uuid.UUID,
    version: int | None = Query(None, ge=1, le=32767),
    session: Session = Depends(get_session),
    user: User = Depends(use),
) -> schemas.PrecedentNoteViewOut:
    """One of the caller's notes: the version asked for (default the latest finished, else the latest), put together
    by ASLMS. Not audited (as reading a conversation)."""
    try:
        return schemas.PrecedentNoteViewOut(**pn.note(session, user, note_id, version=version))
    except HANDLED as exc:
        raise _http(exc) from exc


@router.post(
    "/{note_id}/versions", status_code=202, response_model=schemas.PrecedentRequestOut, responses=ERRORS
)
def write_again(
    note_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(use),
) -> schemas.PrecedentRequestOut:
    """Write Again: version n + 1 with the same issue, filters and cap, the current settings, model and prompt; every
    earlier version is kept. Audited (`precedent_note.requested`)."""
    actor = actor_of(request, user, session)
    try:
        note, version = pn.write_again(
            session,
            actor,
            user,
            note_id,
            settings=request.app.state.settings,
            connector=_connector(request),
        )
        out = _queued(session, note, version)
    except HANDLED as exc:
        raise _http(exc) from exc
    session.commit()
    return out


@router.get(
    "/{note_id}/versions/{version}/citations/{k}/passage",
    response_model=schemas.AssistantPassageOut,
    responses=ERRORS,
)
def citation_passage(
    note_id: uuid.UUID,
    version: int = Path(..., ge=1, le=32767),
    k: int = Path(..., ge=1, le=10000),
    session: Session = Depends(get_session),
    user: User = Depends(use),
) -> schemas.AssistantPassageOut:
    """The stored text of the cited page with the passage and quotes highlighted (offsets relative to the page; none
    when the order's text has changed since). 404 unless the note is the caller's and the version has citation k. Not
    audited."""
    try:
        return schemas.AssistantPassageOut(**pn.passage(session, user, note_id, version, k))
    except HANDLED as exc:
        raise _http(exc) from exc
