"""`/inbox/*`: the department case inbox (design `recommend-and-claim`, decisions 15 and 23) — Recommended,
Claimed (Active / Disposed), the Unclaimed pool, Transfers and the dashboard counts. Summary data only; every
list is filtered on the server by the caller's department and functions (`services/inbox.py`); `?office=`
other than the caller's department needs `cases.view_all`. The lists take the shared case filters (design
`portal-filters`: `q`, `listed_from` / `listed_to`, `court_no`, `bench`, `next_from` / `next_to`, `case_type`,
`year`, `case_status`), which only narrow."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from aslms.api import schemas
from aslms.api.deps import current_user, get_session
from aslms.api.errors import list_error
from aslms.api.filters import inbox_filter_query, with_legacy
from aslms.domain.org import User
from aslms.services import inbox, my_cases
from aslms.services.access import Forbidden
from aslms.services.case_filters import CaseFilters
from aslms.services.inbox import InboxError, OfficeRequired
from aslms.services.list_sort import ListSortError

router = APIRouter(prefix="/inbox", tags=["inbox"])


DIR_HELP = "asc or desc; without `sort` it is refused (400 `bad_sort`)"


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, ListSortError):
        return list_error(exc)
    if isinstance(exc, Forbidden):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, OfficeRequired) and exc.candidates:
        return HTTPException(
            status.HTTP_400_BAD_REQUEST,
            {"code": "office_required", "message": str(exc), "candidates": exc.candidates},
        )
    if isinstance(exc, InboxError | ValueError):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    raise exc


@router.get("/recommended", response_model=schemas.RecommendationListOut)
def recommended(
    office: str | None = None,
    band: str | None = None,
    filters: CaseFilters = Depends(inbox_filter_query),
    sort: str | None = Query(
        None, description="score, next_hearing or case_no; without it the best match first"
    ),
    dir: str | None = Query(None, description=DIR_HELP),  # noqa: A002
    limit: int = inbox.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.RecommendationListOut:
    """The department's active recommendations, strongest first, each with the signals behind its score;
    the shared case filters narrow them."""
    try:
        page = inbox.recommended(
            session,
            user,
            office=office,
            band=band,
            filters=filters,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.RecommendationListOut(items=page.items, total=page.total)


@router.get("/claimed", response_model=schemas.OwnershipListOut)
def claimed(
    office: str | None = None,
    case_state: str = "active",
    role: str | None = None,
    unit: str | None = None,
    officer_user_id: uuid.UUID | None = None,
    unallotted: bool | None = Query(None, description="true keeps rows with no officer"),
    stage: str | None = Query(None, description="The case's current stage (a ref_case_stage code), or none"),
    holder: str | None = Query(
        None, description="department: the file is held in the department; elsewhere: outside it"
    ),
    action: str | None = Query(
        None, description="overdue: the file's due date has passed; due_week: due within 7 days"
    ),
    closure: str = Query(
        "all",
        description="open: leave closed cases out; closed: only closed cases, newest closure first; all (default): "
        "both (design close-case)",
    ),
    filters: CaseFilters = Depends(inbox_filter_query),
    sort: str | None = Query(
        None,
        description="next_hearing, case_no or claimed; without it active first (with case_state=all), then the file's due date (with action), then the next hearing",
    ),
    dir: str | None = Query(None, description=DIR_HELP),  # noqa: A002
    limit: int = inbox.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.OwnershipListOut:
    """The department's active ownership rows the caller may see: the whole department for holders of
    `cases.claim` or `cases.allot`, otherwise the cases allotted to the caller or to a unit in their subtree.
    `case_state` splits Active (`pending` / `unknown`) from Disposed; `all` lists both, active first (design
    case-inbox-simplify, decision 13). With `action`, the file's due date orders next. Each item carries the
    case's stage and where its file is."""
    try:
        page = inbox.claimed(
            session,
            user,
            office=office,
            case_state=case_state,
            role=role,
            unit=unit,
            officer_user_id=officer_user_id,
            unallotted=unallotted,
            stage=stage,
            holder=holder,
            action=action,
            closure=closure,
            filters=filters,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.OwnershipListOut(items=page.items, total=page.total)


@router.get("/mine", response_model=schemas.MyCaseListOut)
def mine(
    view: str = Query(
        ...,
        description="all (the My Cases tab: the three sets whatever the status, active first), working, files, "
        "claimed or disposed",
    ),
    stage: str | None = Query(None, description="The case's current stage (a ref_case_stage code), or none"),
    action: str | None = Query(None, description="On the caller's file: overdue or due_week"),
    closure: str = Query(
        "all",
        description="open: leave closed cases out; closed: only closed cases, newest closure first; all (default): "
        "both (design close-case)",
    ),
    filters: CaseFilters = Depends(inbox_filter_query),
    sort: str | None = Query(
        None,
        description="due, next_hearing, case_no, claimed or (view=disposed) disposed; without it the view's own order",
    ),
    dir: str | None = Query(None, description=DIR_HELP),  # noqa: A002
    limit: int = inbox.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.MyCaseListOut:
    """The caller's own cases (design portal-ui-redesign, A1): `working` (active cases allotted to me, and every
    case whose file I hold whatever its status, my own due date first: design case-inbox-merge, decisions 3 and 4),
    `files` (every file I hold), `claimed` (active cases I claimed or whose transfer I accepted), `disposed`
    (disposed cases of the three sets), `all` (the three sets whatever the court status, active cases first: design
    case-inbox-simplify, decision 4). Visibility applies; nothing is written."""
    try:
        page = my_cases.mine(
            session,
            user,
            view=view,
            filters=filters,
            stage=stage,
            action=action,
            closure=closure,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.MyCaseListOut(items=page.items, total=page.total)


@router.get("/mine/counts", response_model=schemas.MyCaseCountsOut)
def mine_counts(
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.MyCaseCountsOut:
    """The unfiltered totals of the views of `/inbox/mine`: `files` is the With Me count, `all` the My Cases
    total (design case-inbox-simplify, decision 3), split into `all_open` and `all_closed` (design close-case)."""
    try:
        return schemas.MyCaseCountsOut(**my_cases.mine_counts(session, user))
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc


@router.get("/pool", response_model=schemas.PoolListOut)
def pool(
    filters: CaseFilters = Depends(inbox_filter_query),
    sort: str | None = Query(
        None, description="next_hearing, best_score or case_no; without it the next hearing first"
    ),
    dir: str | None = Query(None, description=DIR_HELP),  # noqa: A002
    status_: str | None = Query(None, alias="status", deprecated=True, description="Use case_status"),
    scored_for: str | None = Query(
        None, description="Keep cases with a score row for this department (with min_score: on that row)"
    ),
    min_score: float | None = None,
    state_party: bool | None = None,
    found_for: str | None = Query(
        None, description="Keep cases found by this department's court search (department discovery)"
    ),
    limit: int = inbox.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.PoolListOut:
    """The unclaimed pool: non-merged cases that have never had a primary owner, next hearing first."""
    filters = with_legacy(filters, status=status_)
    try:
        page = inbox.pool(
            session,
            user,
            filters=filters,
            scored_for=scored_for,
            min_score=min_score,
            state_party=state_party,
            found_for=found_for,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.PoolListOut(items=page.items, total=page.total)


@router.get("/transfers", response_model=schemas.TransferListOut)
def transfers(
    office: str | None = None,
    direction: str | None = None,
    status_: str | None = Query(None, alias="status", description="The transfer's status"),
    other_office: str | None = Query(
        None, description="The department on the other side (from for in, to for out, either without)"
    ),
    filters: CaseFilters = Depends(inbox_filter_query),
    sort: str | None = Query(None, description="requested or case_no; without it newest first"),
    dir: str | None = Query(None, description=DIR_HELP),  # noqa: A002
    limit: int = inbox.DEFAULT_LIMIT,
    offset: int = 0,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.TransferListOut:
    """Transfers in (`to` the department) or out (`from` it), newest first."""
    try:
        page = inbox.transfers(
            session,
            user,
            office=office,
            direction=direction,
            status=status_,
            other_office=other_office,
            filters=filters,
            sort=sort,
            dir=dir,
            limit=limit,
            offset=offset,
        )
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
    return schemas.TransferListOut(items=page.items, total=page.total)


@router.get("/counts", response_model=schemas.InboxCountsListOut)
def counts(
    office: str | None = None,
    session: Session = Depends(get_session),
    user: User = Depends(current_user),
) -> schemas.InboxCountsListOut:
    """The dashboard counters, one block per department the caller works in (design `user-memberships`); a
    count is null when the caller lacks that tab's function in that department."""
    try:
        return schemas.InboxCountsListOut(**inbox.counts(session, user, office=office))
    except (Forbidden, ValueError) as exc:
        raise _http(exc) from exc
