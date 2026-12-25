"""`/admin/data-load*`: the data-load console (design `data-load-console`). Reading (progress, coverage, duplicates)
needs `admin.data_load` or a health reader (`reports.state`, `admin.napix_refetch`, `admin.masters_sync`); every
action needs `admin.data_load` and is audited. No `GET` calls NAPIX; only `POST /admin/data-load/fetch` does,
through the integration layer and the court-search guard. Warnings (`already_held`, `searched_before`) are 409
answers that write nothing and make no call; the client repeats the request with `force: true`. Errors carry
`{code, message}`; times are in IST."""

from __future__ import annotations

import asyncio
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import actor_of, apart_factory, get_session, napix_request, require, require_any
from aslms.api.errors import detail, list_error
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.services import case_search, collect, data_load, schedules
from aslms.services.access import Forbidden
from aslms.services.audit_search import to_ist
from aslms.services.case_filters import CaseFilterError
from aslms.services.court_search import CourtSearchError, CourtSearchFailure
from aslms.services.list_search import ListSearchError
from aslms.services.list_sort import ListSortError
from aslms.services.napix_store import NapixRecorder

router = APIRouter(prefix="/admin/data-load", tags=["data-load"])
load_reader = require_any(*data_load.READERS)
load_manager = require(Permission.ADMIN_DATA_LOAD)
ERRORS = {
    400: {"model": schemas.ErrorOut},
    403: {"model": schemas.ErrorOut},
    404: {"model": schemas.ErrorOut},
    409: {"model": schemas.ErrorOut},
    429: {"model": schemas.ErrorOut},
    502: {"model": schemas.ErrorOut},
    503: {"model": schemas.ErrorOut},
    504: {"model": schemas.ErrorOut},
}


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, Forbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, detail(exc.code, str(exc)))
    if isinstance(exc, collect.CollectInputError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail(exc.code, str(exc), **exc.extra))
    if isinstance(exc, data_load.LoadInputError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail(exc.code, str(exc)))
    if isinstance(exc, CourtSearchError | ValueError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, detail("bad_input", str(exc)))
    if isinstance(exc, data_load.LoadConflict):
        return HTTPException(status.HTTP_409_CONFLICT, detail(exc.code, str(exc), **exc.extra))
    if isinstance(exc, collect.CollectConflict):
        return HTTPException(status.HTTP_409_CONFLICT, detail(exc.code, str(exc), **exc.extra))
    if isinstance(exc, collect.RequestNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, detail("not_found", str(exc)))
    if isinstance(exc, data_load.SearchTimeout):
        return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail("search_timeout", str(exc)))
    if isinstance(exc, CourtSearchFailure):
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        return HTTPException(
            exc.http_status, detail(exc.code, exc.message, retry_after=exc.retry_after), headers=headers
        )
    raise exc


HANDLED = (
    Forbidden,
    data_load.LoadInputError,
    data_load.LoadConflict,
    data_load.SearchTimeout,
    CourtSearchFailure,
    CourtSearchError,
    collect.CollectInputError,
    collect.CollectConflict,
    collect.RequestNotFound,
)


def _settings_out(s: data_load.LoadSettings) -> schemas.DataLoadSettingsOut:
    return schemas.DataLoadSettingsOut(**data_load.settings_dict(s))


# ------------------------------------------------------------------------------------------------ reading


@router.get("", response_model=schemas.DataLoadOut, responses=ERRORS)
def get_progress(
    request: Request, session: Session = Depends(get_session), user: User = Depends(load_reader)
) -> schemas.DataLoadOut:
    """Settings, the load period and its totals, work left by kind, failures, the hour's allowance by lane and the
    estimated finish with its basis (or why there is none), and the collection's state as the Overview reads it;
    503 `search_timeout` when the query takes too long. Never calls NAPIX."""
    try:
        out = data_load.progress(session, request.app.state.settings)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.DataLoadOut(**out)


