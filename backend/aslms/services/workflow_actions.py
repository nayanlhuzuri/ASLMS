"""What the caller may do on a case's workflow (design `portal-workflow`, decisions 4 and 20a): the `workflow`
block of `GET /cases/{ref}`. Computed by the same checks the writes run, so the portal never decides from `/me`
functions alone whether the caller holds the file, works on the case or may set the stage:

- `note_mode`: `None` unless the case has an active primary owner and the caller has a membership with a working
  basis that holds `notes.add` (`visibility.acting_member_for_case`); `"draft"` when that membership holds the
  file (`custody.holder_membership_id`), else `"permanent"` — the choice `notes.add_note` makes.
- `upload`: a membership with a working basis holding `documents.upload` (the rule of `documents.upload`).
- `set_stage`: the case is owned and a membership with a working basis holds `stages.set`.
- `next_dates`: the case is owned and a membership with a working basis holds `next_dates.review` — the rule
  `next_dates._check_write` runs before every confirm, reject and enter (design `portal-next-dates`, decision 3) —
  and `next_hearing.entry_block` is None; `next_dates_blocked` is the block: `court_date_fixed` while the court has
  given the next date (design `next-date-direct`, decision 6), `correction_stands` while a correction of the latest
  order's reading stands (design `next-date-direct-followups-2`, decision 2), recomputed for the case as the writes
  do.
- `next_date_report` / `next_date_correct` (next-date-direct, decision 19): the caller holds
  `next_dates.report_wrong` / `next_dates.correct`, may see the case, and the latest order's reading or standing
  correction can be reported (followups-2, decision 3); `next_date_target` is that row
  (`{id, next_date, corrected, order}`) when either is true, else None.
- `close`, `close_as`, `close_blocked`, `reopen`, `reopen_blocked` (design `close-case`, decision 20): from
  `case_closure.close_flags` and `reopen_flags`, the checks `close` and `reopen` run.

Reading only: no lock, no write, no audit row."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from aslms.domain.alerts import NextDate, NextDateSource
from aslms.domain.cases import Case
from aslms.domain.documents import Order
from aslms.domain.org import User
from aslms.domain.reference import Permission
from aslms.domain.workflow import Custody
from aslms.services.access import Member
from aslms.services.visibility import acting_member_for_case
from aslms.services.workflow_common import primary_owner


def available(session: Session, user: User | Member, case: Case) -> dict[str, Any]:
    owned = primary_owner(session, case) is not None
    note_mode: str | None = None
    if owned:
        member = acting_member_for_case(session, user, case, Permission.NOTES_ADD)
        if member is not None:
            custody = session.get(Custody, case.id)
            holds = custody is not None and custody.holder_membership_id == member.membership_id
            note_mode = "draft" if holds else "permanent"
    upload = acting_member_for_case(session, user, case, Permission.DOCUMENTS_UPLOAD) is not None
    set_stage = owned and acting_member_for_case(session, user, case, Permission.STAGES_SET) is not None
    from aslms.services import access, case_closure, next_hearing
    from aslms.services import next_dates as nd

    may_enter = (
        owned and acting_member_for_case(session, user, case, Permission.NEXT_DATES_REVIEW) is not None
    )
    block = next_hearing.entry_block(session, case)
    reportable = None
    report = access.has(session, user, Permission.NEXT_DATES_REPORT_WRONG)
    correct = access.has(session, user, Permission.NEXT_DATES_CORRECT)
    if report or correct:
        reportable = nd.reportable_row(session, case)
    return {
        "note_mode": note_mode,
        "upload": upload,
        "set_stage": set_stage,
        "next_dates": may_enter and block is None,
        "next_dates_blocked": block,
        "next_date_report": bool(report and reportable is not None),
        "next_date_correct": bool(correct and reportable is not None),
        "next_date_target": _target(session, reportable) if reportable is not None else None,
        **case_closure.close_flags(session, user, case),
        **case_closure.reopen_flags(session, user, case),
    }


def _target(session: Session, row: NextDate) -> dict[str, Any]:
    """Followups-2, decision 3: the row Report Wrong Next Date and Correct It act on; `corrected` for a standing
    correction (a `manual` step-2 candidate)."""
    order = session.get(Order, row.order_id) if row.order_id else None
    return {
        "id": row.id,
        "next_date": row.next_date,
        "corrected": NextDateSource(row.source) == NextDateSource.MANUAL,
        "order": (
            {"id": order.id, "order_no": order.order_no, "order_date": order.order_date}
            if order is not None
            else None
        ),
    }
