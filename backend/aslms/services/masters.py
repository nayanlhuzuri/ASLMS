"""Masters sync (pipeline stage 1): state, district, bench, case-type and act masters from NAPIX, upserted by
the court's own codes. Rows that disappear upstream are deactivated, never deleted. Runs daily, on the admin
button and before a load. Every response is kept verbatim by the recorder; `master_sync_runs` records counts.

The District Court masters (design `manual-case-entry`, decision 27; coverage addendum §F.1; round 2): the state
master sets `states.dc_state_code` (Assam = 18, by exact name), the district master fills `districts.dc_dist_code`
only on an exact-name match (case and spacing ignored), the court-complex master of each district writes one `courts`
row per establishment (`napix_family = dc`, `court_level = dc`, `ref_code = est_code`: the court's own identifier, never
made up; an establishment whose code equals an office code or another court's code is skipped and reported), and the
case-type master of each establishment writes its `case_types`. The High Court case-type master is also synced for
the other seats (`GAHC02`-`GAHC04`) with `sync_hc_case_types`. Each master writes `master_sync_runs`; nothing is ever
deleted. In the queue these are `masters` rows with the refs of `DC_REFS`, run in the District Court window."""

from __future__ import annotations

import html
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aslms.core.errors import IntegrationError, NapixAuthError
from aslms.domain.courts import (
    Act,
    CaseType,
    CaseTypeSource,
    Court,
    CourtLevel,
    District,
    DistrictKind,
    HighCourt,
    MasterKind,
    MasterSyncRun,
    NapixFamily,
    State,
)
from aslms.domain.org import Office
from aslms.integration.napix.dc import NapixDistrictCourt
from aslms.integration.napix.hc import NapixHighCourt
from aslms.services.napix_store import payload_sha256
from aslms.services.napix_values import as_int, as_text, block_items

# eCourts spellings in the NAPIX district master → the seeded district name (DB_STANDARD: codes are matched,
# never guessed; a spelling with no seeded counterpart becomes its own row under Assam).
ECOURTS_DISTRICT_ALIASES = {
    "Kamrup(M)": "Kamrup Metropolitan",
    "Sibsagar": "Sivasagar",
    "Karimganj": "Sribhumi",
    "Biswanath Chariali": "Biswanath",
    "South Salmara": "South Salmara-Mankachar",
}
AGENCY_NAMES = {"CBI", "NIA", "C/O 99 APO"}


@dataclass
class MasterReport:
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    # NAPIX calls that failed and were skipped (each also named in `errors`); the CLI exits 1 when any did
    failed: int = 0

    def call_failed(self, what: str, exc: Exception) -> None:
        self.failed += 1
        self.errors.append(f"{what}: {type(exc).__name__}: {str(exc)[:200]}")

    def add(self, master: str, **kw: int) -> None:
        d = self.counts.setdefault(master, {"rows": 0, "inserted": 0, "updated": 0, "deactivated": 0})
        for k, v in kw.items():
            d[k] = d.get(k, 0) + v


def _now() -> datetime:
    return datetime.now(UTC)


def _record(session: Session, master: MasterKind, rows: Any, rep: dict[str, int]) -> None:
    session.add(
        MasterSyncRun(
            master=master,
            row_count=rep["rows"],
            inserted=rep["inserted"],
            deactivated=rep["deactivated"],
            sha256=payload_sha256(rows),
        )
    )


def sync_state_master(session: Session, rows: list[dict[str, Any]], report: MasterReport) -> None:
    existing = {hc.napix_state_code: hc for hc in session.scalars(select(HighCourt)).all()}
    seen: set[int] = set()
    for row in rows:
        code, name = as_int(row.get("state_code")), as_text(row.get("state_name"), 200)
        if code is None or not name:
            continue
        seen.add(code)
        report.add("state", rows=1)
        hc = existing.get(code)
        if hc is None:
            session.add(HighCourt(napix_state_code=code, name=name))
            report.add("state", inserted=1)
        elif hc.name != name or not hc.is_active:
            hc.name, hc.is_active, hc.deactivated_at = name, True, None
            report.add("state", updated=1)
    for code, hc in existing.items():
        if code not in seen and hc.is_active:
            hc.is_active, hc.deactivated_at = False, _now()
            report.add("state", deactivated=1)
    session.flush()
    _record(session, MasterKind.STATE, rows, report.counts["state"])