@router.get("/coverage", response_model=schemas.CoverageOut, responses=ERRORS)
def get_coverage(
    request: Request,
    from_: str | None = Query(None, alias="from", pattern=r"^\d{4}-\d{2}$"),
    to: str | None = Query(None, pattern=r"^\d{4}-\d{2}$"),
    session: Session = Depends(get_session),
    user: User = Depends(load_reader),
) -> schemas.CoverageOut:
    """Month by month (`YYYY-MM`, default the load period, at most 36 months): days, lists, entries, cases with and
    without details, orders, work left and failures; 503 `search_timeout` when the query takes too long."""
    try:
        out = data_load.coverage_view(session, request.app.state.settings, from_, to)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CoverageOut(**out)


@router.get("/overview", response_model=schemas.DataLoadOverviewOut, responses=ERRORS)
def get_overview(
    request: Request, session: Session = Depends(get_session), user: User = Depends(load_reader)
) -> schemas.DataLoadOverviewOut:
    """The Overview tab (design data-collection-redesign, decisions 14-16 and 21): the automatic collection's state
    and position, cause-list days of the period up to today, every case and order held, what is still to fetch in
    every lane, the problem counts and the two-date estimate; 503 `search_timeout` when the query takes too long.
    Never calls NAPIX; writes nothing."""
    try:
        out = data_load.overview(session, request.app.state.settings)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.DataLoadOverviewOut(**out)


@router.get("/pulse", response_model=schemas.DataLoadPulseOut, responses=ERRORS)
def get_pulse(
    request: Request, session: Session = Depends(get_session), user: User = Depends(load_reader)
) -> schemas.DataLoadPulseOut:
    """The live figures polled every 5 s while the tab is visible (decisions 17-18): the quota window, the queue by
    kind in every lane, what is fetching now (no references), recent calls and request-lane work. Polls never count as
    activity for the session timeout (only `POST /me/activity` does)."""
    return schemas.DataLoadPulseOut(**data_load.pulse(session, request.app.state.settings))


@router.get("/schedule", response_model=schemas.DataLoadScheduleOut, responses=ERRORS)
def get_schedule(
    request: Request, session: Session = Depends(get_session), user: User = Depends(load_reader)
) -> schemas.DataLoadScheduleOut:
    """The daily schedule in plain words with each entry's last run where one is recorded, and the daily updates of
    the last 7 days (decision 40)."""
    return schemas.DataLoadScheduleOut(**schedules.schedule_view(session, request.app.state.settings))


@router.get("/duplicates", response_model=schemas.DuplicatesOut, responses=ERRORS)
def get_duplicates(
    kind: str = Query("review", pattern="^(merged|court|review)$"),
    q: str | None = Query(
        None, description="the case search (CNR, reference, case number or words), either case"
    ),
    dir: str | None = Query(None, description="desc (newest first, the default) or asc"),  # noqa: A002
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(load_reader),
) -> schemas.DuplicatesOut:
    """Merged rows, court-duplicate links, or provisional rows waiting for review; ref, CNR and case number only.
    Design list-search, round 3: `q` keeps a row when either of its cases matches (400 `bad_q`), with `total_all` the
    count without it; `dir` orders by when (400 `bad_sort`)."""
    try:
        total, items, total_all = data_load.duplicates(
            session, kind, limit=limit, offset=offset, q=q, dir=dir
        )
    except (CaseFilterError, ListSortError) as exc:
        raise list_error(exc) from exc
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.DuplicatesOut(total=total, total_all=total_all, items=items)


