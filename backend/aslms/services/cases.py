"""Cases: creation from a cause-list entry (provisional until the dossier arrives), and `apply_dossier` /
`apply_status`, which write every path of the Search by CNR and Current Status responses to its column
(docs/schema/napix_coverage.md §C, and §F.2 for the District Court: establishment name, state and district by their
District Court codes, `ci_cri`, `court_no`, the `hide_*` flags, advocate codes and bar numbers, `processes`, the
sentinels `0` and space-only read as absent) after storing the whole block in `case_snapshots`; `apply_show_business`
writes a Show Business answer to the hearing of its business date (§D, §F.3). They are idempotent:
the same payload applied twice changes nothing; child rows are keyed by their natural keys, and parties or
advocates that leave the dossier are marked not current, never deleted."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from aslms.core.clock import today_ist
from aslms.core.logging import get_logger
from aslms.domain.cases import (
    AdvocateSide,
    Case,
    CaseAct,
    CaseAdvocate,
    CaseApplication,
    CaseHearing,
    CaseLink,
    CaseLowerCourt,
    CaseObjection,
    CaseParty,
    CaseProcess,
    CaseSnapshot,
    CaseStatus,
    CaseTransfer,
    CaseWritInfo,
    FirstSeenSource,
    HearingSource,
    LinkKind,
    LinkSource,
    LowerCourtLevel,
    PartyRole,
    SnapshotSource,
)
from aslms.domain.courts import Advocate, Bench, CaseType, Court, District, NapixFamily, State
from aslms.domain.documents import Order, OrderKind
from aslms.domain.events import Event, EventVisibility
from aslms.domain.reference import EventType
from aslms.parsing.causelist_pdf import split_advocates
from aslms.services.napix_store import payload_sha256
from aslms.services.napix_values import (
    as_bool_yn,
    as_date,
    as_int,
    as_text,
    block_items,
    case_no_text,
    leading_code,
    numbered_values,
)
from aslms.services.refno import allocate_case_ref_no, current_case_ref_no

log = get_logger(__name__)


def _now() -> datetime:
    return datetime.now(UTC)


def normalise_name(name: str) -> str:
    return " ".join(name.upper().replace(".", " ").split())


# ------------------------------------------------------------------------------------------------ lookup / create


def _type_id_for(session: Session, court: Court, case_no: str | None) -> uuid.UUID | None:
    parts = (case_no or "").rsplit("/", 2)
    if len(parts) != 3 or not parts[0].strip():
        return None
    return session.scalar(
        select(CaseType.id).where(CaseType.court_id == court.id, CaseType.short_name == parts[0].strip())
    )


def find_case(session: Session, court: Court, *, cnr: str | None, case_no: str | None) -> Case | None:
    """A case by CNR, else a provisional case (no CNR, not merged) by the case number key: the same compact printed
    number, or the same type, number and year (design `data-load-console`, decision 13)."""
    from aslms.services import case_dedupe

    if cnr:
        found = session.scalar(select(Case).where(Case.cnr == cnr))
        if found is not None:
            return found
    if case_no:
        key = case_dedupe.number_key(
            court_id=court.id, case_no_text=case_no, case_type_id=_type_id_for(session, court, case_no)
        )
        return case_dedupe.find_provisional(session, court.id, key)
    return None


def get_or_create_case(
    session: Session,
    court: Court,
    *,
    cnr: str | None,
    case_no: str | None,
    source: FirstSeenSource,
) -> tuple[Case, bool]:
    """A case by CNR, or a provisional case by its printed number when the list gave no CNR. Never fabricates a
    CNR. Creation takes the advisory lock on (court, compact number) and looks again, so two transactions cannot
    create two rows for one printed number (decision 13). A new case's `ref_no` is allocated on the court's code
    however the case is created (`ASLMS/GHC/CASE/…`; design `case-ref-court-prefix`, decision 4); a court without a
    code raises `CourtCodeMissing`. Returns (case, created)."""
    from aslms.services import case_dedupe

    case = find_case(session, court, cnr=cnr, case_no=case_no)
    if case is None and case_no:
        case_dedupe.lock_number(
            session, court.id, case_dedupe.number_key(court_id=court.id, case_no_text=case_no)
        )
        case = find_case(session, court, cnr=cnr, case_no=case_no)
    if case is not None:
        if cnr and case.cnr is None:
            case.cnr, case.is_provisional = cnr, True
        if case_no and not case.case_no_text:
            case.case_no_text = case_no
        return case, False
    case = Case(
        cnr=cnr,
        court_id=court.id,
        case_no_text=case_no,
        ref_no=allocate_case_ref_no(session, court),
        first_seen_source=source,
        is_provisional=True,
    )
    _fill_from_case_no(case, case_no, session, court)
    session.add(case)
    session.flush()
    emit_event(
        session, EventType.CASE_CREATED, case, {"cnr": cnr, "case_no": case_no, "source": source.value}
    )
    return case, True


def _fill_from_case_no(case: Case, case_no: str | None, session: Session, court: Court) -> None:
    """`WP(C)/4189/2016` → type text, number, year and the case-type row when the short name is known."""
    if not case_no:
        return
    parts = case_no.rsplit("/", 2)
    if len(parts) != 3:
        return
    t, n, y = parts
    case.case_type_text = case.case_type_text or t.strip()
    case.reg_no = case.reg_no or as_int(n)
    case.reg_year = case.reg_year or as_int(y)
    if case.case_type_id is None:
        ct = session.scalar(
            select(CaseType).where(CaseType.court_id == court.id, CaseType.short_name == t.strip())
        )
        if ct is not None:
            case.case_type_id = ct.id


def emit_event(
    session: Session,
    kind: EventType,
    case: Case | None,
    payload: dict[str, Any],
    dedupe: str | None = None,
    *,
    scoped: bool = False,
    actor_user_id: uuid.UUID | None = None,
) -> bool:
    """One event row, deduplicated by `dedupe_key`. Tracking-card visibility unless `scoped`. True when the row is
    written, False when the dedupe key already exists (row 203, decision 5; callers may ignore it)."""
    key = dedupe or f"{kind.value}:{case.id if case else 'system'}:{payload_sha256(payload)[:16]}"
    exists = session.scalar(select(Event.id).where(Event.dedupe_key == key))
    if exists:
        return False
    session.add(
        Event(
            case_id=case.id if case else None,
            type=kind,
            payload=json.loads(json.dumps(payload, default=str)),
            dedupe_key=key[:300],
            actor_user_id=actor_user_id,
            visibility=EventVisibility.SCOPED if scoped else EventVisibility.TRACKING_CARD,
        )
    )
    return True


# ------------------------------------------------------------------------------------------------ dossier


@dataclass
class ApplyReport:
    case_id: uuid.UUID
    cnr: str | None
    changed: bool
    snapshot_new: bool
    counts: dict[str, int] = field(default_factory=dict)
    status_changes: dict[str, tuple[Any, Any]] = field(default_factory=dict)


def _bench_for(session: Session, court: Court, data: dict[str, Any]) -> Bench | None:
    bid = as_int(data.get("bench_id"))
    if bid is None:
        return None
    bench = session.scalar(select(Bench).where(Bench.court_id == court.id, Bench.bench_id == bid))
    if bench is None:
        bench = Bench(court_id=court.id, bench_id=bid)
        session.add(bench)
    name, btype = as_text(data.get("bench_name"), 100), as_int(data.get("bench_type"))
    if name:
        bench.bench_name = name
    if btype is not None:
        bench.bench_type_code = btype
    coram = as_text(data.get("coram"))
    if coram:
        bench.judge_names = coram
    bench.last_seen = _now()
    session.flush()
    return bench


def _court_for(session: Session, case: Case, data: dict[str, Any]) -> Court:
    est = as_text(data.get("est_code"), 10)
    if est:
        court = session.scalar(select(Court).where(Court.est_code == est))
        if court is not None:
            case.court_id = court.id
            return court
    return session.get(Court, case.court_id)


def _dc_absent(v: Any, limit: int | None = None) -> str | None:
    """A District Court text where `0` or spaces mean none (coverage addendum §F.2: `goshwara_no`, `reason_for_rej`,
    `pet_adv_cd`)."""
    t = as_text(v, limit)
    return None if t in (None, "0") else t


def is_dc(court: Court | None) -> bool:
    return court is not None and court.napix_family == NapixFamily.DC


def apply_core_fields(session: Session, case: Case, data: dict[str, Any], court: Court) -> None:
    """The scalar paths shared by the dossier and Current Status (§C; §F.2 for a District Court case)."""
    dc = is_dc(court)
    case.court_est_name = (
        as_text(data.get("court_est_name"), 200)
        or as_text(data.get("establishment_name"), 200)
        or case.court_est_name
    )
    type_reg = as_text(data.get("type_name_reg") or data.get("type_name"), 60)
    if type_reg:
        case.case_type_text = type_reg
    ctid = as_int(data.get("case_type_id"))
    if ctid is not None:
        ct = session.scalar(
            select(CaseType).where(CaseType.court_id == court.id, CaseType.case_type_code == ctid)
        )
        if ct is not None:
            case.case_type_id = ct.id
    elif case.case_type_id is None and type_reg:
        ct = session.scalar(
            select(CaseType).where(CaseType.court_id == court.id, CaseType.short_name == type_reg)
        )
        if ct is not None:
            case.case_type_id = ct.id
    reg_no, reg_year = as_int(data.get("reg_no")), as_int(data.get("reg_year"))
    if reg_no is not None:
        case.reg_no = reg_no
    if reg_year is not None:
        case.reg_year = reg_year
    cn = case_no_text(case.case_type_text, case.reg_no, case.reg_year)
    if cn:
        case.case_no_text = cn
    type_fil = as_text(data.get("type_name_fil"), 60)
    if type_fil:
        case.filing_case_type_text = type_fil
        ct = session.scalar(
            select(CaseType).where(CaseType.court_id == court.id, CaseType.short_name == type_fil)
        )
        if ct is not None:
            case.filing_case_type_id = ct.id
    fil_no, fil_year = as_int(data.get("fil_no")), as_int(data.get("fil_year"))
    if fil_no is not None:
        case.filing_no = fil_no
    if fil_year is not None:
        case.filing_year = fil_year
    fn = case_no_text(case.filing_case_type_text or case.case_type_text, case.filing_no, case.filing_year)
    if fn:
        case.filing_no_text = fn
    for src, dst in (
        ("date_of_filing", "filing_date"),
        ("dt_regis", "registration_date"),
        ("date_first_list", "date_first_list"),
        ("date_last_list", "last_hearing_date"),
        ("date_of_decision", "disposal_date"),
        ("date_filing_disp", "date_filing_disp"),
        ("date_judgement_pronounced", "date_judgement_pronounced"),
        ("date_judgement_reserved", "date_judgement_reserved"),
    ):
        if src in data:
            setattr(case, dst, as_date(data.get(src)))
    if "date_next_list" in data:
        case.next_hearing_date = as_date(data.get("date_next_list"))
    if "purpose_name" in data:
        case.next_purpose = as_text(data.get("purpose_name"), 200)
    pend = as_text(data.get("pend_disp"))
    if pend:
        case.status = {"P": CaseStatus.PENDING, "D": CaseStatus.DISPOSED}.get(
            pend.upper()[:1], CaseStatus.UNKNOWN
        )
        if case.status == CaseStatus.DISPOSED and case.closed_at is None:
            case.closed_at = _now()
    if "disp_name" in data:  # the District Court dossier's name for the nature of disposal (§F.2)
        case.disposal_nature = as_text(data.get("disp_name"), 200)
    for src, dst, lim in (
        ("disposal_type", "disposal_type", 200),
        ("disp_nature", "disposal_nature", 200),
        ("short_order", "short_order", None),
        ("reason_for_rej", "reason_for_rej", None),
        ("goshwara_no", "goshwara_no", 10),
        ("bench_name", "bench_name", 100),
        ("coram", "coram", None),
        ("desgname", "coram_designation", 100),
        ("judicial_branch", "judicial_branch", 200),
        ("fir_no", "fir_no", 40),
        ("police_station", "police_station", 200),
        ("police_st_code", "police_st_code", 20),
        ("uniform_code", "uniform_code", 20),
        ("main_matter", "main_matter_text", 200),
        ("pet_name", "petitioner_summary", None),
        ("res_name", "respondent_summary", None),
        ("pet_adv", "pet_advocate", None),
        ("res_adv", "res_advocate", None),
        ("state_name", "state_name_as_listed", 100),
        ("dist_name", "district_name_as_listed", 100),
    ):
        if src in data:
            setattr(case, dst, as_text(data.get(src), lim))
    if dc:
        for src in ("goshwara_no", "reason_for_rej"):
            if src in data:
                setattr(case, src, _dc_absent(data.get(src), 10 if src == "goshwara_no" else None))
    # District Court paths (§F.2): civil or criminal, the court room (an int in the dossier, a string in Current
    # Status) and the court's masking flags; names are kept exactly as the court gave them
    if "ci_cri" in data:
        case.ci_cri = as_int(data.get("ci_cri"))
    if "court_no" in data:
        case.court_no = as_text(data.get("court_no"), 10)
    for src, dst in (
        ("hide_pet_name", "hide_pet_name"),
        ("hide_res_name", "hide_res_name"),
        ("hide_partyname_est", "hide_party_names"),
    ):
        if src in data:
            setattr(case, dst, as_bool_yn(data.get(src)))
    if "fir_year" in data:
        case.fir_year = as_int(data.get("fir_year"))
    if "bench_type" in data:
        case.bench_type_code = as_int(data.get("bench_type"))
    bench = _bench_for(session, court, data)
    if bench is not None:
        case.bench_id, case.napix_bench_id = bench.id, bench.bench_id
    cat = data.get("category_details") or {}
    if isinstance(cat, dict):
        if "category" in cat:
            case.category = as_text(cat.get("category"))
            case.category_code = leading_code(cat.get("category"))
        if "sub_category" in cat:
            case.sub_category = as_text(cat.get("sub_category"))
    doc = data.get("document_details") or {}
    if isinstance(doc, dict):
        case.filing_state_code = as_int(doc.get("case_state_code"))
        case.filing_district_code = as_int(doc.get("case_dist_code"))
    if dc:
        # by the District Court codes (§F.2): `states.dc_state_code`, `districts.dc_dist_code`; never by a guess
        st_code, dist_code = as_int(data.get("state_code")), as_int(data.get("district_code"))
        if st_code is not None:
            st = session.scalar(select(State).where(State.dc_state_code == st_code))
            if st is not None:
                case.state_id = st.id
        if dist_code is not None:
            d = session.scalar(select(District).where(District.dc_dist_code == dist_code).limit(1))
            if d is not None:
                case.district_id = d.id
        return
    state_name = as_text(data.get("state_name"), 100)
    if state_name:
        st = session.scalar(select(State).where(State.name.ilike(state_name)))
        if st is not None:
            case.state_id = st.id
    dist_name = as_text(data.get("dist_name"), 100)
    if dist_name:
        d = session.scalar(
            select(District)
            .where((District.ecourts_name.ilike(dist_name)) | (District.name.ilike(dist_name)))
            .limit(1)
        )
        if d is not None:
            case.district_id = d.id


def _sync_parties(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (p.role, p.party_no): p
        for p in session.scalars(select(CaseParty).where(CaseParty.case_id == case.id)).all()
    }
    seen: set[tuple[PartyRole, int]] = set()
    for role, name_key, extra_key, heir_key in (
        (PartyRole.PETITIONER, "pet_name", "pet_extra_party", "pet_legal_heir"),
        (PartyRole.RESPONDENT, "res_name", "res_extra_party", "res_legal_heir"),
    ):
        names: list[tuple[int, str]] = []
        first = as_text(data.get(name_key))
        if first:
            names.append((1, first))
        extras = numbered_values(data.get(extra_key), "party_no")
        # extra parties are numbered from 1 in their own block; the printed main party is the summary line
        offset = 1 if first and extras and extras[0][0] == 1 else 0
        names.extend((n + offset, t) for n, t in extras)
        heir = as_bool_yn(data.get(heir_key)) if heir_key in data else None
        for party_no, name in names:
            key = (role, party_no)
            seen.add(key)
            row = existing.get(key)
            if row is None:
                session.add(
                    CaseParty(
                        case_id=case.id,
                        role=role,
                        party_no=party_no,
                        name=name,
                        name_normalised=normalise_name(name),
                        has_legal_heir=heir,
                    )
                )
                counts["case_parties"] = counts.get("case_parties", 0) + 1
            else:
                if row.name != name:
                    row.name, row.name_normalised = name, normalise_name(name)
                row.has_legal_heir = heir if heir is not None else row.has_legal_heir
                row.is_current = True
    for key, row in existing.items():
        if key not in seen and row.is_current:
            row.is_current = False


def _sync_advocates(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (a.side, a.name_as_listed): a
        for a in session.scalars(select(CaseAdvocate).where(CaseAdvocate.case_id == case.id)).all()
    }
    seen: set[tuple[AdvocateSide, str]] = set()
    for side, key in ((AdvocateSide.PETITIONER, "pet_adv"), (AdvocateSide.RESPONDENT, "res_adv")):
        text = as_text(data.get(key))
        if not text:
            continue
        pieces = (
            [p.strip() for p in text.split(",") if p.strip()]
            if "," in text and not text.upper().startswith(("SC,", "GA,", "PP,"))
            else [text]
        )
        names, codes = split_advocates(pieces if len(pieces) > 1 else [text])
        for name in names:
            k = (side, name[:300])
            seen.add(k)
            if k not in existing:
                session.add(CaseAdvocate(case_id=case.id, side=side, name_as_listed=name[:300]))
                counts["case_advocates"] = counts.get("case_advocates", 0) + 1
            else:
                existing[k].is_current = True
        for code in codes:
            k = (side, code[:300])
            seen.add(k)
            if k not in existing:
                session.add(
                    CaseAdvocate(
                        case_id=case.id, side=side, name_as_listed=code[:300], counsel_code=code[:60]
                    )
                )
                counts["case_advocates"] = counts.get("case_advocates", 0) + 1
            else:
                existing[k].is_current = True
                existing[k].counsel_code = existing[k].counsel_code or code[:60]
    for k, row in existing.items():
        if k not in seen and row.is_current:
            row.is_current = False
    _sync_dc_advocates(session, case, data, existing, counts)


def _extra_advocate_names(v: Any) -> list[str]:
    """`pet_extra_adv` / `res_extra_adv` (seen only as null, not in the specification; §F.2): the names of a numbered
    dict, a list or a comma-separated text, when they ever arrive."""
    if isinstance(v, dict):
        items: list[Any] = list(v.values())
    elif isinstance(v, list):
        items = v
    elif isinstance(v, str):
        items = v.split(",")
    else:
        return []
    return [t for t in (as_text(x, 300) for x in items if not isinstance(x, dict | list)) if t]


def _sync_dc_advocates(
    session: Session,
    case: Case,
    data: dict[str, Any],
    existing: dict[tuple[AdvocateSide, str], CaseAdvocate],
    counts: dict[str, int],
) -> None:
    """The District Court's advocate paths (§F.2): `pet_adv_bar_reg` / `res_adv_bar_reg` and `pet_adv_cd` /
    `res_adv_cd` (`'0'` read as absent) on the side's main advocate row, the advocates master by bar number when it is
    given, and the extra advocates as rows of their side."""
    session.flush()
    rows = {
        (a.side, a.name_as_listed): a
        for a in session.scalars(select(CaseAdvocate).where(CaseAdvocate.case_id == case.id)).all()
    }
    for side, p in ((AdvocateSide.PETITIONER, "pet"), (AdvocateSide.RESPONDENT, "res")):
        for name in _extra_advocate_names(data.get(f"{p}_extra_adv")):
            if (side, name) not in rows:
                row = CaseAdvocate(case_id=case.id, side=side, name_as_listed=name)
                session.add(row)
                rows[(side, name)] = row
                counts["case_advocates"] = counts.get("case_advocates", 0) + 1
            else:
                rows[(side, name)].is_current = True
        bar_key, code_key = f"{p}_adv_bar_reg", f"{p}_adv_cd"
        if bar_key not in data and code_key not in data:
            continue
        main = as_text(data.get(f"{p}_adv"), 300)
        row = rows.get((side, main)) if main else None
        if row is None:
            continue
        bar = as_text(data.get(bar_key), 40)
        if code_key in data:
            row.court_adv_code = _dc_absent(data.get(code_key), 20)
        if bar_key in data:
            row.bar_reg_no = bar
        if bar:
            adv = session.scalar(select(Advocate).where(Advocate.bar_reg_no == bar))
            if adv is None:
                adv = Advocate(bar_reg_no=bar, name=main[:200], name_normalised=normalise_name(main)[:200])
                session.add(adv)
                session.flush()
            row.advocate_id = adv.id


def _sync_processes(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    """`processes[]` (§F.2) → `case_processes` by the court's `process_id`; a process that leaves a later dossier is
    kept."""
    if "processes" not in data:
        return
    existing = {
        p.process_id: p
        for p in session.scalars(select(CaseProcess).where(CaseProcess.case_id == case.id)).all()
    }
    for _n, row in block_items(data.get("processes")):
        pid = as_text(row.get("process_id"), 60)
        if not pid:
            continue
        p = existing.get(pid)
        if p is None:
            p = CaseProcess(case_id=case.id, process_id=pid)
            session.add(p)
            existing[pid] = p
            counts["case_processes"] = counts.get("case_processes", 0) + 1
        p.process_date = as_date(row.get("process_date"))
        p.process_title = as_text(row.get("process_title"))
        p.raw = row


def _sync_acts(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (a.act_name_as_listed, a.section)
        for a in session.scalars(select(CaseAct).where(CaseAct.case_id == case.id)).all()
    }
    for _n, row in block_items(data.get("acts")):
        name, section = as_text(row.get("actname"), 300), as_text(row.get("section"), 200) or ""
        if not name or (name, section) in existing:
            continue
        session.add(CaseAct(case_id=case.id, act_name_as_listed=name, section=section))
        existing.add((name, section))
        counts["case_acts"] = counts.get("case_acts", 0) + 1


def _sync_orders(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (o.order_no, o.order_date): o
        for o in session.scalars(select(Order).where(Order.case_id == case.id)).all()
    }
    for block, kind in (("interimorder", OrderKind.INTERIM), ("finalorder", OrderKind.FINAL)):
        for _n, row in block_items(data.get(block)):
            no, d = as_text(row.get("order_no"), 20), as_date(row.get("order_date"))
            if not no or d is None:
                continue
            o = existing.get((no, d))
            details = as_text(row.get("order_details"), 200)
            k = (
                OrderKind.JUDGMENT
                if details and "JUDG" in details.upper() and kind == OrderKind.FINAL
                else kind
            )
            if o is None:
                o = Order(case_id=case.id, order_no=no, order_date=d, kind=k)
                session.add(o)
                existing[(no, d)] = o
                counts["orders"] = counts.get("orders", 0) + 1
            o.kind = k
            o.order_details = details
            o.order_judge_name = as_text(row.get("order_judge_name"))
            o.date_judgement_pronounced = as_date(row.get("date_judgement_pronounced"))
            o.date_judgement_reserved = as_date(row.get("date_judgement_reserved"))


def _sync_hearings(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    """`historyofcasehearing[]` → the case's court hearing rows (design show-business-row-fixes, row 356, decision 3).
    Only court rows (source not `manual`) are read and written: an officer's `manual` row (Update After Hearing) is
    never changed by a full record, and the court's hearing of the same date and purpose is its own `dossier` row beside
    it (the partial unique index `ix_case_hearings_court_key`, migration 0054). A (date, purpose) not yet held first
    adopts a `show_business` row of the date (row 221 decision 9), which takes the record's purpose, so the next full
    record matches it by the court's own key (row 349)."""
    # design show-business-new-hearings-advisories, decision 6: the case row lock (the statement of
    # `workflow_common.lock_case`, which `apply_dossier` takes later anyway) before the hearing rows are read, so a Show
    # Business write of the same case in the other worker slot is seen, never doubled
    session.execute(select(Case.id).where(Case.id == case.id).with_for_update())
    existing = {
        (h.business_date, h.purpose): h
        for h in session.scalars(
            select(CaseHearing).where(
                CaseHearing.case_id == case.id, CaseHearing.source != HearingSource.MANUAL
            )
        ).all()
    }
    for _n, row in block_items(data.get("historyofcasehearing")):
        bd = as_date(row.get("business_date"))
        purpose = as_text(row.get("purpose_of_listing"), 200) or ""
        h = existing.get((bd, purpose))
        if h is None:
            # design show-business-new-hearings, decision 9: a Show Business row of the date is adopted by the first
            # new (date, purpose), so the court's text never stays on an orphan row; it takes the record's purpose
            # (row 356: an officer's row no longer holds the court's key)
            orphan = next(
                (x for (d, _p), x in existing.items() if d == bd and x.source == HearingSource.SHOW_BUSINESS),
                None,
            )
            if orphan is not None:
                del existing[(bd, orphan.purpose)]
                h = orphan
                h.purpose = purpose
            else:
                h = CaseHearing(
                    case_id=case.id, business_date=bd, purpose=purpose, source=HearingSource.DOSSIER
                )
                session.add(h)
                counts["case_hearings"] = counts.get("case_hearings", 0) + 1
            existing[(bd, purpose)] = h
        if h.source == HearingSource.SHOW_BUSINESS:
            h.source = HearingSource.DOSSIER
        h.hearing_date = as_date(row.get("hearing_date"))
        h.bench_text = as_text(row.get("judge_name"))
        h.causelist_type = as_text(row.get("causelist_type"), 60)
        if "desgname" in row:
            h.judge_designation = as_text(row.get("desgname"), 100)