def sync_district_master(
    session: Session, rows: list[dict[str, Any]], high_court: HighCourt, state: State, report: MasterReport
) -> None:
    all_districts = session.scalars(select(District)).all()
    by_code = {
        d.ecourts_code: d
        for d in all_districts
        if d.ecourts_code is not None and d.high_court_id == high_court.id
    }
    by_name = {d.name.lower(): d for d in all_districts if d.state_id == state.id}
    by_ecourts_name = {d.ecourts_name.lower(): d for d in all_districts if d.ecourts_name}
    seen: set[int] = set()
    for row in rows:
        code, name = as_int(row.get("dist_code")), as_text(row.get("dist_name"), 100)
        if code is None or not name:
            continue
        seen.add(code)
        report.add("district", rows=1)
        d = by_code.get(code)
        if d is None:
            candidate = by_ecourts_name.get(name.lower()) or by_name.get(
                ECOURTS_DISTRICT_ALIASES.get(name, name).lower()
            )
            if candidate is not None and candidate.ecourts_code is None:
                d = candidate
                d.ecourts_code, d.ecourts_name, d.high_court_id = code, name, high_court.id
                report.add("district", updated=1)
            else:
                d = District(
                    state_id=state.id,
                    high_court_id=high_court.id,
                    ecourts_code=code,
                    ecourts_name=name,
                    name=name if name.lower() not in by_name else f"{name} ({code})",
                    kind=DistrictKind.AGENCY if name in AGENCY_NAMES else DistrictKind.DISTRICT,
                )
                session.add(d)
                by_name[d.name.lower()] = d
                report.add("district", inserted=1)
            by_code[code] = d
        else:
            if d.ecourts_name != name or not d.is_active:
                d.ecourts_name, d.is_active, d.deactivated_at = name, True, None
                report.add("district", updated=1)
    for code, d in by_code.items():
        if code not in seen and d.is_active:
            d.is_active, d.deactivated_at = False, _now()
            report.add("district", deactivated=1)
    session.flush()
    _record(session, MasterKind.DISTRICT, rows, report.counts["district"])


def sync_bench_master(
    session: Session, rows: list[dict[str, Any]], high_court: HighCourt, report: MasterReport
) -> None:
    existing = {c.est_code: c for c in session.scalars(select(Court).where(Court.est_code.isnot(None))).all()}
    # the code a new establishment takes in case numbers: its High Court's existing one (design
    # case-ref-court-prefix, "Data"); never from NAPIX, never made up
    hc_codes = sorted(
        {c.ref_code for c in existing.values() if c.high_court_id == high_court.id and c.ref_code}
    )
    seen: set[str] = set()
    for row in rows:
        est, no, name = (
            as_text(row.get("est_code"), 10),
            as_int(row.get("bench_id")),
            as_text(row.get("bench_name"), 200),
        )
        if not est or not name:
            continue
        seen.add(est)
        report.add("bench", rows=1)
        c = existing.get(est)
        full = f"{high_court.name}, {name}"
        if c is None:
            if len(hc_codes) != 1:
                report.errors.append(
                    f"bench {est} ({name}) skipped: {high_court.name} has "
                    f"{'no court code' if not hc_codes else 'more than one court code'} for case numbers"
                )
                continue
            session.add(
                Court(
                    est_code=est,
                    name=full,
                    high_court_id=high_court.id,
                    napix_bench_no=no,
                    bench_location=name,
                    court_level=CourtLevel.HC,
                    ref_code=hc_codes[0],
                    napix_family=NapixFamily.HC,
                )
            )
            report.add("bench", inserted=1)
        elif (c.bench_location, c.napix_bench_no, c.high_court_id, c.is_active) != (
            name,
            no,
            high_court.id,
            True,
        ):
            c.bench_location, c.napix_bench_no, c.high_court_id = name, no, high_court.id
            c.name = c.name or full
            c.is_active, c.deactivated_at = True, None
            report.add("bench", updated=1)
    for est, c in existing.items():
        if est not in seen and c.is_active and c.high_court_id == high_court.id:
            c.is_active, c.deactivated_at = False, _now()
            report.add("bench", deactivated=1)
    session.flush()
    _record(session, MasterKind.BENCH, rows, report.counts["bench"])


