"""Cases entered by hand and the case chain (design `manual-case-entry`, rounds 3 and 4, "API").

`{ref}` is a case id, CNR or dash-form `ref_no`. Every case-scoped route applies the case visibility rule first (404
"no such case"); writes also check the named function in the acting membership and, on a case's entry, the holder
rule. Errors carry `{code, message}`. The lookup is the only route that may call the court: its local checks run
first with no guard and no call; a refused or failed court search is the `unavailable` outcome, never an error."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, get_session, napix_request, require, require_any
from aslms.api.routers.cases import _with_napix
from aslms.domain.cases import Case
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import access, case_chain, case_entry, court_search, entry_recheck, inbox
from aslms.services import ownership as own
from aslms.services.cases import CaseNotFound, resolve_case_ref
from aslms.services.visibility import NotVisibleCase
from aslms.services.workflow_common import WorkflowError

router = APIRouter(tags=["case-entries"])
enter = require(Permission.CASES_ENTER)
read = require_any(Permission.CASES_VIEW_SCOPE, Permission.CASES_VIEW_ALL)
review = require(Permission.NEXT_DATES_REVIEW)
ERRORS: dict[int | str, dict[str, Any]] = {
    400: {"model": schemas.ErrorOut},
    403: {"model": schemas.ErrorOut},
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
}
HANDLED = (NotVisibleCase, CaseNotFound, WorkflowError, access.Forbidden, own.OwnershipError)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, NotVisibleCase | CaseNotFound | own.NotVisible):
        return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found", "message": "no such case"})
    if isinstance(exc, WorkflowError):
        return HTTPException(exc.http_status, {"code": exc.code, "message": str(exc)})
    if isinstance(exc, access.Forbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, {"code": exc.code, "message": str(exc)})
    if isinstance(exc, own.OwnershipConflict):
        return HTTPException(status.HTTP_409_CONFLICT, {"code": exc.code, "message": str(exc)})
    if isinstance(exc, own.OfficeRequired):
        return HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "office_required", "message": str(exc), "candidates": exc.candidates},
        )
    if isinstance(exc, own.OwnershipError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "bad_field", "message": str(exc)})
    raise exc


def _case(session: Session, ref: str) -> Case:
    try:
        return resolve_case_ref(session, ref)
    except CaseNotFound as exc:
        raise _http(exc) from exc


def _busy(exc: HTTPException) -> bool:
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    return exc.status_code == 503 and detail.get("code") == "napix_busy"


# ------------------------------------------------------------------------------------------------ lookup and save


@router.post("/case-entries/lookup", response_model=schemas.CaseEntryLookupOut, responses=ERRORS)
def lookup(
    body: schemas.CaseEntryLookupIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntryLookupOut:
    """Decisions 30 to 32 and 53: the local checks first (no guard, no call); then, for a court with a NAPIX family,
    the guard of that family, a court request slot and one court search. A refusal or failure is `unavailable`."""
    settings = request.app.state.settings
    actor = actor_of(request, user, session)
    data = body.model_dump(mode="json")
    try:
        plan = case_entry.plan_lookup(session, user, data, settings)
    except HANDLED as exc:
        raise _http(exc) from exc
    if plan.outcome is not None:
        row = case_entry.record(session, actor, user, plan, settings)
        return schemas.CaseEntryLookupOut(**case_entry.lookup_out(session, row))
    try:
        court_search.guard(session, user, settings, family=plan.family)
        with napix_request(request, session) as (client, hc):
            court_search.guard(
                session, user, settings, family=plan.family
            )  # again: the wait may have changed it
            row = asyncio.run(
                _with_napix(
                    request,
                    client,
                    hc,
                    user.id,
                    lambda hc, recorder: case_entry.search(
                        session, actor, user, plan, client=client, hc=hc, recorder=recorder, settings=settings
                    ),
                )
            )
    except court_search.CourtSearchFailure as exc:
        row = case_entry.record_unavailable(session, actor, user, plan, case_entry.reason_of(exc), settings)
    except HTTPException as exc:
        if not _busy(exc):
            raise
        row = case_entry.record_unavailable(session, actor, user, plan, "napix_busy", settings)
    return schemas.CaseEntryLookupOut(**case_entry.lookup_out(session, row))


@router.post(
    "/case-entries",
    response_model=schemas.CaseEntryCreatedOut,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
)
def create(
    body: schemas.CaseEntryCreateIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntryCreatedOut:
    """Decisions 28, 29, 32, 34 to 36: confirm and claim the found court record, or save the manual case and claim
    it; the claim is the officer's own act for their department (`via: "entry"`)."""
    settings = request.app.state.settings
    actor = actor_of(request, user, session)
    try:
        result = case_entry.save(
            session,
            actor,
            user,
            lookup_id=body.lookup_id,
            values=body.values.model_dump(mode="json"),
            confirm=body.confirm,
            settings=settings,
            candidate_cnr=body.candidate_cnr,
            office_code=body.office_code,
            unit_code=body.unit_code,
            officer_user_id=body.officer_user_id,
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseEntryCreatedOut(
        case_id=result.case.id, ref_no=result.case.ref_no, state=result.entry.state.value
    )


@router.get(
    "/case-entries/subject-groups",
    response_model=schemas.CaseEntrySubjectGroupsOut,
    responses={403: {"model": schemas.ErrorOut}},
)
def subject_groups(
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntrySubjectGroupsOut:
    """Decision 55 (round 5): the active Insights subject groups the entry form offers, id and label only."""
    return schemas.CaseEntrySubjectGroupsOut(
        items=[schemas.CaseEntrySubjectGroupOut(**g) for g in case_entry.subject_group_choices(session)]
    )


@router.post("/case-entries/ask-holder", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORS)
def ask_holder(
    body: schemas.CaseEntryAskHolderIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> Response:
    """Decision 33: an alert with the remark to the holding department's administrators and the file holder, from
    the asker's own `held_elsewhere` lookup. Moves nothing."""
    actor = actor_of(request, user, session)
    try:
        case_entry.ask_holder(
            session, actor, user, lookup_id=body.lookup_id, remark=body.remark, office_code=body.office_code
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ------------------------------------------------------------------------------------------------ a case's entry


@router.get("/cases/{ref}/entry", response_model=schemas.CaseEntryOut, responses=ERRORS)
def get_entry(
    ref: str,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.CaseEntryOut:
    case = _case(session, ref)
    try:
        return schemas.CaseEntryOut(**case_entry.entry_for_case(session, user, case))
    except HANDLED as exc:
        raise _http(exc) from exc


@router.patch("/cases/{ref}/entry", response_model=schemas.CaseEntryOut, responses=ERRORS)
def patch_entry(
    ref: str,
    body: schemas.CaseEntryPatchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntryOut:
    """Decision 38: Edit Entry, a new version with the reason; court fields refused on a linked case."""
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    try:
        case_entry.correct(
            session, actor, user, case, changes=body.values, reason=body.reason, office_code=body.office_code
        )
        return schemas.CaseEntryOut(**case_entry.entry_for_case(session, user, case))
    except HANDLED as exc:
        raise _http(exc) from exc


@router.post("/cases/{ref}/hearing-update", response_model=schemas.CaseSummaryOut, responses=ERRORS)
def hearing_update(
    ref: str,
    body: schemas.HearingUpdateIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(review),
) -> schemas.CaseSummaryOut:
    """Decision 42: Update After Hearing, on manual cases only (409 `not_manual`)."""
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    data = body.model_dump(exclude={"office_code"})
    try:
        case_entry.hearing_update(session, actor, user, case, data, office_code=body.office_code)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CaseSummaryOut(**inbox.summaries(session, [case])[case.id])


@router.post(
    "/cases/{ref}/entry/matches/{match_id}/confirm",
    response_model=schemas.CaseEntryMatchOut,
    responses=ERRORS,
)
def confirm_match(
    ref: str,
    match_id: uuid.UUID,
    request: Request,
    body: schemas.CaseEntryMatchConfirmIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntryMatchOut:
    """Decision 40, This Is Our Case: the case entered by hand takes the court's CNR (absorbing a court row never
    owned), or the result is `held_elsewhere`; the court record is fetched through the queue."""
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    try:
        match = entry_recheck.confirm(
            session, actor, user, case, match_id, office_code=body.office_code if body else None
        )
        return _match_out(session, case, match.id)
    except HANDLED as exc:
        raise _http(exc) from exc


@router.post(
    "/cases/{ref}/entry/matches/{match_id}/reject", response_model=schemas.CaseEntryMatchOut, responses=ERRORS
)
def reject_match(
    ref: str,
    match_id: uuid.UUID,
    body: schemas.CaseEntryMatchRejectIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.CaseEntryMatchOut:
    """Decision 40, Not Our Case: with a remark; the CNR is never proposed again for this entry."""
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    try:
        match = entry_recheck.reject(
            session, actor, user, case, match_id, remark=body.remark, office_code=body.office_code
        )
        return _match_out(session, case, match.id)
    except HANDLED as exc:
        raise _http(exc) from exc


def _match_out(session: Session, case: Case, match_id: uuid.UUID) -> schemas.CaseEntryMatchOut:
    entry = case_entry.entry_of(session, case)
    item = next(m for m in entry_recheck.matches_for(session, case, entry) if m["id"] == match_id)
    return schemas.CaseEntryMatchOut(**item)


# ------------------------------------------------------------------------------------------------ the chain


@router.get("/cases/{ref}/chain", response_model=schemas.CaseChainOut, responses=ERRORS)
def get_chain(
    ref: str,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.CaseChainOut:
    case = _case(session, ref)
    try:
        return schemas.CaseChainOut(**case_chain.chain(session, user, case))
    except HANDLED as exc:
        raise _http(exc) from exc


@router.get("/cases/{ref}/chain/suggestions", response_model=schemas.ChainSuggestionsOut, responses=ERRORS)
def get_chain_suggestions(
    ref: str,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.ChainSuggestionsOut:
    case = _case(session, ref)
    try:
        return schemas.ChainSuggestionsOut(**case_chain.suggestions(session, user, case))
    except HANDLED as exc:
        raise _http(exc) from exc


def _link_out(row) -> schemas.ChainLinkOut:
    return schemas.ChainLinkOut(
        id=row.id,
        lower_case_id=row.lower_case_id,
        higher_case_id=row.higher_case_id,
        relation=row.relation.value if hasattr(row.relation, "value") else row.relation,
        note=row.note,
        source=row.source.value if hasattr(row.source, "value") else row.source,
        ended_at=row.ended_at,
        end_reason=row.end_reason,
    )


@router.post(
    "/cases/{ref}/chain",
    response_model=schemas.ChainLinkOut,
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
)
def post_chain(
    ref: str,
    body: schemas.ChainLinkIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.ChainLinkOut:
    """Decision 46: sight of both cases, the acting department holding one; no self-link, no cycle."""
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    try:
        row = case_chain.link(
            session,
            actor,
            user,
            case,
            other_case_id=body.other_case,
            relation=body.relation,
            position=body.position,
            note=body.note,
            office_code=body.office_code,
            lower_court_row_id=body.lower_court_row_id,
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return _link_out(row)


@router.post("/cases/{ref}/chain/{link_id}/end", response_model=schemas.ChainLinkOut, responses=ERRORS)
def end_chain(
    ref: str,
    link_id: uuid.UUID,
    body: schemas.ChainEndIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(enter),
) -> schemas.ChainLinkOut:
    actor = actor_of(request, user, session)
    case = _case(session, ref)
    try:
        row = case_chain.end(
            session, actor, user, case, link_id, reason=body.reason, office_code=body.office_code
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return _link_out(row)