def _sync_applications(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        a.ia_number: a
        for a in session.scalars(select(CaseApplication).where(CaseApplication.case_id == case.id)).all()
    }
    for _n, row in block_items(data.get("iafiling")):
        ia = as_text(row.get("ia_number"), 80)
        if not ia:
            continue
        a = existing.get(ia)
        if a is None:
            a = CaseApplication(case_id=case.id, ia_number=ia)
            session.add(a)
            existing[ia] = a
            counts["case_applications"] = counts.get("case_applications", 0) + 1
        a.party_name = as_text(row.get("ia_pet_name"))
        a.status = (as_text(row.get("ia_pend_disp")) or "")[:1] or None
        a.filing_date = as_date(row.get("date_of_filing"))
        a.raw = row


def _sync_objections(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    """`objections` is one flat block: objection1…n with one scrutiny/compliance/receipt date set."""
    block = data.get("objections")
    items: list[tuple[int, dict[str, Any]]]
    if isinstance(block, dict) and any(k.startswith("objection") for k in block):
        common = {k: v for k, v in block.items() if not k.startswith("objection")}
        items = [(n, {**common, "objection": t}) for n, t in numbered_values(block, "objection")]
    else:
        items = [(n, row) for n, row in block_items(block)]
    existing = {
        (o.scrutiny_date, o.seq): o
        for o in session.scalars(select(CaseObjection).where(CaseObjection.case_id == case.id)).all()
    }
    for n, row in items:
        sd = as_date(row.get("scrutiny_date"))
        if sd is None:
            continue
        o = existing.get((sd, n))
        if o is None:
            o = CaseObjection(case_id=case.id, seq=n, scrutiny_date=sd)
            session.add(o)
            existing[(sd, n)] = o
            counts["case_objections"] = counts.get("case_objections", 0) + 1
        o.objection = as_text(row.get("objection"))
        o.compliance_by_date = as_date(row.get("objections_compliance_by_date"))
        o.receipt_date = as_date(row.get("obj_reciept_date") or row.get("obj_receipt_date"))
        o.raw = row


def _sync_transfers(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (t.transfer_date, t.to_court_text)
        for t in session.scalars(select(CaseTransfer).where(CaseTransfer.case_id == case.id)).all()
    }
    for _n, row in block_items(data.get("transfer")):
        td = as_date(row.get("transfer_date"))
        to = as_text(row.get("to_court_no_desgname"), 300) or ""
        if (td, to) in existing:
            continue
        session.add(
            CaseTransfer(
                case_id=case.id,
                transfer_date=td,
                from_court_text=as_text(row.get("from_court_no_desgname"), 300),
                to_court_text=to,
                raw=row,
            )
        )
        existing.add((td, to))
        counts["case_transfers"] = counts.get("case_transfers", 0) + 1


def _sync_writ_info(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        w.appellate_case_number
        for w in session.scalars(select(CaseWritInfo).where(CaseWritInfo.case_id == case.id)).all()
    }
    for _n, row in block_items(data.get("writinfo")):
        no = as_text(row.get("appellate_case_number"), 200)
        if not no or no in existing:
            continue
        session.add(
            CaseWritInfo(
                case_id=case.id,
                appellate_case_number=no,
                appellate_authority=as_text(row.get("appellate_authority"), 200),
                raw=row,
            )
        )
        existing.add(no)
        counts["case_writ_info"] = counts.get("case_writ_info", 0) + 1


def _sync_links(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        (k.to_case_no_text, k.kind)
        for k in session.scalars(select(CaseLink).where(CaseLink.from_case_id == case.id)).all()
    }

    def add(kind: LinkKind, to_no: str, to_cnr: str | None = None, filing: str | None = None) -> None:
        if (to_no, kind) in existing:
            return
        to_case = session.scalar(select(Case).where(Case.cnr == to_cnr)) if to_cnr else None
        session.add(
            CaseLink(
                from_case_id=case.id,
                to_case_id=to_case.id if to_case else None,
                to_case_no_text=to_no,
                to_cnr=to_cnr,
                filing_number_text=filing,
                kind=kind,
                source=LinkSource.DOSSIER,
            )
        )
        existing.add((to_no, kind))
        counts["case_links"] = counts.get("case_links", 0) + 1

    mm_cino = as_text(data.get("main_matter_cino"), 16)
    mm = as_text(data.get("main_matter"), 200)
    if mm_cino or mm:
        add(LinkKind.MAIN_MATTER, mm or mm_cino or "", mm_cino)
    for _n, row in block_items(data.get("link_cases")):
        no = as_text(row.get("case_number"), 200)
        fil = as_text(row.get("filing_number"), 200)
        if no or fil:
            add(LinkKind.LINKED, no or fil or "", None, fil)


def _sync_lower_courts(session: Session, case: Case, data: dict[str, Any], counts: dict[str, int]) -> None:
    existing = {
        lc.level: lc
        for lc in session.scalars(select(CaseLowerCourt).where(CaseLowerCourt.case_id == case.id)).all()
    }
    for level, prefix in (
        (LowerCourtLevel.APPELLATE, "lower_court_"),
        (LowerCourtLevel.TRIAL, "trial_lower_court_"),
    ):
        name = as_text(data.get(prefix + "name"), 300)
        caseno = as_text(data.get(prefix + "caseno"), 200)
        dec = as_date(data.get(prefix + "dec_dt"))
        if caseno in {"0", "", None}:
            caseno = None
        if not (name or caseno or dec):
            continue
        lc = existing.get(level)
        if lc is None:
            lc = CaseLowerCourt(case_id=case.id, level=level)
            session.add(lc)
            existing[level] = lc
            counts["case_lower_courts"] = counts.get("case_lower_courts", 0) + 1
        lc.court_name, lc.case_no_text, lc.decision_date = name, caseno, dec
        lc.raw = {k: v for k, v in data.items() if k.startswith(prefix)}


@dataclass(frozen=True)
class SnapshotRef:
    """Where a block lives in `napix_responses` (design storage-tidy-up, decision 1): the answer's id, and the block's
    top-level key inside it (None when the block is the whole answer, as for a dossier)."""

    response_id: uuid.UUID
    payload_key: str | None


def snapshot_ref(session: Session, recorder: Any, result: Any, block: Any) -> SnapshotRef | None:
    """The stored answer holding `block`, written at once through `recorder.store_now`; None (the snapshot keeps its
    own payload) when there is no recorder or result, the block is not the answer or one of its top-level values (by
    identity, so a batch with two equal blocks names the one applied), the hashes differ, or the write fails. `session`
    is the caller's, used by a recorder without a session factory (the queue runner)."""
    if recorder is None or result is None:
        return None
    try:
        data = getattr(result, "data", None)
        if data is None:
            return None
        key: str | None
        if block is data:
            key = None
        elif isinstance(data, dict):
            key = next((k for k, v in data.items() if v is block), None)
            if key is None or len(key) > 40:
                return None
        else:
            return None
        if payload_sha256(block) != payload_sha256(data if key is None else data[key]):
            return None
        rid = recorder.store_now(session, result)
    except Exception as exc:  # noqa: BLE001 — the payload is kept instead; nothing verbatim is lost
        log.warning("snapshot answer not stored; the snapshot keeps its payload", error=type(exc).__name__)
        return None
    return SnapshotRef(rid, key) if rid is not None else None


def snapshot_block(session: Session, snapshot: CaseSnapshot) -> Any:
    """The snapshot's block, rebuilt exactly (design storage-tidy-up, decision 2): its own payload, else the answer it
    names, or that answer's `payload_key` value. Its `payload_sha256` equals `snapshot.payload_sha256`."""
    if snapshot.payload is not None or snapshot.response_id is None:
        return snapshot.payload
    return session.execute(
        text(
            "SELECT CASE WHEN CAST(:key AS text) IS NULL THEN payload ELSE payload -> CAST(:key AS text) END "
            "FROM napix_responses WHERE id = :id"
        ),
        {"key": snapshot.payload_key, "id": snapshot.response_id},
    ).scalar_one()


def _snapshot(
    session: Session, case: Case, source: SnapshotSource, data: Any, ref: SnapshotRef | None = None
) -> bool:
    """A new version of the case's block (True), or the same block seen again (False: `last_seen_at` bumped). With
    `ref` the row names the stored answer and keeps no payload; without one it keeps the payload. A row seen again that
    still holds its own payload and no answer is healed when `ref` is given (decision 7)."""
    sha = payload_sha256(data)
    snap = session.scalar(
        select(CaseSnapshot).where(CaseSnapshot.case_id == case.id, CaseSnapshot.payload_sha256 == sha)
    )
    if snap is not None:
        snap.last_seen_at = _now()
        if ref is not None and snap.response_id is None and snap.payload is not None:
            snap.response_id, snap.payload_key, snap.payload = ref.response_id, ref.payload_key, None
        return False
    session.add(
        CaseSnapshot(
            case_id=case.id,
            source=source,
            payload_sha256=sha,
            response_id=ref.response_id if ref is not None else None,
            payload_key=ref.payload_key if ref is not None else None,
            payload=None if ref is not None else json.loads(json.dumps(data, default=str)),
        )
    )
    return True


def apply_dossier(
    session: Session, case: Case, data: dict[str, Any], *, ref: SnapshotRef | None = None
) -> ApplyReport:
    """Search by CNR → every table of §C. Returns what changed. `ref` names the stored answer the snapshot points to
    (`snapshot_ref`); the dossier itself is not copied to `cases.raw` or `orders.raw` (design storage-tidy-up,
    decision 5)."""
    cino = as_text(data.get("cino"), 16)
    if cino and case.cnr and cino.upper() != case.cnr.upper():
        raise ValueError(f"dossier is for {cino}, not {case.cnr}")
    if cino and not case.cnr:
        case.cnr = cino.upper()
    new = _snapshot(session, case, SnapshotSource.CNR, data, ref)
    was_disposed = case.status == CaseStatus.DISPOSED
    previous_status = case.status
    court = _court_for(session, case, data)
    counts: dict[str, int] = {}
    apply_core_fields(session, case, data, court)
    _sync_parties(session, case, data, counts)
    _sync_advocates(session, case, data, counts)
    _sync_acts(session, case, data, counts)
    _sync_orders(session, case, data, counts)
    _sync_hearings(session, case, data, counts)
    _sync_applications(session, case, data, counts)
    _sync_objections(session, case, data, counts)
    _sync_transfers(session, case, data, counts)
    _sync_writ_info(session, case, data, counts)
    _sync_links(session, case, data, counts)
    _sync_lower_courts(session, case, data, counts)
    _sync_processes(session, case, data, counts)
    case.is_provisional = False
    case.dossier_stale = False
    case.last_full_refresh_at = _now()
    # design close-case, decision 11: the court's status reads pending while the department's closure is open
    from aslms.services import case_closure

    reopened = case_closure.reopen_on_court_status(session, case, previous_status=previous_status)
    if case.status == CaseStatus.DISPOSED and not was_disposed:
        emit_event(
            session,
            EventType.CASE_DISPOSED,
            case,
            {"cnr": case.cnr, "disposal_date": case.disposal_date},
            dedupe=f"case_disposed:{case.cnr}:{case.disposal_date}",
        )
    elif was_disposed and case.status == CaseStatus.PENDING:
        # a restored case (design court-data-freshness, decision 4): open again, so the disposal lifecycle mark is
        # cleared (set again by the next disposal) and owners and watchers hear of it through `status_changed`
        case.closed_at = None
        payload: dict[str, Any] = {
            "cnr": case.cnr,
            "status": [CaseStatus.DISPOSED.value, CaseStatus.PENDING.value],
        }
        if reopened is not None:
            payload["reopened"] = True  # design close-case, decision 13: the reopen alert covers it
        emit_event(
            session,
            EventType.STATUS_CHANGED,
            case,
            payload,
            dedupe=f"status_changed:{case.cnr}:pending:{today_ist()}",
        )
    session.flush()
    refresh_search_vector(session, [case.id])
    _attach_watchlist_and_score(session, case)
    _match_next_dates(session, case)
    _refresh_next_hearing(session, case)
    return ApplyReport(case.id, case.cnr, changed=new or bool(counts), snapshot_new=new, counts=counts)


def refresh_search_vector(session: Session, case_ids) -> int:
    """Recomputes `cases.search_vector` with the SQL function of migration 0005 for the given cases (design
    `cases-api`, decision 6). Called after a dossier apply, a cause-list apply and a court-search store; the
    vector is never written by hand."""
    ids = list(dict.fromkeys(i for i in case_ids if i is not None))
    if not ids:
        return 0
    result = session.execute(
        text("UPDATE cases SET search_vector = aslms_case_search_vector(id) WHERE id = ANY(:ids)"),
        {"ids": ids},
    )
    return int(result.rowcount or 0)


def _attach_watchlist_and_score(session: Session, case: Case) -> None:
    """Fills `office_watchlist.case_id` for the case's CNR and scores the case (recommend-and-claim,
    decisions 4 and 14). Scoring failures are recorded by the engine, never raised."""
    from aslms.domain.ownership import OfficeWatchlist
    from aslms.services import matching

    if case.cnr:
        for w in session.scalars(
            select(OfficeWatchlist).where(OfficeWatchlist.cnr == case.cnr, OfficeWatchlist.case_id.is_(None))
        ).all():
            w.case_id = case.id
        session.flush()
    matching.score_cases(session, [case.id], origin=matching.origin_for_dossier(case))


def _match_next_dates(session: Session, case: Case) -> None:
    """The court's next date for the case may have changed: pending next dates read from its orders that it now
    matches become firm (design `next-date-extraction`, the owner's second decision of 17 Oct 2026, point 2). Never
    raises: a failure is recorded and the reader run matches again."""
    if case.next_hearing_date is None:
        return
    from aslms.services import next_dates

    next_dates.match_after_court_change(session, [case.id])


def _refresh_next_hearing(session: Session, case: Case) -> None:
    """The court's record or the orders of the case may have changed: its one next hearing is computed again
    (design `next-date-direct`, Services). Never raises: a failure is recorded and the 5-minute job retries it."""
    from aslms.services import next_hearing

    next_hearing.refresh_after_court_change(session, [case.id])


STATUS_WATCH = (
    "next_hearing_date",
    "last_hearing_date",
    "status",
    "next_purpose",
    "disposal_date",
    "napix_bench_id",
)


def apply_status(
    session: Session, case: Case, block: dict[str, Any], *, ref: SnapshotRef | None = None
) -> ApplyReport:
    """One `cases{n}` block of Current Status → the shared scalar columns; reports which tracked fields
    changed so the caller can refresh the dossier and raise events. `ref` names the stored answer and the block's key
    in it (`snapshot_ref`)."""
    cino = as_text(block.get("cino"), 16)
    if cino and case.cnr and cino.upper() != case.cnr.upper():
        raise ValueError(f"status block is for {cino}, not {case.cnr}")
    before = {k: getattr(case, k) for k in STATUS_WATCH}
    new = _snapshot(session, case, SnapshotSource.CURRENT_STATUS, block, ref)
    court = _court_for(session, case, block)
    apply_core_fields(session, case, block, court)
    case.last_status_refresh_at = _now()
    changes = {k: (before[k], getattr(case, k)) for k in STATUS_WATCH if before[k] != getattr(case, k)}
    if changes:
        case.dossier_stale = True
    session.flush()
    if "next_hearing_date" in changes:
        _match_next_dates(session, case)
        _refresh_next_hearing(session, case)
    return ApplyReport(case.id, case.cnr, changed=bool(changes), snapshot_new=new, status_changes=changes)


def apply_show_business(session: Session, case: Case, data: dict[str, Any]) -> CaseHearing | None:
    """A Show Business answer (§D; §F.3 for the District Court) → the case's hearing of that business date: the
    printed case number (zero-padded, kept as given), the business, the short order and the judge's designation. Row
    choice (design show-business-new-hearings, decision 9): the earliest hearing the dossier wrote for the date, else an
    existing `show_business` row, else a new `show_business` row (purpose '', or "Show Business" beside a cause-list row
    of purpose ''); a `manual` row (an officer's Update After Hearing) or a cause-list row is never written, and a
    `manual` row is left out when the new row is named (design show-business-row-fixes, decision 5). The business and
    short order read `""`, spaces and the sentinels as absent. None when the answer has no business date."""
    from aslms.services.hearing_business import court_text

    bd = as_date(data.get("business_date"))
    if bd is None:
        return None
    rows = session.scalars(
        select(CaseHearing)
        .where(
            CaseHearing.case_id == case.id,
            CaseHearing.business_date == bd,
            CaseHearing.source.in_([HearingSource.DOSSIER, HearingSource.SHOW_BUSINESS]),
        )
        .order_by(CaseHearing.created_at, CaseHearing.id)
    ).all()
    h = next((r for r in rows if r.source == HearingSource.DOSSIER), None) or (rows[0] if rows else None)
    if h is None:
        purpose = ""
        taken = session.scalar(
            select(CaseHearing.id).where(
                CaseHearing.case_id == case.id,
                CaseHearing.business_date == bd,
                CaseHearing.purpose == "",
                CaseHearing.source != HearingSource.MANUAL,
            )
        )
        if taken is not None:
            # a cause-list row of the date already holds purpose '': the court's row is named apart (row 356 decision
            # 5: an officer's `manual` row no longer shares the court's key, so beside it the court's row takes '')
            purpose = "Show Business"
        h = CaseHearing(
            case_id=case.id, business_date=bd, purpose=purpose, source=HearingSource.SHOW_BUSINESS
        )
        session.add(h)
    for src, dst, lim in (
        ("case_number", "case_number_text", 80),
        ("desgname", "judge_designation", 100),
    ):
        if src in data:
            setattr(h, dst, as_text(data.get(src), lim))
    for src, dst in (("business", "business_text"), ("short_order_det", "short_order_text")):
        if src in data:
            setattr(h, dst, court_text(data.get(src)))
    session.flush()
    return h


# ------------------------------------------------------------------------------------------------ references


class CaseNotFound(LookupError):
    """No case for the given reference (HTTP 404)."""


_CNR_RE = re.compile(r"^[A-Z]{4}\d{12}$")


def ref_no_from_url(ref: str) -> str | None:
    """`ASLMS-GHC-CASE-2026-001842` (the URL form) or `ASLMS/GHC/CASE/2026/001842` → the slash form. Office
    codes may contain hyphens, so the last three segments are taken from the right."""
    s = (ref or "").strip().upper()
    if s.startswith("ASLMS/"):
        return s
    if not s.startswith("ASLMS-"):
        return None
    parts = s.split("-")
    if len(parts) < 5:
        return None
    return "/".join(["ASLMS", "-".join(parts[1:-3]), *parts[-3:]])


def resolve_case_ref(session: Session, ref: str) -> Case:
    """A case by id, `ref_no` (slash or dash form, an old `GOA` case number included: DB_STANDARD §3a) or CNR
    (DB_STANDARD §3). Unknown → CaseNotFound."""
    s = (ref or "").strip()
    case = None
    try:
        case = session.get(Case, uuid.UUID(s))
    except ValueError:
        ref_no = ref_no_from_url(s)
        if ref_no is not None:
            case = session.scalar(select(Case).where(Case.ref_no == current_case_ref_no(ref_no)))
        elif _CNR_RE.match(s.upper()):
            case = session.scalar(select(Case).where(Case.cnr == s.upper()))
    if case is None:
        raise CaseNotFound("no such case")
    return case