def split_type_name(type_name: str) -> tuple[str | None, str | None]:
    """`WA : Writ Appeal` → (`WA`, `Writ Appeal`); `abc : ` → (`abc`, None)."""
    if " : " in type_name:
        short, _, full = type_name.partition(" : ")
        return as_text(short, 60), as_text(full, 300)
    if type_name.endswith(" :"):
        return as_text(type_name[:-2], 60), None
    return as_text(type_name, 60), None


def sync_case_type_master(
    session: Session,
    rows: list[dict[str, Any]],
    court: Court,
    report: MasterReport,
    *,
    master: MasterKind = MasterKind.CASE_TYPE,
) -> None:
    """One court's case-type master (`case_type`, `type_name`; the District Court's codes are per establishment, so
    every court has its own rows). Only NAPIX rows are touched: a forum's admin types never meet this sync."""
    key = master.value
    existing = {
        ct.case_type_code: ct
        for ct in session.scalars(
            select(CaseType).where(CaseType.court_id == court.id, CaseType.source == CaseTypeSource.NAPIX)
        ).all()
    }
    seen: set[int] = set()
    for row in rows:
        code, name = as_int(row.get("case_type")), as_text(row.get("type_name"), 300)
        if code is None or not name:
            continue
        seen.add(code)
        report.add(key, rows=1)
        short, full = split_type_name(name)
        ct = existing.get(code)
        if ct is None:
            session.add(
                CaseType(
                    court_id=court.id, case_type_code=code, type_name=name, short_name=short, full_name=full
                )
            )
            report.add(key, inserted=1)
        elif (ct.type_name, ct.short_name, ct.full_name, ct.is_active) != (name, short, full, True):
            ct.type_name, ct.short_name, ct.full_name, ct.is_active, ct.deactivated_at = (
                name,
                short,
                full,
                True,
                None,
            )
            report.add(key, updated=1)
    for code, ct in existing.items():
        if code not in seen and ct.is_active:
            ct.is_active, ct.deactivated_at = False, _now()
            report.add(key, deactivated=1)
    report.add(key)  # an empty master still records its run
    session.flush()
    _record(session, master, rows, report.counts[key])


def sync_act_master(session: Session, rows: list[dict[str, Any]], report: MasterReport) -> None:
    """Keyed by (national_act_code, name): the master repeats codes across acts and names across codes.
    Names carry HTML entities (`&#039;`), unescaped here; the verbatim response keeps the original."""
    existing = {(a.national_act_code, a.name): a for a in session.scalars(select(Act)).all()}
    seen: set[tuple[str, str]] = set()
    for row in rows:
        code = as_text(row.get("national_act_code"), 20)
        name = as_text(html.unescape(str(row.get("actname") or "")), 300)
        if not code:
            continue
        name = name or f"(unnamed act {code})"
        report.add("act", rows=1)
        key = (code, name)
        if key in seen:
            report.add("act", duplicates=1)  # exact repeats in the master
            continue
        seen.add(key)
        a = existing.get(key)
        if a is None:
            session.add(Act(national_act_code=code, name=name))
            report.add("act", inserted=1)
        elif not a.is_active:
            a.is_active, a.deactivated_at = True, None
            report.add("act", updated=1)
    for key, a in existing.items():
        if key not in seen and a.is_active:
            a.is_active, a.deactivated_at = False, _now()
            report.add("act", deactivated=1)
    session.flush()
    _record(session, MasterKind.ACT, rows, report.counts["act"])


async def sync_masters(
    session: Session, hc: NapixHighCourt, *, job_run_id: uuid.UUID | None = None
) -> MasterReport:
    """All five masters in one pass (about five calls). The High Court and the state must be seeded."""
    report = MasterReport()
    sync_state_master(session, await hc.state_master(), report)
    high_court = session.scalar(select(HighCourt).where(HighCourt.napix_state_code == int(hc.state_code)))
    if high_court is None:
        raise RuntimeError(f"state code {hc.state_code} is not in the state master")
    state = session.scalar(select(State).where(State.name == "Assam"))
    if state is None:
        raise RuntimeError("seed first: the state Assam is missing")
    sync_district_master(session, await hc.district_master(), high_court, state, report)
    sync_bench_master(session, await hc.bench_master(), high_court, report)
    court = session.scalar(select(Court).where(Court.est_code == hc.est_code))
    if court is None:
        raise RuntimeError(f"establishment {hc.est_code} is not in the bench master")
    sync_case_type_master(session, await hc.case_type_master(), court, report)
    sync_act_master(session, await hc.act_master(), report)
    return report


