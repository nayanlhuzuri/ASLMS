"""`/cases`: the visible work list, search, the case detail and its tabs (design `cases-api`). `{ref}` is a
case id, `ref_no` (slash or dash form) or CNR. Reading needs `cases.view_scope` or `cases.view_all`, then
the one visibility rule per case (`services/visibility.py`): an unknown case and a case the caller may not
see both answer 404 "no such case". Search returns a summary of every non-merged case with `visible` per row.
Reading writes no audit row. `POST /cases/search-court` and `/cases/{ref}/fetch-court` (`cases.search_court`)
go to NAPIX through the integration layer, are guarded by the quota rules and audited. Routes `/cases/search`
and `/cases/search-court` are declared before `/cases/{ref}`."""

from __future__ import annotations

import asyncio
import logging
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, apart_factory, get_session, napix_request, require, require_any
from aslms.api.errors import detail, list_error
from aslms.api.filters import case_filter_query, search_filter_query, with_legacy
from aslms.domain.cases import Case
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.integration.napix.dc import NapixDistrictCourt
from aslms.services import case_detail, case_search, collect, court_search, napix_admin, order_sections
from aslms.services.access import Forbidden
from aslms.services.case_filters import CaseFilters
from aslms.services.case_search import SearchError
from aslms.services.cases import CaseNotFound, resolve_case_ref
from aslms.services.court_search import (
    AlreadyFetched,
    CourtSearchError,
    CourtSearchFailure,
    NotFoundAtCourt,
)
from aslms.services.list_search import ListSearchError
from aslms.services.list_sort import ListSortError
from aslms.services.napix_store import NapixRecorder
from aslms.services.visibility import NotVisibleCase

log = logging.getLogger(__name__)


router = APIRouter(prefix="/cases", tags=["cases"])