@router.get("/gaps", response_model=schemas.DataGapsOut, responses=ERRORS)
def get_gaps(
    request: Request,
    kind: str = Query("cases", pattern="^(cases|orders|order_checks)$"),
    check: str | None = Query(None, max_length=40),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(load_reader),
) -> schemas.DataGapsOut:
    """Problems and Fixes' Data Gaps (design data-collection-redesign, decision 45): the cases held without details
    with the state of their dossier row (`kind=cases`), or the orders whose PDF is not available at the court or
    failed (`kind=orders`), paged, with counts by state and the documents without searchable text; or the order
    readings that differ from what is held or carry a flag about the text (`kind=order_checks`, optional `check`, else
    400 `bad_input`; design order-sections, decision 21), with the order readings' block. References, CNRs, case
    numbers, order numbers, dates and printed identifiers only, never body or title text. Never calls NAPIX; writes
    nothing; 503 `search_timeout` when the query takes too long."""
    try:
        out = data_load.gaps(
            session, request.app.state.settings, kind, limit=limit, offset=offset, check=check
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.DataGapsOut(**out)


# ------------------------------------------------------------------------------------------------ the load


@router.post("/preview", response_model=schemas.LoadPreviewOut, responses=ERRORS)
def preview(
    body: schemas.LoadRangeIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.LoadPreviewOut:
    """The days of a range by state and the calls the new days need; writes nothing, makes no call."""
    try:
        data_load.acting_member(session, user, Permission.ADMIN_DATA_LOAD)
        out = data_load.preview(session, request.app.state.settings, body.from_, body.to)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.LoadPreviewOut(**out.as_dict())


@router.post(
    "/start", response_model=schemas.LoadStartOut, status_code=status.HTTP_202_ACCEPTED, responses=ERRORS
)
def start(
    body: schemas.LoadStartIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.LoadStartOut:
    """Queue every day of the range in the load lane; 409 `already_held` with the counts when the range holds days
    already in the database and `held` (skip / refetch) is absent. Audited `data_load.started`."""
    try:
        out = data_load.start(session, actor_of(request, user, session), user, body.from_, body.to, body.held)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.LoadStartOut(**out.as_dict())


@router.post("/pause", response_model=schemas.DataLoadSettingsOut, responses=ERRORS)
def pause(
    body: schemas.LoadPauseIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.DataLoadSettingsOut:
    """Pause the backdated load at the next claim of any worker; the daily cycle and requests keep running."""
    try:
        out = data_load.pause(session, actor_of(request, user, session), user, body.reason)
    except HANDLED as exc:
        raise _http(exc) from exc
    return _settings_out(out)


@router.post("/resume", response_model=schemas.DataLoadSettingsOut, responses=ERRORS)
def resume(
    request: Request,
    body: schemas.LoadResumeIn | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.DataLoadSettingsOut:
    try:
        out = data_load.resume(session, actor_of(request, user, session), user, body.reason if body else None)
    except HANDLED as exc:
        raise _http(exc) from exc
    return _settings_out(out)


@router.put("/order", response_model=schemas.LoadOrderOut, responses=ERRORS)
def set_order(
    body: schemas.LoadOrderIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.LoadOrderOut:
    """What goes first: the preset and an optional period brought forward (inside the load period); every pending
    load row is re-prioritised."""
    try:
        settings, n = data_load.set_order(
            session,
            actor_of(request, user, session),
            user,
            body.load_order,
            body.first_from,
            body.first_to,
            body.reason,
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.LoadOrderOut(settings=_settings_out(settings), reprioritised=n)


# ------------------------------------------------------------------------------------------------ single cases


def _held_items(session: Session, user: User, exc: data_load.AlreadyHeld) -> list[dict]:
    out = []
    for case in exc.cases:
        item = case_search.item_for(session, user, case, match="held")
        item["dossier_fetched_at"] = to_ist(case.last_full_refresh_at)
        item["dossier_stale"] = bool(case.dossier_stale)
        out.append(schemas.HeldCaseOut(**item).model_dump(mode="json"))
    return out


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


@router.post("/fetch", response_model=schemas.CourtSearchOut, responses=ERRORS)
def fetch(
    body: schemas.LoadFetchIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.CourtSearchOut:
    """Fetch cases from the court by CNR, case number or party name. Without `force`, a case already held with its
    details answers 409 `already_held` and a party name searched before 409 `searched_before`, with no call. The
    court-search guard applies (503 `napix_off` / `napix_budget`, 429 `search_limit`). Audited `case.search_court`
    with `via: data_load`. Results are summaries with `visible`."""
    settings = request.app.state.settings
    actor = actor_of(request, user, session)
    payload = body.model_dump()
    force = bool(payload.pop("force", False))
    try:
        data_load.acting_member(session, user, Permission.ADMIN_DATA_LOAD)
        if not force:
            held = data_load.check_held(session, payload, est_code=settings.napix_est_code)
            if isinstance(held, data_load.AlreadyHeld):
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    detail(held.code, str(held), cases=_held_items(session, user, held)),
                )
            if held is not None:
                raise held
        # data_load.fetch runs the court-search guard itself, inside the slot (design followups-oct, decision 3)
        with napix_request(request, session) as (client, hc):
            result = asyncio.run(
                _with_napix(
                    request,
                    client,
                    hc,
                    user.id,
                    lambda hc, recorder: data_load.fetch(
                        session,
                        actor,
                        user,
                        payload,
                        force=force,
                        hc=hc,
                        recorder=recorder,
                        settings=settings,
                    ),
                )
            )
    except HANDLED as exc:
        if isinstance(exc, CourtSearchFailure):
            session.commit()  # the audit row survives the error (the call rows are already committed apart)
        raise _http(exc) from exc
    return schemas.CourtSearchOut(
        source=result.source,
        calls=result.calls,
        created=result.created,
        items=[case_search.item_for(session, user, c, match=body.kind) for c in result.cases],
        unmatched=result.unmatched,
    )


@router.post("/fetch-details", response_model=schemas.FetchDetailsOut, responses=ERRORS)
def fetch_details(
    body: schemas.FetchDetailsIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.FetchDetailsOut:
    """Queue the details (dossiers) of found cases in the request lane at priority 30; cases with details are
    reported `already_held` and queued only with `force`. Audited `data_load.details_requested`."""
    settings = request.app.state.settings
    try:
        states = data_load.fetch_details(
            session, actor_of(request, user, session), user, body.cases, body.force, settings
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    items = []
    for d in states:
        items.append(
            schemas.FetchDetailItemOut(
                ref=d.ref,
                case=case_search.item_for(session, user, d.case, match="details")
                if d.case is not None
                else None,
                state=d.state,
                queue=schemas.QueueStateOut(**d.queue) if d.queue else None,
                merged_into_ref_no=d.merged_into_ref_no,
            )
        )
    return schemas.FetchDetailsOut(items=items)


@router.post("/duplicates/scan", response_model=schemas.DedupeScanOut, responses=ERRORS)
def scan_duplicates(
    request: Request, session: Session = Depends(get_session), user: User = Depends(load_manager)
) -> schemas.DedupeScanOut:
    """Run the duplicate rules over every case now (merge, link, list for review); audited."""
    try:
        report = data_load.scan(session, actor_of(request, user, session), user)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.DedupeScanOut(**report.counts())


# ------------------------------------------------------------------------------------------------ collect now
# design data-collection-redesign, round 3 (decisions 22-33): requests written at a "now" priority and carried out at
# once by the worker; these endpoints never call NAPIX.


@router.get("/collect/day", response_model=schemas.CollectDayCheckOut, responses=ERRORS)
def check_day(
    request: Request,
    date_: date = Query(..., alias="date"),
    scope: str = Query("never", pattern="^(never|all)$"),
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.CollectDayCheckOut:
    """All Cases Listed on a Day, the check (decision 27): the day's current lists, the cases listed (not merged), with
    details, never fetched, refreshed in the last 6 hours, without a court reference, and what the scope would fetch,
    with the calls and the "use everything" panel. Writes nothing; 400 `no_lists`, `date_in_future`, `too_many`."""
    try:
        data_load.acting_member(session, user, Permission.ADMIN_DATA_LOAD)
        out = collect.check_day(session, request.app.state.settings, date_, scope)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CollectDayCheckOut(**out)


@router.post("/collect/list/check", response_model=schemas.CollectListCheckOut, responses=ERRORS)
def check_list(
    body: schemas.CollectListCheckIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.CollectListCheckOut:
    """Several Cases, the check (decision 26): each line read as a case reference, id, CNR or case number, the counts
    and the calls, and the "use everything" panel. Writes nothing."""
    try:
        data_load.acting_member(session, user, Permission.ADMIN_DATA_LOAD)
        out = collect.check_list(session, request.app.state.settings, body.lines, body.force)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CollectListCheckOut(**out)


@router.post(
    "/collect", response_model=schemas.CollectOut, status_code=status.HTTP_202_ACCEPTED, responses=ERRORS
)
def collect_now(
    body: schemas.CollectIn,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.CollectOut:
    """Collect at once (decisions 23-27): `cases` (1-20, each case's details unless fetched in the last 10 minutes,
    then every order PDF it lacks, at priority 3), `list` or `day` (bulk, at priority 5, using the whole allowance; one
    at a time: 409 `bulk_running` naming who asked, what and since when). The worker carries them out; the answer
    comes at once with the request id. Audited `data_load.collect_requested`."""
    try:
        out = collect.collect(
            session,
            actor_of(request, user, session),
            user,
            request.app.state.settings,
            body.model_dump(),
        )
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CollectOut(**out.as_dict())


@router.get("/requests", response_model=schemas.CollectRequestsOut, responses=ERRORS)
def get_requests(
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    session: Session = Depends(get_session),
    user: User = Depends(load_reader),
) -> schemas.CollectRequestsOut:
    """The last 7 days' requests with their live progress (decision 32): Collect Now's, the re-fetch and reference-list
    buttons' and Fetch Details', each from its audit row; whether the collector is working and the court's limit."""
    return schemas.CollectRequestsOut(**collect.requests(session, request.app.state.settings, limit))


@router.get("/requests/{request_id}", response_model=schemas.CollectRequestOut, responses=ERRORS)
def get_request(
    request_id: uuid.UUID,
    request: Request,
    q: str | None = Query(None, description="words of the item's reference, or the case search on its case"),
    sort: str | None = Query(None, description="ref, state or attempts; without it as queued"),
    dir: str | None = Query(None, description="asc or desc; without `sort` it is refused (400 `bad_sort`)"),  # noqa: A002
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    session: Session = Depends(get_session),
    user: User = Depends(load_reader),
) -> schemas.CollectRequestOut:
    """One request: its items paged with their states, the per-case result of a small request and the steps for the
    progress panel; 404 `not_found`. Design list-search, round 3: `q` narrows the items (400 `bad_q`; `items_total`
    the items listed, `total_all` without `q`), `sort` and `dir` order them (400 `bad_sort`)."""
    try:
        out = collect.request_detail(
            session,
            request.app.state.settings,
            request_id,
            limit=limit,
            offset=offset,
            q=q,
            sort=sort,
            dir=dir,
        )
    except (ListSearchError, ListSortError) as exc:
        raise list_error(exc) from exc
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CollectRequestOut(**out)


@router.post("/requests/{request_id}/stop", response_model=schemas.CollectStopOut, responses=ERRORS)
def stop_request(
    request_id: uuid.UUID,
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(load_manager),
) -> schemas.CollectStopOut:
    """Stop Using Everything (decision 31): the rest goes to the normal turn (priority 30, within the usual limits);
    running rows finish; nothing is thrown away. 409 `not_running`; audited `data_load.collect_stopped`."""
    try:
        out = collect.stop(session, actor_of(request, user, session), user, request_id)
    except HANDLED as exc:
        raise _http(exc) from exc
    return schemas.CollectStopOut(**out)