# ------------------------------------------------------------------------------------------------ District Court

# the queue refs of the District Court masters (kind `masters`; design manual-case-entry, "Services"): run in the
# District Court window. `hc_case_types:<est>` is the High Court case-type master of another seat (High Court window).
DC_STATES = "dc_states"
DC_DISTRICTS = "dc_districts"
DC_COMPLEXES = "dc_complexes:"
DC_CASE_TYPES = "dc_case_types:"
HC_CASE_TYPES = "hc_case_types:"
DC_REF_PREFIX = "dc_"


def is_dc_ref(ref: str) -> bool:
    """Whether a `masters` queue ref calls the District Court APIs (it runs in the District Court window)."""
    return ref.startswith(DC_REF_PREFIX)


def _plain(name: str | None) -> str:
    """The exact-name key: case and spacing ignored, nothing else (the coverage addendum rule: never guessed)."""
    return " ".join((name or "").split()).lower()


def sync_dc_state_master(
    session: Session, rows: list[dict[str, Any]], state: State, report: MasterReport
) -> int | None:
    """Sets `states.dc_state_code` of the held state whose name equals a master row's name exactly; only that state is
    kept (Assam, 18). Returns the code, None when the master does not list the state."""
    code: int | None = None
    for row in rows:
        report.add("dc_state", rows=1)
        if _plain(as_text(row.get("state_name"))) == _plain(state.name):
            code = as_int(row.get("state_code"))
    if code is not None and state.dc_state_code != code:
        state.dc_state_code = code
        report.add("dc_state", updated=1)
    elif code is None:
        report.errors.append(f"the District Court state master does not list {state.name}")
    report.add("dc_state")
    session.flush()
    _record(session, MasterKind.DC_STATE, rows, report.counts["dc_state"])
    return code


def sync_dc_district_master(
    session: Session, rows: list[dict[str, Any]], state: State, report: MasterReport
) -> dict[int, str]:
    """The District Court districts of the state: `districts.dc_dist_code` and `dc_dist_name` on an exact-name match
    only (`ecourts_name` or `name`, case and spacing ignored); an unmatched district is reported and lives on its
    courts only. Returns {dist_code: dist_name} as the master gives them."""
    held = session.scalars(select(District).where(District.state_id == state.id)).all()
    by_name: dict[str, District] = {}
    for d in held:
        for n in (d.name, d.ecourts_name):
            if n:
                by_name.setdefault(_plain(n), d)
    out: dict[int, str] = {}
    unmatched: list[str] = []
    for row in rows:
        code, name = as_int(row.get("dist_code")), as_text(row.get("dist_name"), 100)
        if code is None or not name:
            continue
        report.add("dc_district", rows=1)
        out[code] = name
        d = by_name.get(_plain(name))
        if d is None:
            unmatched.append(f"{name} ({code})")
            continue
        if (d.dc_dist_code, d.dc_dist_name) != (code, name):
            other = next((x for x in held if x.dc_dist_code == code and x.id != d.id), None)
            if other is not None:  # the code moved to another name: the old match is cleared, never guessed
                other.dc_dist_code, other.dc_dist_name = None, None
                session.flush()
            d.dc_dist_code, d.dc_dist_name = code, name
            report.add("dc_district", updated=1)
    if unmatched:
        report.errors.append(
            f"District Court districts with no district of the same name (kept on their courts only): "
            f"{', '.join(unmatched)}"
        )
    report.add("dc_district", unmatched=len(unmatched))
    session.flush()
    _record(session, MasterKind.DC_DISTRICT, rows, report.counts["dc_district"])
    return out


def complex_establishments(data: Any) -> list[tuple[str | None, str, str | None]]:
    """The court-complex answer `{complex{n}: {court_complex_name, establishment{n}: {est_code, court_est_name}}}`
    (flat, no wrapper; notes §10.3) → [(complex name, est_code, court_est_name)] in the court's order."""
    out: list[tuple[str | None, str, str | None]] = []
    if not isinstance(data, dict):
        return out
    for _n, cx in block_items(data):
        cname = as_text(cx.get("court_complex_name"), 200)
        ests = {k: v for k, v in cx.items() if isinstance(v, dict)}
        for _m, est in block_items(ests):
            code = as_text(est.get("est_code"), 10)
            if code:
                out.append((cname, code.upper(), as_text(est.get("court_est_name"), 200)))
    return out