read = require_any(Permission.CASES_VIEW_SCOPE, Permission.CASES_VIEW_ALL)
NOT_FOUND = (NotVisibleCase, CaseNotFound)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, NOT_FOUND):
        return HTTPException(status.HTTP_404_NOT_FOUND, "no such case")
    if isinstance(exc, SearchError | ValueError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    raise exc


def _case(session: Session, ref: str) -> Case:
    try:
        return resolve_case_ref(session, ref)
    except CaseNotFound as exc:
        raise _http(exc) from exc


# ------------------------------------------------------------------------------------------------ lists


@router.get("", response_model=schemas.CaseSearchListOut)
def list_cases(
    filters: CaseFilters = Depends(case_filter_query),
    field: str = "auto",
    case_state: str = "all",
    status_: str | None = Query(None, alias="status", deprecated=True, description="Use case_status"),
    office: str | None = Query(None, deprecated=True, description="Use owner"),
    sort: str | None = Query(
        None, description="relevance (only with words; the default then), next_hearing, case_no or year"
    ),
    dir: str | None = Query(None, description="asc or desc; without `sort` it is refused (400 `bad_sort`)"),  # noqa: A002
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.CaseSearchListOut:
    """The caller's visible cases (the work list of officers, directorate users, standing counsel and the
    State-wide readers); `q` is optional, filters alone are fine; `total` is counted up to 10,000."""
    filters = with_legacy(filters, status=status_, office=office)
    try:
        page = case_search.list_visible(
            session,
            user,
            field_=field,
            case_state=case_state,
            filters=filters,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except ListSortError as exc:
        raise list_error(exc) from exc
    except (SearchError, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.CaseSearchListOut(items=page.items, total=page.total, total_capped=page.total_capped)


@router.get("/search", response_model=schemas.CaseSearchListOut)
def search_cases(
    filters: CaseFilters = Depends(search_filter_query),
    field: str = "auto",
    status_: str | None = Query(None, alias="status", deprecated=True, description="Use case_status"),
    office: str | None = Query(None, deprecated=True, description="Use owner"),
    visible_only: bool = False,
    sort: str | None = Query(
        None, description="relevance (only with words; the default then), next_hearing, case_no or year"
    ),
    dir: str | None = Query(None, description="asc or desc; without `sort` it is refused (400 `bad_sort`)"),  # noqa: A002
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.CaseSearchListOut:
    """One box: a CNR, a case number (`WP(C) 4326/2025`), a `ref_no`, an id, or party / advocate words;
    every matching case as a court-public summary with `visible`, `owner_office_code`, `in_pool`, `claimable`."""
    filters = with_legacy(filters, status=status_, office=office)
    try:
        page = case_search.search(
            session,
            user,
            q=filters.q or "",
            field_=field,
            filters=filters,
            visible_only=visible_only,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except ListSortError as exc:
        raise list_error(exc) from exc
    except (SearchError, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.CaseSearchListOut(items=page.items, total=page.total, total_capped=page.total_capped)


# ------------------------------------------------------------------------------------------------ detail


@router.get("/{ref}", response_model=schemas.CaseDetailOut)
def case_overview(
    ref: str, session: Session = Depends(get_session), user: User = Depends(read)
) -> schemas.CaseDetailOut:
    """Every typed column of the case, the court and bench, the small child lists, the compact ownership, the
    custody card, `access_basis` (why the caller sees it), `claimable`, `dossier_status` and the tab counts."""
    case = _case(session, ref)
    try:
        return schemas.CaseDetailOut(**case_detail.overview(session, user, case))
    except NOT_FOUND as exc:
        raise _http(exc) from exc


@router.get("/{ref}/parties", response_model=schemas.PartiesOut)
def case_parties(
    ref: str,
    include_former: bool = False,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.PartiesOut:
    case = _case(session, ref)
    try:
        return schemas.PartiesOut(**case_detail.parties(session, user, case, include_former=include_former))
    except NOT_FOUND as exc:
        raise _http(exc) from exc


# design list-search, round 4: the case tabs' search and order
TAB_LIST_ERRORS = (ListSearchError, ListSortError)
TAB_Q = "2 to 100 characters: every word in a column the tab shows, or a date (400 `bad_q`)"
TAB_DIR = "asc or desc (400 `bad_sort` otherwise)"


@router.get("/{ref}/hearings", response_model=schemas.HearingListOut)
def case_hearings(
    ref: str,
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    q: str | None = Query(None, description=TAB_Q),
    dir: str | None = Query(None, description="desc (newest first, the default) or asc"),  # noqa: A002
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.HearingListOut:
    case = _case(session, ref)
    try:
        page = case_detail.hearings(session, user, case, limit=limit, offset=offset, q=q, dir=dir)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    except TAB_LIST_ERRORS as exc:
        raise list_error(exc) from exc
    return schemas.HearingListOut(items=page.items, total=page.total, total_all=page.total_all)


@router.get("/{ref}/orders", response_model=schemas.OrderListOut)
def case_orders(
    ref: str,
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    q: str | None = Query(None, description=TAB_Q),
    sort: str | None = Query(None, description="date or order_no; without it newest order date first"),
    dir: str | None = Query(None, description=TAB_DIR),  # noqa: A002
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.OrderListOut:
    """The orders the dossier lists, newest first, with `download_status` and `document_id`; the file itself
    comes with `documents-uploads`."""
    case = _case(session, ref)
    try:
        page = case_detail.orders(session, user, case, limit=limit, offset=offset, q=q, sort=sort, dir=dir)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    except TAB_LIST_ERRORS as exc:
        raise list_error(exc) from exc
    return schemas.OrderListOut(items=page.items, total=page.total, total_all=page.total_all)


@router.get(
    "/{ref}/orders/{order_id}/sections",
    response_model=schemas.OrderSectionsOut,
    responses={404: {"model": schemas.ErrorOut}},
)
def case_order_sections(
    ref: str,
    order_id: uuid.UUID,
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.OrderSectionsOut:
    """ "What the Order Says" (design order-sections, decisions 19 and 20): the order's reading by rules, with no AI,
    for a caller who may open the case, holds `documents.view` and may open the order's PDF; otherwise 404 "no such
    case". 404 `no_reading` (with `text_status` and `reading_state`) when the order is not read yet or has no text
    layer. Not audited (viewing a court record writes no audit row); never calls NAPIX."""
    case = _case(session, ref)
    try:
        out = order_sections.sections_out(session, user, case, order_id)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    except order_sections.NoReading as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail("no_reading", str(exc), text_status=exc.text_status, reading_state=exc.reading_state),
        ) from exc
    return schemas.OrderSectionsOut(**out)


@router.get("/{ref}/listings", response_model=schemas.ListingListOut)
def case_listings(
    ref: str,
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    q: str | None = Query(None, description=TAB_Q),
    dir: str | None = Query(None, description="desc (newest first, the default) or asc"),  # noqa: A002
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.ListingListOut:
    case = _case(session, ref)
    try:
        page = case_detail.listings(session, user, case, limit=limit, offset=offset, q=q, dir=dir)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    except TAB_LIST_ERRORS as exc:
        raise list_error(exc) from exc
    return schemas.ListingListOut(items=page.items, total=page.total, total_all=page.total_all)


@router.get("/{ref}/links", response_model=schemas.LinkListOut)
def case_links(
    ref: str, session: Session = Depends(get_session), user: User = Depends(read)
) -> schemas.LinkListOut:
    case = _case(session, ref)
    try:
        return schemas.LinkListOut(**case_detail.links(session, user, case))
    except NOT_FOUND as exc:
        raise _http(exc) from exc


@router.get("/{ref}/links/graph", response_model=schemas.LinkGraphOut, response_model_by_alias=True)
def case_link_graph(
    ref: str,
    depth: int = Query(2, ge=1, le=3),
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.LinkGraphOut:
    case = _case(session, ref)
    try:
        return schemas.LinkGraphOut(**case_detail.link_graph(session, user, case, depth=depth))
    except NOT_FOUND as exc:
        raise _http(exc) from exc


@router.get("/{ref}/timeline", response_model=schemas.TimelineListOut)
def case_timeline(
    ref: str,
    limit: int = case_search.DEFAULT_LIMIT,
    offset: int = 0,
    q: str | None = Query(
        None, description="2 to 100 characters: the event's label or its date (400 `bad_q`)"
    ),
    session: Session = Depends(get_session),
    user: User = Depends(read),
) -> schemas.TimelineListOut:
    """Court and ownership events, newest first; other departments' recommendations only with
    `cases.view_all`; notes, documents, requests, stages and alerts join in their own items."""
    case = _case(session, ref)
    try:
        page = case_detail.timeline(session, user, case, limit=limit, offset=offset, q=q)
    except NOT_FOUND as exc:
        raise _http(exc) from exc
    except TAB_LIST_ERRORS as exc:
        raise list_error(exc) from exc
    return schemas.TimelineListOut(items=page.items, total=page.total, total_all=page.total_all)


# ------------------------------------------------------------------------------------------------ the court


def _court_http(exc: Exception) -> HTTPException:
    if isinstance(exc, CourtSearchFailure):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return HTTPException(
            exc.http_status,
            {"code": exc.code, "message": exc.message, "retry_after": exc.retry_after},
            headers=headers,
        )
    if isinstance(exc, AlreadyFetched):
        return HTTPException(status.HTTP_409_CONFLICT, {"code": "already_fetched", "message": str(exc)})
    if isinstance(exc, court_search.ManualEntryCase):
        return HTTPException(status.HTTP_409_CONFLICT, {"code": "manual_entry", "message": str(exc)})
    if isinstance(exc, NotFoundAtCourt):
        return HTTPException(status.HTTP_404_NOT_FOUND, {"code": "not_found_at_court", "message": str(exc)})
    if isinstance(exc, CourtSearchError | ValueError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "bad_input", "message": str(exc)})
    raise exc


COURT_HANDLED = (
    CourtSearchFailure,
    AlreadyFetched,
    court_search.ManualEntryCase,
    NotFoundAtCourt,
    CourtSearchError,
    ValueError,
)


async def _with_napix(request: Request, client, hc, user_id: uuid.UUID, fn):
    """The integration client (taken through `napix_request`) with a recorder carrying the caller's id (design
    napix-window, decision 9). The recorder commits its call rows and verbatim responses through the apart engine
    (design followups-oct, decision 2), at every flush and in the `finally`, so an error later in the request cannot
    roll them back; the case data and the audit row stay in the request transaction (design
    api-health-checker-followups, decision 11)."""
    factory = apart_factory(request)
    recorder = NapixRecorder(user_id=user_id, session_factory=factory)
    client.on_call = recorder.on_call
    try:
        async with client:
            return await fn(hc, recorder)
    finally:
        recorder.flush_apart(factory)


@router.post(
    "/search-court", response_model=schemas.CourtSearchOut, responses={503: {"model": schemas.ErrorOut}}
)
def search_court(
    body: schemas.CourtSearchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(require(Permission.CASES_SEARCH_COURT)),
) -> schemas.CourtSearchOut:
    """Search the court through NAPIX: by CNR (the dossier is fetched and stored), by case number or filing
    number (every row stored, the asked row's dossier fetched; a held case with its dossier answers locally) or
    by party name or advocate name (rows stored, dossiers on demand through `fetch-court`; an advocate search stores
    the first `NAPIX_ADVOCATE_STORE_NOW` new cases now and the rest in the background, or none beyond them when the
    court found more than `NAPIX_ADVOCATE_STORE_MAX`: `court_cases`, `queued`, `not_stored`). Refused when the switch is off (503 `napix_off`), the hourly quota is below the floor (503
    `napix_budget`) or the caller used their hourly searches (429 `search_limit`). A CNR, case-number or filing
    search that the ASLMS database answers returns `source: "local"`, `calls: 0` before any guard: never refused by
    the switch, the floor or the hourly limit, and not counted (design `ownership-refinements`, decisions 4 to 6).
    Audited."""
    settings = request.app.state.settings
    actor = actor_of(request, user, session)
    try:
        result = court_search.answer_locally(session, actor, user, body.model_dump(), settings=settings)
    except COURT_HANDLED as exc:
        raise _court_http(exc) from exc
    if result is not None:
        return schemas.CourtSearchOut(
            source=result.source,
            calls=0,
            created=0,
            items=case_search.items_for(session, user, result.cases, match=body.kind),
            unmatched=[],
        )
    try:
        court_search.guard(session, user, settings, family="hc")
        with napix_request(request, session) as (client, hc):
            court_search.guard(
                session, user, settings, family="hc"
            )  # again: the wait may have changed the quota or the count
            result = asyncio.run(
                _with_napix(
                    request,
                    client,
                    hc,
                    user.id,
                    lambda hc, recorder: court_search.search_court(
                        session, actor, user, body.model_dump(), hc=hc, recorder=recorder, settings=settings
                    ),
                )
            )
    except COURT_HANDLED as exc:
        session.commit()  # the audit row survives the error (the call rows are already committed apart)
        raise _court_http(exc) from exc
    out = schemas.CourtSearchOut(
        source=result.source,
        calls=result.calls,
        created=result.created,
        items=case_search.items_for(session, user, result.cases, match=body.kind),
        unmatched=result.unmatched,
        court_cases=result.court_cases,
        queued=result.queued,
        not_stored=result.not_stored,
    )
    if result.queued:
        session.commit()  # the queue rows exist before the task looks for them
        dispatch_store_rows(settings)
    return out


STORE_ROWS_TASK = "aslms.store_search_rows"


def dispatch_store_rows(settings) -> bool:
    """Best effort after the commit (design safety-fixes, decision 13): the 2-minute beat stores the rows when the
    broker is down."""
    if not settings.redis_url:
        return False
    try:
        from aslms.jobs.celery_app import app as celery_app

        celery_app.send_task(STORE_ROWS_TASK, retry=False)
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("could not dispatch %s: %s", STORE_ROWS_TASK, exc)
        return False


@router.post(
    "/{ref}/fetch-court",
    response_model=schemas.CaseSearchItemOut,
    responses={409: {"model": schemas.ErrorOut}},
)
def fetch_court(
    ref: str,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(require(Permission.CASES_SEARCH_COURT)),
) -> schemas.CaseSearchItemOut:
    """Fetch the dossier of a case that has none (a provisional case is resolved by its number first; the CNR
    always comes from the court). The case need not be visible: the call only fills court data. A case that already
    has its dossier answers 409 `already_fetched` before the guard (design `ownership-refinements`, decision 7); a
    case entered by hand and not linked by its holder answers 409 `manual_entry` (design `manual-case-entry`)."""
    settings = request.app.state.settings
    case = _case(session, ref)
    actor = actor_of(request, user, session)
    if case.last_full_refresh_at is not None:
        raise _court_http(court_search.AlreadyFetched("the case already has a dossier"))
    if court_search.refuses_fetch(session, case):
        # design manual-case-entry, decisions 37 and 40: a case entered by hand joins its court record only through
        # This Is Our Case; refused before any guard, so it spends nothing and writes nothing
        raise _court_http(court_search.ManualEntryCase(court_search.MANUAL_ENTRY_MESSAGE))
    try:
        # design manual-case-entry, decision 48: the case's court family names the guard, the window and the client
        family = court_search.fetch_family(session, case)
        court_search.guard(session, user, settings, family=family)
        with napix_request(request, session) as (client, hc):
            court_search.guard(
                session, user, settings, family=family
            )  # again: the wait may have changed the quota or the count
            dc = NapixDistrictCourt(client, settings.napix_dc_state_code) if family == "dc" else None
            case = asyncio.run(
                _with_napix(
                    request,
                    client,
                    hc,
                    user.id,
                    lambda hc, recorder: court_search.fetch_court(
                        session, actor, user, case, hc=hc, dc=dc, recorder=recorder, settings=settings
                    ),
                )
            )
    except COURT_HANDLED as exc:
        session.commit()
        raise _court_http(exc) from exc
    return schemas.CaseSearchItemOut(**case_search.item_for(session, user, case, match="fetch"))


# ------------------------------------------------------------------------------------------------ Update From the Court

updater = require(Permission.CASES_UPDATE_FROM_COURT)
UPDATE_ERRORS = {
    403: {"model": schemas.ErrorOut},
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
}
UPDATE_HANDLED = (
    Forbidden,
    NotVisibleCase,
    napix_admin.AdminNotFound,
    napix_admin.AdminConflict,
    collect.RequestNotFound,
)


def _update_http(exc: Exception) -> HTTPException:
    if isinstance(exc, Forbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, detail(exc.code, str(exc)))
    if isinstance(exc, NotVisibleCase):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail("not_found", "no such case"))
    if isinstance(exc, napix_admin.AdminNotFound | collect.RequestNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail("not_found", str(exc)))
    if isinstance(exc, napix_admin.AdminConflict):
        return HTTPException(status.HTTP_409_CONFLICT, detail(exc.code, str(exc), **exc.extra))
    raise exc


def _update_answer(response: Response, out: collect.CaseUpdate) -> schemas.CaseUpdateOut:
    # decision 53: a request already running answers 200 with its id; a new one 202
    response.status_code = status.HTTP_200_OK if out.already_running else status.HTTP_202_ACCEPTED
    return schemas.CaseUpdateOut(**out.as_dict())


@router.post(
    "/{ref}/update-from-court",
    response_model=schemas.CaseUpdateOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses={200: {"model": schemas.CaseUpdateOut}, **UPDATE_ERRORS},
)
def update_from_court(
    ref: str,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    user: User = Depends(updater),
) -> schemas.CaseUpdateOut:
    """Update From the Court (design data-collection-redesign, decisions 50-53): the case's details, then every order
    PDF it lacks, queued at once ahead of other work with the caller as the person behind the calls; the worker makes
    the calls. 409 `merged` (with the surviving case's `ref_no`), `no_reference` or `manual_entry`; a case whose
    update still runs answers 200 with that request and `already_running`. Audited."""
    case = _case(session, ref)
    try:
        out = collect.update_case(
            session, actor_of(request, user, session), user, case, request.app.state.settings
        )
    except UPDATE_HANDLED as exc:
        raise _update_http(exc) from exc
    return _update_answer(response, out)


@router.post(
    "/{ref}/orders/{order_id}/fetch",
    response_model=schemas.CaseUpdateOut,
    status_code=status.HTTP_202_ACCEPTED,
    responses={200: {"model": schemas.CaseUpdateOut}, **UPDATE_ERRORS},
)
def fetch_order(
    ref: str,
    order_id: uuid.UUID,
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    user: User = Depends(updater),
) -> schemas.CaseUpdateOut:
    """Fetch Order (decisions 51-53): one order's PDF queued at once; an order the court marked not available is set
    back to waiting first (Try Again). 404 for an order not of this case, 409 `already_stored` or `no_reference`; an
    order still being fetched answers 200 with that request and `already_running`. Audited."""
    case = _case(session, ref)
    try:
        out = collect.fetch_order(
            session, actor_of(request, user, session), user, case, order_id, request.app.state.settings
        )
    except UPDATE_HANDLED as exc:
        raise _update_http(exc) from exc
    return _update_answer(response, out)


@router.get(
    "/{ref}/court-update",
    response_model=schemas.CaseUpdateStateOut,
    responses=UPDATE_ERRORS,
)
def court_update(
    ref: str,
    request: Request,
    request_id: uuid.UUID | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(updater),
) -> schemas.CaseUpdateStateOut:
    """The progress of the case's latest Update From the Court of the last hour, or of the case-page request
    `request_id` (decision 56): the states, whether it has finished, the steps and the court's limit. Writes
    nothing."""
    case = _case(session, ref)
    try:
        out = collect.case_update_state(
            session, request.app.state.settings, user, case, request_id=request_id
        )
    except UPDATE_HANDLED as exc:
        raise _update_http(exc) from exc
    return schemas.CaseUpdateStateOut(**out)