def sync_dc_court_complexes(
    session: Session,
    data: Any,
    dist_code: int,
    dist_name: str | None,
    report: MasterReport,
) -> list[str]:
    """One district's court complexes → one `courts` row per establishment (decision 25). A new establishment takes
    `ref_code = est_code`; one whose code equals an office code or another court's `ref_code` (or is held by a court
    of another family) is skipped and reported, never renamed. An establishment held under another district while
    active keeps its place (Majuli's `ASJR06` stays under the complex where it was first listed); an inactive one moves.
    Establishments of this district no longer listed are deactivated. Returns the est_codes listed for this district
    and held as `dc` courts (the case-type masters to fetch)."""
    listed = complex_establishments(data)
    district = session.scalar(
        select(District).where(District.dc_dist_code == dist_code, District.dc_dist_code.isnot(None))
    )
    office_codes = {c.upper() for c in session.scalars(select(Office.code)).all()}
    courts = session.scalars(select(Court)).all()
    by_est = {c.est_code: c for c in courts if c.est_code}
    ref_codes = {c.ref_code: c for c in courts}
    seen: list[str] = []
    for cname, est, name in listed:
        report.add("dc_court_complex", rows=1)
        if est in seen:
            continue
        court = by_est.get(est)
        if court is not None and court.napix_family != NapixFamily.DC:
            report.errors.append(f"establishment {est} skipped: the code is held by {court.name}")
            report.add("dc_court_complex", collisions=1)
            continue
        if court is None:
            clash = ref_codes.get(est)
            if est in office_codes or clash is not None:
                what = "an office code" if est in office_codes else f"the case-number code of {clash.name}"
                report.errors.append(f"establishment {est} ({name or 'no name'}) skipped: {est} is {what}")
                report.add("dc_court_complex", collisions=1)
                continue
            court = Court(
                est_code=est,
                name=name or est,
                court_level=CourtLevel.DC,
                napix_family=NapixFamily.DC,
                ref_code=est,
                dc_dist_code=dist_code,
                dc_dist_name=dist_name,
                court_complex_name=cname,
                district_id=district.id if district else None,
            )
            session.add(court)
            by_est[est] = ref_codes[est] = court
            report.add("dc_court_complex", inserted=1)
            seen.append(est)
            continue
        if court.is_active and court.dc_dist_code not in (None, dist_code):
            report.errors.append(
                f"establishment {est} is also listed under district {dist_code}; kept under {court.dc_dist_code}"
            )
            report.add("dc_court_complex", also_listed=1)
            continue
        wanted = (name or court.name, dist_code, dist_name, cname, district.id if district else None, True)
        current = (
            court.name,
            court.dc_dist_code,
            court.dc_dist_name,
            court.court_complex_name,
            court.district_id,
            court.is_active,
        )
        if current != wanted:
            (
                court.name,
                court.dc_dist_code,
                court.dc_dist_name,
                court.court_complex_name,
                court.district_id,
                court.is_active,
            ) = wanted
            court.deactivated_at = None
            report.add("dc_court_complex", updated=1)
        seen.append(est)
    for court in courts:
        if (
            court.napix_family == NapixFamily.DC
            and court.dc_dist_code == dist_code
            and court.is_active
            and court.est_code not in seen
        ):
            court.is_active, court.deactivated_at = False, _now()
            report.add("dc_court_complex", deactivated=1)
    report.add("dc_court_complex")
    session.flush()
    _record(session, MasterKind.DC_COURT_COMPLEX, data, report.counts["dc_court_complex"])
    return seen


def dc_court(session: Session, est_code: str) -> Court | None:
    return session.scalar(
        select(Court).where(Court.est_code == est_code.upper(), Court.napix_family == NapixFamily.DC)
    )


def assam(session: Session) -> State:
    state = session.scalar(select(State).where(func.lower(State.name) == "assam"))
    if state is None:
        raise RuntimeError("seed first: the state Assam is missing")
    return state


def district_name_for(session: Session, dist_code: int) -> str | None:
    """A District Court district's name as last given: from the matched district, else from its courts."""
    name = session.scalar(select(District.dc_dist_name).where(District.dc_dist_code == dist_code).limit(1))
    if name:
        return name
    return session.scalar(
        select(Court.dc_dist_name)
        .where(Court.dc_dist_code == dist_code, Court.dc_dist_name.isnot(None))
        .limit(1)
    )


async def sync_dc_case_types(
    session: Session, dc: NapixDistrictCourt, est_code: str, report: MasterReport
) -> bool:
    """One establishment's case-type master (one District Court call). False when the court is not a held `dc`
    court (nothing called)."""
    court = dc_court(session, est_code)
    if court is None:
        report.errors.append(
            f"{est_code} is not a District Court establishment held by ASLMS; case types not fetched"
        )
        return False
    sync_case_type_master(
        session,
        await dc.case_type_master(court.est_code or est_code),
        court,
        report,
        master=MasterKind.DC_CASE_TYPE,
    )
    return True


async def sync_hc_case_types(
    session: Session, hc: NapixHighCourt, est_code: str, report: MasterReport
) -> bool:
    """The High Court case-type master of one seat (`GAHC02`-`GAHC04`; one High Court call through `for_codes`).
    False when the code is not a held High Court seat (nothing called)."""
    court = session.scalar(
        select(Court).where(Court.est_code == est_code.upper(), Court.napix_family == NapixFamily.HC)
    )
    if court is None:
        report.errors.append(f"{est_code} is not a High Court seat held by ASLMS; case types not fetched")
        return False
    sync_case_type_master(session, await hc.for_codes(court.est_code).case_type_master(), court, report)
    return True


async def sync_dc_masters(
    session: Session,
    dc: NapixDistrictCourt,
    *,
    case_types: bool = True,
    commit: Any = None,
) -> MasterReport:
    """Every District Court master in one pass (the CLI's `aslms masters sync --dc`): the state master (1 call), the
    district master (1), the court complexes of each district (about 34) and, with `case_types`, the case-type master
    of each establishment listed (about 250). `commit`, when given, is called after each step, failed or not, so a long
    run keeps what it fetched and the recorder writes every call row.

    A call that fails (no data, wrong parameters, the gateway or a time-out) is counted in `report.failed`, named in
    `report.errors` and skipped, like the queue runner skips the item; nothing held is changed for it (a district
    whose court complexes failed keeps its establishments). A failed district master leaves nothing more to read. An
    authentication error stops the run: every later call would fail the same way."""
    report = MasterReport()
    state = assam(session)

    def done() -> None:
        if commit:
            commit()

    async def step(what: str, call: Any) -> tuple[bool, Any]:
        try:
            return True, await call
        except NapixAuthError:
            raise
        except IntegrationError as exc:
            report.call_failed(what, exc)
            return False, None

    ok, rows = await step("state master", dc.state_master())
    if ok:
        sync_dc_state_master(session, rows, state, report)
    done()
    ok, rows = await step("district master", dc.district_master())
    if not ok:
        done()
        return report
    districts = sync_dc_district_master(session, rows, state, report)
    done()
    ests: list[str] = []
    for code, name in districts.items():
        ok, rows = await step(f"district {code} court complexes", dc.court_complexes(code))
        if ok:
            ests += sync_dc_court_complexes(session, rows, code, name, report)
        done()
    if case_types:
        for est in ests:
            await step(f"establishment {est} case types", sync_dc_case_types(session, dc, est, report))
            done()
    return report


def dc_plan(session: Session) -> dict[str, Any]:
    """What `aslms masters sync --dc` would call, from what is held (no call): the districts and establishments known
    and the calls they cost."""
    dist_codes = sorted(
        set(session.scalars(select(Court.dc_dist_code).where(Court.dc_dist_code.isnot(None))).all())
        | set(session.scalars(select(District.dc_dist_code).where(District.dc_dist_code.isnot(None))).all())
    )
    ests = session.scalars(
        select(Court.est_code).where(Court.napix_family == NapixFamily.DC, Court.is_active.is_(True))
    ).all()
    without_types = session.scalar(
        select(func.count())
        .select_from(Court)
        .where(
            Court.napix_family == NapixFamily.DC,
            Court.is_active.is_(True),
            ~select(CaseType.id).where(CaseType.court_id == Court.id).exists(),
        )
    )
    return {
        "districts_known": len(dist_codes),
        "establishments_known": len(ests),
        "establishments_without_case_types": int(without_types or 0),
        "calls_if_known_lists_hold": 2 + len(dist_codes) + len(ests),
        "note": "a first run learns the districts and establishments from the court (about 286 calls)",
    }
