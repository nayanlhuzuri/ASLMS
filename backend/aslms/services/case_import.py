"""Bulk entry from an Excel sheet (design `manual-case-entry`, round 6, decision 49; backlog row 298): a department's
case register, entered in three audited steps, each row its own claim. The offices-import pattern adapted to
departments.

- **Check** (`check`, no court call): the sheet's size is checked (`CASE_IMPORT_MAX_BYTES`), it is scanned by ClamAV
  before it is read, read in memory with `openpyxl` (`defusedxml` installed) and **never stored**: only its SHA-256,
  name and size and the parsed rows are kept. Every row is checked: the minimum fields (a CNR, or the case type, number
  and year), the court and the case type, repeats inside the sheet, and the cases ASLMS already holds
  (`case_entry.plan_lookup`, the lookup's local half: held by another department, by the department itself, or an
  unclaimed court record). One `case_import.checked` audit row.
- **Check the Court Records** (`start_lookups`): every row that passed and needs a court search is queued as one
  `entry_lookup` row (ref `<import id>:<row no>`, request lane, priority 40, the importer as the person), at most
  `CASE_IMPORT_LOOKUPS_PER_HOUR_HC` / `_DC` an hour per court family (later rows wait an hour more each block). The
  queue runner runs them within the family's window (`queue.DC_ROW_SQL` names the District Court ones) through
  `run_lookup`, which is `case_entry.plan_lookup` then `case_entry.search` as the import's membership, through the
  court's family client in `integration/napix/`; the audit row is `case.search_court` with `via: "import"`, which the
  person's hourly search limit leaves out (queue work, decision 53). With the court switch off nothing is queued: the
  rows answer `unavailable` (`napix_off`), as the form does (owner decision 21). One `case_import.lookups_started` row.
- **Apply** (`apply`): the row states are read again from the database (`refresh`); the plan's 12-character
  fingerprint (the file's SHA-256 and every row's state and court record) must equal the one the administrator
  reviewed, else 409 `fingerprint_changed` and nothing is saved. Then, in one transaction under the import's lock,
  every row is saved with `case_entry.save` exactly as the form saves it (decision 28): a ticked court record is
  confirmed and claimed, a row not found, not checkable or not covered is saved as a manual entry and claimed, each
  with its own `ownership.claim` (`via: "entry"`) and `case_entry.created` rows, the applying officer as claimant. A
  court record held by another department is never claimed; a found record not ticked is skipped. One
  `case_import.applied` audit row with the counts.

The engine never assigns: every claim here is the applying officer's own act for their department (recommend-and-
claim). No CNR is invented: a row without a court record stays a provisional manual entry."""

from __future__ import annotations

import hashlib
import io
import json
import re
import uuid
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from aslms.core.clock import today_ist
from aslms.core.config import Settings
from aslms.domain.cases import Case
from aslms.domain.courts import CaseType, Court, NapixFamily
from aslms.domain.entries import (
    CaseEntryImport,
    CaseEntryImportRow,
    CaseEntryLookup,
    CaseEntryLookupResult,
    CaseEntryOrigin,
    CaseImportRowState,
    CaseImportStatus,
)
from aslms.domain.ops import FetchKind, FetchLane, JobRun, JobStatus
from aslms.domain.org import Office, User, UserMembership
from aslms.domain.reference import Permission
from aslms.services import access, case_entry, ownership, queue
from aslms.services.access import Member
from aslms.services.audit import Actor, snapshot, write_audit
from aslms.services.scanner import Scanner, ScannerUnavailable
from aslms.services.workflow_common import WorkflowError, bad, conflict, primary_owner

ZIP_SIGNATURE = b"PK\x03\x04"
HEADER_SCAN_ROWS = 10
SHEET = "Cases"
ABANDON_AFTER = timedelta(days=7)
ABANDON_JOB = "case-imports-abandon"
PRIORITY = 40  # decision 49, "Jobs": the request lane, below a person's own search (30)
FILE_NAME_MAX = 200

# the columns read, by header text (not by letter); the five identity columns must be present, the rest may be left out
COLUMNS: dict[str, str] = {
    "court": "Court",
    "case_type": "Case Type",
    "number": "Number",
    "year": "Year",
    "filing": "Filing Number?",
    "number_as_printed": "Number as Printed",
    "cnr": "CNR",
    "petitioners": "Petitioners",
    "respondents": "Respondents",
    "our_side": "Our Side",
    "filing_date": "Filing Date",
    "status": "Status",
    "next_hearing_date": "Next Hearing Date",
    "next_purpose": "Next Hearing Purpose",
    "decision_date": "Decision Date",
    "disposal_nature": "Nature of Disposal",
    "subject": "Subject",
    "group": "Insights Group",
    "our_advocates": "Our Advocates",
    "other_advocates": "Other Side's Advocates",
}
REQUIRED = ("court", "case_type", "number", "year", "cnr")
# what each column holds, for the template's instructions sheet
HELP: dict[str, str] = {
    "court": "Required. The court's code (for example GAHC01 or ASKM01) or its name as in ASLMS's court list (the "
    "Courts sheet).",
    "case_type": "The case type's short name as ASLMS lists it for that court (for example WP(C) or OA). Required "
    "with Number and Year; may be left empty when a CNR is given.",
    "number": "The case number (digits only).",
    "year": "The case year (four digits).",
    "filing": "Yes when Number and Year are the filing number, not the registration number. Empty means No.",
    "number_as_printed": "Optional: the number as printed on the papers, when it reads differently.",
    "cnr": "Optional: the 16-character CNR, only for a High Court seat or an Assam district court. A CNR alone is "
    "enough.",
    "petitioners": "Optional: the petitioners' names, separated by semicolons.",
    "respondents": "Optional: the respondents' names, separated by semicolons.",
    "our_side": "Optional: Petitioner, Respondent or Proforma.",
    "filing_date": "Optional: the filing date (a date cell, or DD-MM-YYYY).",
    "status": "Optional: Pending or Disposed. Empty means Pending.",
    "next_hearing_date": "Optional: the next hearing date, today or later (a pending case only).",
    "next_purpose": "Optional: the purpose of the next hearing.",
    "decision_date": "Optional: the decision date (a disposed case only).",
    "disposal_nature": "Optional: the nature of disposal (a disposed case only).",
    "subject": "Optional: the subject of the case, in a few words.",
    "group": "Optional: the Insights group's name, as Enter a Case offers it.",
    "our_advocates": "Optional: our advocates, separated by semicolons; a counsel code in square brackets after a "
    "name, for example: A. Sharma [GA-12].",
    "other_advocates": "Optional: the other side's advocates, as for Our Advocates.",
}
_SPACES = re.compile(r"\s+")
_CODE_IN_BRACKETS = re.compile(r"^(?P<name>.*?)\s*\[(?P<code>[^\]]{1,60})\]\s*$")
_DATE_FORMATS = ("%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d")
# the states a row may be saved from at apply
SAVABLE = (
    CaseImportRowState.FOUND,
    CaseImportRowState.NOT_FOUND,
    CaseImportRowState.UNAVAILABLE,
    CaseImportRowState.NOT_COVERED,
)
# the states no later step changes
SETTLED = (
    CaseImportRowState.ERROR,
    CaseImportRowState.REPEAT_IN_SHEET,
    CaseImportRowState.APPLIED,
    CaseImportRowState.SKIPPED,
)
OPEN_STATUSES = (CaseImportStatus.CHECKED, CaseImportStatus.LOOKING_UP, CaseImportStatus.READY)


def _now() -> datetime:
    return datetime.now(UTC)


class ImportRefused(WorkflowError):
    """A sheet that cannot be taken: `too_large` (413), `bad_file` (400), `infected` (422), `scanner_unavailable`
    (503)."""


class FingerprintChanged(WorkflowError):
    """The plan changed since the administrator reviewed it (409 `fingerprint_changed`); the refreshed row states
    are kept, so the caller commits before answering."""

    def __init__(self, fingerprint: str):
        super().__init__(
            "fingerprint_changed",
            "the sheet's plan changed since it was reviewed (the database changed): review it again and apply "
            f"with the new fingerprint {fingerprint}",
            409,
        )
        self.fingerprint = fingerprint


class LookupsPending(WorkflowError):
    """Apply while a row still waits for its own court lookup (409 `lookups_pending`); the refreshed row states are
    kept, so the caller commits before answering and the review offers Check the Court Records again."""

    def __init__(self, message: str):
        super().__init__("lookups_pending", message, 409)


# ------------------------------------------------------------------------------------------------ reading


def clean(value: Any) -> str:
    """A cell as trimmed text: non-breaking spaces read as spaces, runs of spaces collapsed, a whole number typed as a
    number read as its digits."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    return _SPACES.sub(" ", str(value).replace(" ", " ")).strip()


def _key(value: str) -> str:
    return clean(value).casefold()


@dataclass
class Sheet:
    sha256: str
    size: int
    rows: list[tuple[int, dict[str, str]]] = field(default_factory=list)


def read_sheet(data: bytes, *, max_bytes: int, max_rows: int) -> Sheet:
    """The case rows of the workbook (the sheet "Cases", else the first sheet), by header text: the header row is the
    first row within the first 10 that names both Court and Case Type. Empty rows are skipped. Refuses a file over
    `max_bytes`, one that is not an .xlsx (a zip), a workbook without the header or the identity columns, and more
    than `max_rows` data rows (`ImportRefused`)."""
    if len(data) > max_bytes:
        raise ImportRefused("too_large", f"the sheet is larger than {max_bytes // (1024 * 1024)} MB", 413)
    if not data:
        raise ImportRefused("bad_file", "the file is empty", 400)
    if not data.startswith(ZIP_SIGNATURE):
        raise ImportRefused("bad_file", "the file is not an Excel workbook (.xlsx)", 400)
    import openpyxl  # defusedxml is installed, so openpyxl parses the XML defensively

    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (zipfile.BadZipFile, KeyError, ValueError, OSError, TypeError) as exc:
        raise ImportRefused(
            "bad_file", f"the file cannot be read as a workbook ({exc.__class__.__name__})", 400
        ) from exc
    sheet = Sheet(sha256=hashlib.sha256(data).hexdigest(), size=len(data))
    try:
        ws = next((w for w in book.worksheets if _key(w.title) == _key(SHEET)), None)
        if ws is None:
            if not book.worksheets:
                raise ImportRefused("bad_file", "the workbook has no sheet", 400)
            ws = book.worksheets[0]
        ws.reset_dimensions()  # a stale stored <dimension> would cut or pad the rows (offices-import-followups)
        it = ws.iter_rows(values_only=True)
        header_at, index = None, {}
        wanted = {_key(h): k for k, h in COLUMNS.items()}
        for n, values in enumerate(it, start=1):
            cells = [clean(v) for v in (values or ())]
            keys = {_key(c) for c in cells}
            if _key(COLUMNS["court"]) in keys and _key(COLUMNS["case_type"]) in keys:
                header_at = n
                for i, c in enumerate(cells):
                    k = wanted.get(_key(c))
                    if k is not None and k not in index:
                        index[k] = i
                break
            if n >= HEADER_SCAN_ROWS:
                break
        if header_at is None:
            raise ImportRefused(
                "bad_file",
                f'the sheet "{ws.title}" has no header row naming "Court" and "Case Type" in its first '
                f"{HEADER_SCAN_ROWS} rows: start from the template",
                400,
            )
        missing = [COLUMNS[k] for k in REQUIRED if k not in index]
        if missing:
            raise ImportRefused("bad_file", f'the sheet has no column "{missing[0]}"', 400)
        for n, values in enumerate(it, start=header_at + 1):
            values = values or ()
            row = {k: clean(values[i]) if i < len(values) else "" for k, i in index.items()}
            if not any(row.values()):
                continue
            if len(sheet.rows) >= max_rows:
                raise ImportRefused(
                    "bad_file",
                    f"the sheet has more than {max_rows} case rows: split it into several sheets",
                    400,
                )
            sheet.rows.append((n, row))
    finally:
        book.close()
    if not sheet.rows:
        raise ImportRefused("bad_file", "the sheet has no case rows below its header", 400)
    return sheet


# ------------------------------------------------------------------------------------------------ the template


def template(session: Session) -> bytes:
    """The template workbook: the "Cases" sheet with the header row, "How to Fill" with what each column holds, and
    "Courts" with the active courts' names and codes. Nothing about any case."""
    import openpyxl
    from openpyxl.styles import Font

    book = openpyxl.Workbook()
    ws = book.active
    ws.title = SHEET
    ws.append([COLUMNS[k] for k in COLUMNS])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for i, k in enumerate(COLUMNS, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = max(14, len(COLUMNS[k]) + 4)
    ws.freeze_panes = "A2"
    how = book.create_sheet("How to Fill")
    how.append(["Column", "What to Enter"])
    for cell in how[1]:
        cell.font = Font(bold=True)
    for k, header in COLUMNS.items():
        how.append([header, HELP[k]])
    how.append([])
    how.append(
        [
            "Each Row",
            "One case per row, from row 2 of the Cases sheet. At most 500 rows and 5 MB. Each row applied is your "
            "department's claim of that case.",
        ]
    )
    how.column_dimensions["A"].width = 24
    how.column_dimensions["B"].width = 110
    courts = book.create_sheet("Courts")
    courts.append(["Court", "Code", "Level"])
    for cell in courts[1]:
        cell.font = Font(bold=True)
    for c in session.scalars(
        select(Court).where(Court.is_active.is_(True)).order_by(Court.court_level, Court.name)
    ).all():
        courts.append([c.name, c.est_code or c.ref_code, _level(c)])
    courts.column_dimensions["A"].width = 70
    courts.column_dimensions["B"].width = 12
    courts.column_dimensions["C"].width = 22
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _level(court: Court) -> str:
    from aslms.services.reference import COURT_LEVEL_LABELS

    level = getattr(court.court_level, "value", court.court_level)
    return dict(COURT_LEVEL_LABELS).get(str(level), str(level))


# ------------------------------------------------------------------------------------------------ parsing a row


@dataclass
class Problem:
    column: str
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"column": self.column, "code": self.code, "message": self.message}


class _Refs:
    """The courts, case types and subject groups the rows name, read once per check."""

    def __init__(self, session: Session):
        self.session = session
        self.courts = list(session.scalars(select(Court).where(Court.is_active.is_(True))).all())
        self._types: dict[uuid.UUID, list[CaseType]] = {}
        self.groups = {
            _key(g["label"]): g["id"] for g in case_entry.subject_group_choices(session) if g.get("label")
        }

    def court(self, text_: str) -> tuple[Court | None, str | None]:
        k = _key(text_)
        if not k:
            return None, "the court is required"
        by_code = [c for c in self.courts if _key(c.est_code or "") == k]
        if not by_code:
            by_code = [c for c in self.courts if _key(c.ref_code or "") == k]
        if not by_code:
            by_code = [c for c in self.courts if _key(c.name) == k or _key(c.short_name or "") == k]
        if len(by_code) == 1:
            return by_code[0], None
        if len(by_code) > 1:
            return None, f'"{text_}" names more than one court: use the code from the Courts sheet'
        return None, f'"{text_}" is not an active court in ASLMS (see the Courts sheet)'

    def case_type(self, court: Court, text_: str) -> tuple[CaseType | None, str | None]:
        if court.id not in self._types:
            self._types[court.id] = list(
                self.session.scalars(
                    select(CaseType).where(CaseType.court_id == court.id, CaseType.is_active.is_(True))
                ).all()
            )
        types = self._types[court.id]
        if not types:
            return None, "the court's case types are not loaded yet: give the CNR, or ask for the case types"
        k = _key(text_)
        compact = k.replace(" ", "")
        found = [t for t in types if _key(t.short_name or "").replace(" ", "") == compact]
        if not found:
            found = [t for t in types if k in (_key(t.type_name), _key(t.full_name or ""))]
        if not found and k.isdigit():
            found = [t for t in types if t.case_type_code is not None and str(t.case_type_code) == k]
        if len(found) == 1:
            return found[0], None
        if len(found) > 1:
            return None, f'"{text_}" names more than one case type of this court'
        return None, f'"{text_}" is not a case type of this court in ASLMS'


def _names(text_: str) -> list[dict[str, str]]:
    return [{"name": n.strip()} for n in re.split(r"[;\n]", text_ or "") if n.strip()]


def _advocates(text_: str) -> list[dict[str, Any]]:
    out = []
    for part in re.split(r"[;\n]", text_ or ""):
        part = part.strip()
        if not part:
            continue
        m = _CODE_IN_BRACKETS.match(part)
        if m and m.group("name").strip():
            out.append({"name": m.group("name").strip(), "counsel_code": m.group("code").strip()})
        else:
            out.append({"name": part})
    return out


def _date(text_: str) -> str | None:
    """A date cell (read as ISO by `clean`) or DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY or YYYY-MM-DD; None when empty.
    Raises ValueError for anything else."""
    if not text_:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text_.split(" ")[0], fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(text_)


def _yes(text_: str) -> bool | None:
    k = _key(text_)
    if k in ("", "no", "n", "false", "0"):
        return False
    if k in ("yes", "y", "true", "1"):
        return True
    return None


@dataclass
class Parsed:
    values: dict[str, Any]
    problems: list[Problem]
    court: Court | None = None
    case_type: CaseType | None = None

    @property
    def ok(self) -> bool:
        return not self.problems


def parse_row(session: Session, refs: _Refs, cells: dict[str, str]) -> Parsed:
    """One sheet row into the entry `values` shape (`case_entry.EntryValues`), with its problems. The values hold
    what could be read even when the row has problems, so the review can show it."""
    problems: list[Problem] = []
    values: dict[str, Any] = {}

    def problem(column: str, message: str, code: str = "bad_value") -> None:
        problems.append(Problem(COLUMNS.get(column, column), code, message))

    court, why = refs.court(cells.get("court", ""))
    if court is None:
        problem("court", why or "the court is required", "unknown_court")
        values["court_text"] = cells.get("court", "")[:200]
    else:
        values["court_id"] = str(court.id)
    ct = None
    if court is not None and cells.get("case_type"):
        ct, why = refs.case_type(court, cells["case_type"])
        if ct is None:
            problem("case_type", why or "unknown case type", "unknown_case_type")
            values["case_type_text"] = cells["case_type"][:100]
        else:
            values["case_type_id"] = str(ct.id)
    for name in ("number", "year"):
        raw = cells.get(name, "")
        if raw:
            if raw.isdigit():
                values[name] = int(raw)
            else:
                problem(name, f'"{raw}" is not a whole number')
    filing = _yes(cells.get("filing", ""))
    if filing is None:
        problem("filing", "write Yes or No")
    elif filing:
        values["number_kind"] = "filing"
    if cells.get("number_as_printed"):
        values["number_as_printed"] = cells["number_as_printed"]
    if cells.get("cnr"):
        values["cnr"] = cells["cnr"].replace(" ", "").upper()
        if court is not None:
            try:
                case_entry.check_typed_cnr(court, values["cnr"])
            except WorkflowError as exc:
                problem("cnr", str(exc), exc.code)
    petitioners, respondents = _names(cells.get("petitioners", "")), _names(cells.get("respondents", ""))
    if petitioners or respondents:
        values["parties"] = {"petitioners": petitioners, "respondents": respondents}
    side = _key(cells.get("our_side", ""))
    if side:
        side = {"proforma party": "proforma"}.get(side, side)
        if side in ("petitioner", "respondent", "proforma"):
            values["our_side"] = side
        else:
            problem("our_side", "write Petitioner, Respondent or Proforma")
    for name in ("filing_date", "next_hearing_date", "decision_date"):
        try:
            d = _date(cells.get(name, ""))
        except ValueError:
            problem(name, f'"{cells.get(name)}" is not a date: use a date cell or DD-MM-YYYY')
            continue
        if d is not None:
            values[name] = d
    status = _key(cells.get("status", ""))
    if status in ("pending", "disposed"):
        values["status"] = status
    elif status:
        problem("status", "write Pending or Disposed")
    for name in ("next_purpose", "disposal_nature", "subject"):
        if cells.get(name):
            values[name] = cells[name]
    if cells.get("group"):
        gid = refs.groups.get(_key(cells["group"]))
        if gid is None:
            problem("group", f'"{cells["group"]}" is not an Insights group in use')
        else:
            values["insight_group_id"] = str(gid)
    ours, other = _advocates(cells.get("our_advocates", "")), _advocates(cells.get("other_advocates", ""))
    if ours or other:
        values["advocates"] = {"ours": ours, "other": other}
    if court is not None and not cells.get("case_type") and not cells.get("cnr"):
        problem("case_type", "give the CNR, or the case type, number and year", "minimum")
    if not problems:
        # the form's own rules: the minimum, lengths, dates, the CNR's court, the group (decisions 6 and 34)
        try:
            v = case_entry.parse_values(values)
            case_entry._check_refs(session, court, v)
        except WorkflowError as exc:
            problem("", str(exc), "bad_values")
    return Parsed(values, problems, court, ct)


def identity_keys(values: dict[str, Any]) -> list[str]:
    """The keys two rows of one sheet share when they name the same case: the CNR, and the court, type, number kind,
    number and year."""
    keys = []
    if values.get("cnr"):
        keys.append(f"cnr:{values['cnr']}")
    if values.get("case_type_id") and values.get("number") and values.get("year"):
        keys.append(
            "num:{}:{}:{}:{}:{}".format(
                values.get("court_id"),
                values["case_type_id"],
                values.get("number_kind") or "registration",
                values["number"],
                values["year"],
            )
        )
    return keys


# ------------------------------------------------------------------------------------------------ the local plan


def lookup_body(values: dict[str, Any], dept: Office) -> dict[str, Any]:
    """The lookup request of a row (decision 30): by the CNR when there is one, else by the number."""
    if values.get("cnr"):
        return {"office_code": dept.code, "court_id": values["court_id"], "cnr": values["cnr"]}
    return {
        "office_code": dept.code,
        "court_id": values["court_id"],
        "case_type_id": values.get("case_type_id"),
        "number": values.get("number"),
        "year": values.get("year"),
        "number_kind": values.get("number_kind") or "registration",
    }


PLAN_STATE = {
    CaseEntryLookupResult.FOUND.value: CaseImportRowState.FOUND,
    CaseEntryLookupResult.NOT_FOUND.value: CaseImportRowState.NOT_FOUND,
    CaseEntryLookupResult.UNAVAILABLE.value: CaseImportRowState.UNAVAILABLE,
    CaseEntryLookupResult.NOT_COVERED.value: CaseImportRowState.NOT_COVERED,
    CaseEntryLookupResult.HELD_ELSEWHERE.value: CaseImportRowState.HELD_ELSEWHERE,
    CaseEntryLookupResult.ALREADY_HELD.value: CaseImportRowState.ALREADY_HELD,
}


def _plan(session: Session, user: User, values: dict[str, Any], dept: Office, settings: Settings):
    return case_entry.plan_lookup(session, user, lookup_body(values, dept), settings)


def evaluate(
    session: Session,
    user: User,
    dept: Office,
    row: CaseEntryImportRow,
    settings: Settings,
) -> tuple[CaseImportRowState, uuid.UUID | None, list[dict[str, str]]]:
    """A row's state as the database stands now (decision 32 for the row): the local half of the lookup decides
    held, already held, found unclaimed (no court record named when several unclaimed ones share the number, so the
    row is never an exact match), not covered; otherwise the row's own court lookup when it has answered, else it
    still waits for one (`ready`, or `looking_up` while queued). A recent identical search of the importer's that
    found nothing is not the row's own lookup: the row waits, and its queued lookup records the reuse with no call.
    Settled rows keep their state."""
    state = CaseImportRowState(row.state)
    if state in SETTLED:
        return state, row.found_case_id, list(row.problems or [])
    try:
        plan = _plan(session, user, row.values, dept, settings)
    except (WorkflowError, access.Forbidden, ownership.OwnershipError) as exc:
        code = getattr(exc, "code", "bad_values")
        return CaseImportRowState.ERROR, None, [*row.problems, Problem("", code, str(exc)).as_dict()]
    if plan.outcome is not None and not plan.reused:
        return (
            PLAN_STATE[plan.outcome],
            plan.case.id if plan.case is not None else None,
            list(row.problems or []),
        )
    lookup = session.get(CaseEntryLookup, row.lookup_id) if row.lookup_id else None
    if lookup is not None:
        outcome = CaseEntryLookupResult(lookup.outcome).value
        if outcome in (
            CaseEntryLookupResult.NOT_FOUND.value,
            CaseEntryLookupResult.UNAVAILABLE.value,
        ) or (outcome == CaseEntryLookupResult.FOUND.value and lookup.candidates):
            return PLAN_STATE[outcome], None, list(row.problems or [])
        if lookup.found_case_id is not None and outcome in (
            CaseEntryLookupResult.FOUND.value,
            CaseEntryLookupResult.HELD_ELSEWHERE.value,
            CaseEntryLookupResult.ALREADY_HELD.value,
        ):
            # the court record the row's own lookup named, which ASLMS's records may not find again by the typed
            # number (a listed row without its details has no case type): read as it stands now
            case = session.get(Case, lookup.found_case_id)
            best = case_entry._strongest(session, [case], dept) if case is not None else None
            if best is not None:
                return PLAN_STATE[best[0]], best[1].id, list(row.problems or [])
    if state == CaseImportRowState.LOOKING_UP:
        return state, None, list(row.problems or [])
    return CaseImportRowState.READY, None, list(row.problems or [])


def count_states(rows: list[CaseEntryImportRow]) -> dict[str, int]:
    c = Counter(CaseImportRowState(r.state).value for r in rows)
    return {s.value: c.get(s.value, 0) for s in CaseImportRowState}


def fingerprint(file_sha256: str, rows: list[CaseEntryImportRow]) -> str:
    """12 hex characters of the sha256 of the file's sha256 and every row's number, state and court record: the
    plan the administrator reviews, so an apply after the database changed is refused."""
    body = json.dumps(
        [
            [r.row_no, CaseImportRowState(r.state).value, str(r.found_case_id or ""), str(r.lookup_id or "")]
            for r in sorted(rows, key=lambda r: r.row_no)
        ],
        separators=(",", ":"),
    )
    return hashlib.sha256(f"{file_sha256}\n{body}".encode()).hexdigest()[:12]


def _rows(session: Session, imp: CaseEntryImport) -> list[CaseEntryImportRow]:
    return list(
        session.scalars(
            select(CaseEntryImportRow)
            .where(CaseEntryImportRow.import_id == imp.id)
            .order_by(CaseEntryImportRow.row_no)
        ).all()
    )


def _restate(imp: CaseEntryImport, rows: list[CaseEntryImportRow], **extra: Any) -> None:
    counts = {**(imp.counts or {}), "rows": count_states(rows), **extra}
    imp.counts = counts
    imp.plan_fingerprint = fingerprint(imp.file_sha256, rows)


# ------------------------------------------------------------------------------------------------ access


def _member(session: Session, user: User | Member, office_code: str | None) -> tuple[Member, Office]:
    """The membership acting for the department: `cases.enter_bulk` and `cases.enter` there (each row is a claim made
    as the form makes it, decision 28)."""
    access.require(session, user, Permission.CASES_ENTER_BULK)
    member, dept = ownership.acting_member(session, user, office_code, Permission.CASES_ENTER_BULK)
    if not member.holds(Permission.CASES_ENTER) and not member.is_super_admin:
        raise access.Forbidden(f"cases.enter is not enabled for you in {dept.code}")
    return member, dept


def visible_departments(session: Session, user: User | Member) -> list[uuid.UUID] | None:
    """The departments whose imports the caller may read: those where a membership holds `cases.enter_bulk`; every
    department for the Super Administrator (None)."""
    if access.is_super_admin(user):
        return None
    return [
        m.department.id
        for m in access.members(session, user)
        if m.department is not None and m.holds(Permission.CASES_ENTER_BULK)
    ]


class NoSuchImport(LookupError):
    """No import of that id the caller may read (404)."""


def get_import(
    session: Session, user: User | Member, import_id: Any, *, lock: bool = False
) -> CaseEntryImport:
    try:
        iid = import_id if isinstance(import_id, uuid.UUID) else uuid.UUID(str(import_id))
    except (TypeError, ValueError) as exc:
        raise NoSuchImport("no such import") from exc
    stmt = select(CaseEntryImport).where(CaseEntryImport.id == iid)
    if lock:
        stmt = stmt.with_for_update()
    imp = session.scalar(stmt)
    depts = visible_departments(session, user)
    if imp is None or (depts is not None and imp.department_id not in depts):
        raise NoSuchImport("no such import")
    return imp


def _acting(session: Session, user: User | Member, imp: CaseEntryImport) -> tuple[Member, Office]:
    dept = session.get(Office, imp.department_id)
    return _member(session, user, dept.code)


def _importer(session: Session, imp: CaseEntryImport) -> User:
    membership = session.get(UserMembership, imp.membership_id)
    return session.get(User, membership.user_id)


# ------------------------------------------------------------------------------------------------ check


def check(
    session: Session,
    actor: Actor,
    user: User,
    *,
    data: bytes,
    file_name: str,
    settings: Settings,
    scanner: Scanner,
    office_code: str | None = None,
) -> CaseEntryImport:
    """Step 1 (no court call): size, the ClamAV scan before the sheet is read, the read, every row checked; the import
    and its rows written; the bytes discarded. An infected sheet writes a `case_import.refused` audit row (the
    caller commits it) and raises `infected`."""
    member, dept = _member(session, user, office_code)
    act = access.actor_as(actor, member)
    name = (file_name or "sheet.xlsx").replace("\\", "/").rsplit("/", 1)[-1][:FILE_NAME_MAX] or "sheet.xlsx"
    if len(data) > settings.case_import_max_bytes:
        raise ImportRefused(
            "too_large", f"the sheet is larger than {settings.case_import_max_bytes // (1024 * 1024)} MB", 413
        )
    if not data:
        raise ImportRefused("bad_file", "the file is empty", 400)
    try:
        verdict = scanner.scan(data)
    except ScannerUnavailable as exc:
        raise ImportRefused("scanner_unavailable", f"the virus scanner gave no verdict: {exc}", 503) from exc
    if not verdict.clean:
        write_audit(
            session,
            act,
            "case_import.refused",
            "case_entry_import",
            None,
            after={
                "reason": "infected",
                "signature": verdict.signature,
                "file_name": name,
                "file_sha256": hashlib.sha256(data).hexdigest(),
                "file_bytes": len(data),
                "office_code": dept.code,
            },
        )
        session.flush()
        err = ImportRefused(
            "infected", f"the sheet was refused by the virus scanner ({verdict.signature})", 422
        )
        err.audited = True  # type: ignore[attr-defined]
        raise err
    sheet = read_sheet(data, max_bytes=settings.case_import_max_bytes, max_rows=settings.case_import_max_rows)
    del data  # never stored: only the sha256, name and size and the parsed rows are kept
    imp = CaseEntryImport(
        department_id=dept.id,
        membership_id=member.membership_id,
        file_sha256=sheet.sha256,
        file_name=name,
        file_bytes=sheet.size,
        row_count=len(sheet.rows),
        status=CaseImportStatus.CHECKED,
        counts={},
        **snapshot(act),
    )
    session.add(imp)
    session.flush()
    refs = _Refs(session)
    seen: dict[str, int] = {}
    rows: list[CaseEntryImportRow] = []
    for row_no, cells in sheet.rows:
        parsed = parse_row(session, refs, cells)
        problems = [p.as_dict() for p in parsed.problems]
        state = CaseImportRowState.ERROR if problems else CaseImportRowState.READY
        found_case_id = None
        if not problems:
            first = next((seen[k] for k in identity_keys(parsed.values) if k in seen), None)
            if first is not None:
                state = CaseImportRowState.REPEAT_IN_SHEET
                problems.append(
                    Problem("", "repeat_in_sheet", f"the same case as row {first} of the sheet").as_dict()
                )
            for k in identity_keys(parsed.values):
                seen.setdefault(k, row_no)
        row = CaseEntryImportRow(
            import_id=imp.id, row_no=row_no, values=parsed.values, problems=problems, state=state
        )
        if state == CaseImportRowState.READY:
            state, found_case_id, problems = evaluate(session, user, dept, row, settings)
            row.state, row.found_case_id, row.problems = state, found_case_id, problems
        session.add(row)
        rows.append(row)
    session.flush()
    _restate(imp, rows)
    write_audit(
        session,
        act,
        "case_import.checked",
        "case_entry_import",
        imp.id,
        after={
            "file_name": name,
            "file_sha256": sheet.sha256,
            "file_bytes": sheet.size,
            "office_code": dept.code,
            "rows": len(rows),
            "states": imp.counts["rows"],
            "fingerprint": imp.plan_fingerprint,
        },
    )
    session.flush()
    return imp


# ------------------------------------------------------------------------------------------------ the court lookups


def _family_of(session: Session, values: dict[str, Any]) -> str | None:
    try:
        court = session.get(Court, uuid.UUID(str(values.get("court_id"))))
    except (TypeError, ValueError):
        return None
    if court is None or not court.napix_family:
        return None
    return NapixFamily(court.napix_family).value


def ref_of(imp: CaseEntryImport, row: CaseEntryImportRow) -> str:
    return f"{imp.id}:{row.row_no}"


def start_lookups(
    session: Session,
    actor: Actor,
    user: User,
    import_id: Any,
    *,
    settings: Settings,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Step 2: one `entry_lookup` queue row per row waiting for its court lookup, at most the family's hourly number
    an hour (the rest wait one more hour per block), in the request lane at priority 40 with the importer as the
    person. With the court switch off nothing is queued: those rows answer `unavailable` (`napix_off`) at once."""
    now = now or _now()
    imp = get_import(session, user, import_id, lock=True)
    member, dept = _acting(session, user, imp)
    status = CaseImportStatus(imp.status)
    if status not in (CaseImportStatus.CHECKED, CaseImportStatus.READY):
        raise conflict("not_checked", "the court records of this sheet were already checked, or it is closed")
    importer = _importer(session, imp)
    # a ready sheet is read again first: a row may wait again (its database answer gone), and is looked up again
    rows = refresh(session, user, imp, settings) if status == CaseImportStatus.READY else _rows(session, imp)
    if status == CaseImportStatus.READY and not any(
        CaseImportRowState(r.state) == CaseImportRowState.READY for r in rows
    ):
        raise conflict("not_checked", "the court records of this sheet were already checked, or it is closed")
    waiting = [r for r in rows if CaseImportRowState(r.state) == CaseImportRowState.READY]
    queued = {"hc": 0, "dc": 0}
    unavailable = 0
    caps = {"hc": settings.case_import_lookups_per_hour_hc, "dc": settings.case_import_lookups_per_hour_dc}
    for row in waiting:
        family = _family_of(session, row.values)
        if family is None:  # not covered since the check (a court's family never changes; kept for safety)
            row.state = CaseImportRowState.NOT_COVERED
            continue
        if not settings.napix_configured:
            try:
                plan = _plan(session, importer, row.values, dept, settings)
            except (WorkflowError, access.Forbidden, ownership.OwnershipError) as exc:
                row.state = CaseImportRowState.ERROR
                row.problems = [
                    *row.problems,
                    Problem("", getattr(exc, "code", "bad_values"), str(exc)).as_dict(),
                ]
                continue
            lookup = case_entry.record_unavailable(
                session, access.actor_as(actor, member), importer, plan, "napix_off", settings
            )
            row.lookup_id, row.state = lookup.id, CaseImportRowState.UNAVAILABLE
            unavailable += 1
            continue
        block = queued[family] // caps[family]
        queue.enqueue(
            session,
            FetchKind.ENTRY_LOOKUP,
            ref_of(imp, row),
            PRIORITY,
            not_before=now + timedelta(hours=block) if block else None,
            requeue=True,  # a row looked up before (its earlier queue row `done`) is looked up again
            as_new=True,
            lane=FetchLane.REQUEST,
            requested_by=importer.id,
        )
        queued[family] += 1
        row.state = CaseImportRowState.LOOKING_UP
    session.flush()
    imp.lookups_started_at = now
    total = queued["hc"] + queued["dc"]
    imp.status = CaseImportStatus.LOOKING_UP if total else CaseImportStatus.READY
    hours = max((queued[f] + caps[f] - 1) // caps[f] if queued[f] else 0 for f in ("hc", "dc"))
    _restate(imp, rows, queued=queued)
    write_audit(
        session,
        access.actor_as(actor, member),
        "case_import.lookups_started",
        "case_entry_import",
        imp.id,
        after={"queued": queued, "unavailable": unavailable, "hours": hours, "office_code": dept.code},
    )
    session.flush()
    return {"queued": total, "by_family": queued, "unavailable": unavailable, "hours": hours}


def _parse_ref(ref: str) -> tuple[uuid.UUID, int] | None:
    head, _, tail = str(ref).rpartition(":")
    try:
        return uuid.UUID(head), int(tail)
    except (TypeError, ValueError):
        return None


async def run_lookup(
    session: Session,
    hc: Any,
    ref: str,
    settings: Settings,
    *,
    recorder: Any,
    origin: Any = None,
) -> tuple[dict[str, Any], bool]:
    """The queue handler for `entry_lookup` (decision 49): `case_entry.plan_lookup` then, when the database does not
    decide it, `case_entry.search` as the import's membership, through the court's family client. The row takes the
    lookup's answer; the import is `ready` once no row waits. Returns `(result, skipped)`."""
    parsed = _parse_ref(ref)
    if parsed is None:
        return {"skipped": "not an import row"}, True
    import_id, row_no = parsed
    imp = session.scalar(select(CaseEntryImport).where(CaseEntryImport.id == import_id).with_for_update())
    row = (
        session.scalar(
            select(CaseEntryImportRow).where(
                CaseEntryImportRow.import_id == import_id, CaseEntryImportRow.row_no == row_no
            )
        )
        if imp is not None
        else None
    )
    if imp is None or row is None:
        return {"skipped": "no such import row"}, True
    if (
        CaseImportStatus(imp.status) != CaseImportStatus.LOOKING_UP
        or CaseImportRowState(row.state) != CaseImportRowState.LOOKING_UP
    ):
        return {"skipped": "not waiting"}, True
    dept = session.get(Office, imp.department_id)
    importer = _importer(session, imp)
    actor = access.actor_for(importer, user_agent=f"aslms case import {imp.id}")
    extra = {"import_id": str(imp.id), "row_no": row.row_no}
    result: dict[str, Any] = {"import_id": str(imp.id), "row_no": row.row_no}
    try:
        plan = _plan(session, importer, row.values, dept, settings)
    except (WorkflowError, access.Forbidden, ownership.OwnershipError) as exc:
        row.state = CaseImportRowState.ERROR
        row.problems = [*row.problems, Problem("", getattr(exc, "code", "bad_values"), str(exc)).as_dict()]
        result["outcome"] = "error"
    else:
        act = access.actor_as(actor, plan.member)
        if plan.outcome is not None:
            lookup = case_entry.record(
                session, act, importer, plan, settings, via="import", audit_extra=extra
            )
        else:
            lookup = await case_entry.search(
                session,
                act,
                importer,
                plan,
                client=hc.client,
                hc=hc,
                recorder=recorder,
                settings=settings,
                via="import",
                audit_extra=extra,
                origin=origin,
            )
        outcome = CaseEntryLookupResult(lookup.outcome).value
        row.lookup_id = lookup.id
        row.state = PLAN_STATE[outcome]
        row.found_case_id = lookup.found_case_id
        result.update(outcome=outcome, calls=lookup.calls, reason=lookup.reason)
    session.flush()
    rows = _rows(session, imp)
    if not any(CaseImportRowState(r.state) == CaseImportRowState.LOOKING_UP for r in rows):
        imp.status = CaseImportStatus.READY
    _restate(imp, rows)
    session.flush()
    return result, False


# ------------------------------------------------------------------------------------------------ apply


def refresh(
    session: Session, user: User | Member, imp: CaseEntryImport, settings: Settings
) -> list[CaseEntryImportRow]:
    """Every open row's state read again from the database (`evaluate`, as the importer), and the fingerprint
    recomputed."""
    dept = session.get(Office, imp.department_id)
    importer = _importer(session, imp)
    rows = _rows(session, imp)
    for row in rows:
        state, found, problems = evaluate(session, importer, dept, row, settings)
        if (state, found, problems) != (CaseImportRowState(row.state), row.found_case_id, row.problems):
            row.state, row.found_case_id, row.problems = state, found, problems
    session.flush()
    if CaseImportStatus(imp.status) == CaseImportStatus.LOOKING_UP and not any(
        CaseImportRowState(r.state) == CaseImportRowState.LOOKING_UP for r in rows
    ):
        imp.status = CaseImportStatus.READY
    _restate(imp, rows)
    session.flush()
    return rows


def exact(row: CaseEntryImportRow) -> bool:
    """A found row with one court record (not several candidates): what Tick All Exact Matches ticks."""
    return CaseImportRowState(row.state) == CaseImportRowState.FOUND and row.found_case_id is not None


@dataclass
class ApplyResult:
    imp: CaseEntryImport
    counts: dict[str, int]


def _confirmed(rows: list[CaseEntryImportRow], confirm: Any) -> set[int]:
    if confirm == "all_exact":
        return {r.row_no for r in rows if exact(r)}
    if confirm is None:
        return set()
    if not isinstance(confirm, list | tuple | set):
        raise bad('confirm is "all_exact" or a list of row numbers', "bad_rows")
    wanted = set()
    for n in confirm:
        try:
            wanted.add(int(n))
        except (TypeError, ValueError) as exc:
            raise bad("confirm names row numbers", "bad_rows") from exc
    by_no = {r.row_no: r for r in rows}
    for n in wanted:
        r = by_no.get(n)
        if r is None or not exact(r):
            raise bad(f"row {n} has no single court record to confirm", "bad_rows")
    return wanted


def apply(
    session: Session,
    actor: Actor,
    user: User,
    import_id: Any,
    *,
    expect: str,
    confirm: Any,
    settings: Settings,
) -> ApplyResult:
    """Step 3, one transaction under the import's lock: refresh, the fingerprint, then `case_entry.save` per row with
    the row's own lookup (the officer applying is the claimant, decision 28) and one `case_import.applied` row."""
    imp = get_import(session, user, import_id, lock=True)
    member, dept = _acting(session, user, imp)
    status = CaseImportStatus(imp.status)
    if status == CaseImportStatus.APPLIED:
        raise conflict("already_applied", "this sheet was already applied")
    if status == CaseImportStatus.ABANDONED:
        raise conflict("abandoned", "this sheet was not applied within 7 days: check it again")
    rows = refresh(session, user, imp, settings)
    if any(
        CaseImportRowState(r.state) in (CaseImportRowState.READY, CaseImportRowState.LOOKING_UP) for r in rows
    ):
        raise LookupsPending(
            "some rows still wait for their court lookup: use Check the Court Records, or wait for it to finish"
        )
    current = imp.plan_fingerprint
    if (expect or "").strip().lower() != current:
        raise FingerprintChanged(current)
    wanted = _confirmed(rows, confirm)
    importer = _importer(session, imp)
    counts: Counter[str] = Counter()
    for row in rows:
        state = CaseImportRowState(row.state)
        if state not in SAVABLE:
            counts[f"left_{state.value}"] += 1
            continue
        if state == CaseImportRowState.FOUND and row.row_no not in wanted:
            row.state = CaseImportRowState.SKIPPED
            row.problems = [
                *row.problems,
                Problem("", "not_ticked", "the court record was not ticked").as_dict(),
            ]
            counts["skipped"] += 1
            continue
        try:
            with session.begin_nested():
                lookup = _lookup_for(session, actor, user, importer, member, dept, row, settings)
                result = case_entry.save(
                    session,
                    actor,
                    user,
                    lookup_id=lookup.id,
                    values=_save_values(session, row, lookup),
                    confirm=state == CaseImportRowState.FOUND,
                    settings=settings,
                    office_code=dept.code,
                    origin=CaseEntryOrigin.IMPORT,
                    lookup_row=lookup,
                    import_row_id=row.id,
                )
                row.lookup_id = lookup.id
                row.entry_id = result.entry.id
                row.found_case_id = result.case.id
                row.confirm = state == CaseImportRowState.FOUND
                row.state = CaseImportRowState.APPLIED
                session.flush()
        except (WorkflowError, access.Forbidden, ownership.OwnershipError) as exc:
            session.refresh(row)
            row.state = CaseImportRowState.SKIPPED
            row.problems = [
                *row.problems,
                Problem("", getattr(exc, "code", "bad_values"), str(exc)).as_dict(),
            ]
            counts["skipped"] += 1
            continue
        counts["claimed_court_record" if row.confirm else "entered_by_hand"] += 1
    session.flush()
    imp.status = CaseImportStatus.APPLIED
    imp.applied_at = _now()
    applied = dict(sorted(counts.items()))
    _restate(imp, rows, applied=applied)
    imp.plan_fingerprint = current
    write_audit(
        session,
        access.actor_as(actor, member),
        "case_import.applied",
        "case_entry_import",
        imp.id,
        after={
            "office_code": dept.code,
            "file_sha256": imp.file_sha256,
            "fingerprint": current,
            "confirm": "all_exact" if confirm == "all_exact" else sorted(wanted),
            "counts": applied,
        },
    )
    session.flush()
    return ApplyResult(imp, applied)


def _lookup_for(
    session: Session,
    actor: Actor,
    user: User,
    importer: User,
    member: Member,
    dept: Office,
    row: CaseEntryImportRow,
    settings: Settings,
) -> CaseEntryLookup:
    """The lookup a row is saved with: the row's own court lookup when the database did not decide the row; otherwise a
    fresh local lookup (no call) recorded for the officer applying."""
    plan = _plan(session, user, row.values, dept, settings)
    if plan.outcome is not None and not plan.reused:
        if plan.outcome == CaseEntryLookupResult.UNAVAILABLE.value:
            return case_entry.record_unavailable(
                session, access.actor_as(actor, member), user, plan, plan.reason or "napix_off", settings
            )
        return case_entry.record(
            session,
            access.actor_as(actor, member),
            user,
            plan,
            settings,
            via="import",
            audit_extra={"import_id": str(row.import_id), "row_no": row.row_no},
        )
    lookup = session.get(CaseEntryLookup, row.lookup_id) if row.lookup_id else None
    if lookup is None:  # refresh leaves such a row waiting, so Apply refuses before it comes here
        raise LookupsPending(f"row {row.row_no} has no court lookup")
    return lookup


def _save_values(session: Session, row: CaseEntryImportRow, lookup: CaseEntryLookup) -> dict[str, Any]:
    """The row's values as the save checks them against its lookup: a row looked up by its CNR keeps the CNR; one
    looked up by its number keeps the number (a typed CNR then stays the entry's typed CNR)."""
    return dict(row.values)


# ------------------------------------------------------------------------------------------------ reading


def import_brief(session: Session, imp: CaseEntryImport) -> dict[str, Any]:
    dept = session.get(Office, imp.department_id)
    return {
        "id": imp.id,
        "department": {"code": dept.code, "name": dept.name} if dept else None,
        "file_name": imp.file_name,
        "file_bytes": imp.file_bytes,
        "file_sha256": imp.file_sha256,
        "row_count": imp.row_count,
        "status": CaseImportStatus(imp.status).value,
        "fingerprint": imp.plan_fingerprint,
        "counts": (imp.counts or {}).get("rows") or {},
        "applied": (imp.counts or {}).get("applied"),
        "checked_by": imp.actor_name,
        "created_at": imp.created_at,
        "lookups_started_at": imp.lookups_started_at,
        "applied_at": imp.applied_at,
        "abandoned_at": imp.abandoned_at,
    }


def list_imports(
    session: Session, user: User | Member, *, limit: int = 50, offset: int = 0
) -> tuple[list[CaseEntryImport], int]:
    """The imports of the departments where the caller holds `cases.enter_bulk` (every one for the Super
    Administrator), newest first."""
    depts = visible_departments(session, user)
    stmt = select(CaseEntryImport)
    if depts is not None:
        stmt = stmt.where(CaseEntryImport.department_id.in_(depts or [uuid.UUID(int=0)]))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    items = session.scalars(
        stmt.order_by(CaseEntryImport.created_at.desc(), CaseEntryImport.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return list(items), int(total)


def _typed(session: Session, values: dict[str, Any]) -> dict[str, Any]:
    court = None
    try:
        court = session.get(Court, uuid.UUID(str(values["court_id"]))) if values.get("court_id") else None
    except (TypeError, ValueError):
        court = None
    ct = None
    try:
        ct = (
            session.get(CaseType, uuid.UUID(str(values["case_type_id"])))
            if values.get("case_type_id")
            else None
        )
    except (TypeError, ValueError):
        ct = None
    parties = values.get("parties") or {}
    return {
        "court": court.name if court else values.get("court_text"),
        "case_type": (ct.short_name or ct.type_name) if ct else values.get("case_type_text"),
        "number": values.get("number"),
        "year": values.get("year"),
        "number_kind": values.get("number_kind") or "registration",
        "cnr": values.get("cnr"),
        "petitioners": [p.get("name") for p in parties.get("petitioners") or []],
        "respondents": [p.get("name") for p in parties.get("respondents") or []],
        "our_side": values.get("our_side"),
        "next_hearing_date": values.get("next_hearing_date"),
        "status": values.get("status") or "pending",
    }


def _local_candidates(
    session: Session, imp: CaseEntryImport, row: CaseEntryImportRow
) -> list[dict[str, Any]]:
    """The unclaimed court records a found row decided from ASLMS's records shares its number with (several, so the
    row has no own court record), read as the lookup reads them."""
    values = row.values or {}
    try:
        court = session.get(Court, uuid.UUID(str(values.get("court_id"))))
        ct = (
            session.get(CaseType, uuid.UUID(str(values["case_type_id"])))
            if values.get("case_type_id")
            else None
        )
    except (TypeError, ValueError):
        return []
    dept = session.get(Office, imp.department_id)
    if court is None or dept is None:
        return []
    kind = (
        "cnr" if values.get("cnr") else ("filing" if values.get("number_kind") == "filing" else "case_number")
    )
    cases = case_entry.local_cases(
        session,
        court,
        kind=kind,
        cnr=values.get("cnr"),
        case_type=ct,
        number=values.get("number"),
        year=values.get("year"),
    )
    several = case_entry.unclaimed_records(session, cases, dept)
    return [case_entry._summary_row(c) for c in several] if len(several) > 1 else []


def row_out(session: Session, imp: CaseEntryImport, row: CaseEntryImportRow) -> dict[str, Any]:
    """One row for the review: what was typed, the problems, and by state the court record (only while it is
    unclaimed: court information), the several candidates, the holder's summary (another department: its name and
    the ASLMS number only), or the case it became."""
    state = CaseImportRowState(row.state)
    out: dict[str, Any] = {
        "row_no": row.row_no,
        "state": state.value,
        "typed": _typed(session, row.values or {}),
        "problems": list(row.problems or []),
        "exact": exact(row),
        "confirm": row.confirm,
        "court_record": None,
        "candidates": [],
        "holder": None,
        "case": None,
    }
    case = session.get(Case, row.found_case_id) if row.found_case_id else None
    if state == CaseImportRowState.FOUND:
        if case is not None and primary_owner(session, case) is None:
            out["court_record"] = case_entry._court_record(session, case)
        elif row.lookup_id:
            lookup = session.get(CaseEntryLookup, row.lookup_id)
            out["candidates"] = list(lookup.candidates or []) if lookup else []
        if case is None and not out["candidates"]:
            out["candidates"] = _local_candidates(session, imp, row)
    elif state in (CaseImportRowState.HELD_ELSEWHERE, CaseImportRowState.ALREADY_HELD) and case is not None:
        primary = primary_owner(session, case)
        holding = session.get(Office, primary.office_id) if primary is not None else None
        out["holder"] = {
            "department": {"code": holding.code, "name": holding.name} if holding else None,
            "ref_no": case.ref_no,
            "case_id": case.id if state == CaseImportRowState.ALREADY_HELD else None,
        }
    elif state == CaseImportRowState.APPLIED and case is not None:
        out["case"] = {"case_id": case.id, "ref_no": case.ref_no}
    return out


def import_detail(
    session: Session,
    imp: CaseEntryImport,
    *,
    states: list[str] | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, Any]:
    stmt = select(CaseEntryImportRow).where(CaseEntryImportRow.import_id == imp.id)
    if states:
        try:
            wanted = [CaseImportRowState(s) for s in states]
        except ValueError as exc:
            raise bad("state names a row state", "bad_filter") from exc
        stmt = stmt.where(CaseEntryImportRow.state.in_(wanted))
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = session.scalars(stmt.order_by(CaseEntryImportRow.row_no).limit(limit).offset(offset)).all()
    waiting = session.scalar(
        select(func.count())
        .select_from(CaseEntryImportRow)
        .where(
            CaseEntryImportRow.import_id == imp.id,
            CaseEntryImportRow.state == CaseImportRowState.LOOKING_UP,
        )
    )
    exact_rows = session.scalar(
        select(func.count())
        .select_from(CaseEntryImportRow)
        .where(
            CaseEntryImportRow.import_id == imp.id,
            CaseEntryImportRow.state == CaseImportRowState.FOUND,
            CaseEntryImportRow.found_case_id.is_not(None),
        )
    )
    return {
        **import_brief(session, imp),
        "waiting": int(waiting or 0),
        "exact_matches": int(exact_rows or 0),
        "total": int(total),
        "rows": [row_out(session, imp, r) for r in rows],
    }


# ------------------------------------------------------------------------------------------------ the daily job


def abandon_stale(session: Session, now: datetime | None = None) -> int:
    """An import not applied within 7 days becomes `abandoned` (its queued lookups are then skipped by the
    handler). Returns how many."""
    now = now or _now()
    stale = session.scalars(
        select(CaseEntryImport)
        .where(CaseEntryImport.status.in_(OPEN_STATUSES), CaseEntryImport.created_at < now - ABANDON_AFTER)
        .with_for_update(skip_locked=True)
    ).all()
    for imp in stale:
        imp.status = CaseImportStatus.ABANDONED
        imp.abandoned_at = now
        write_audit(
            session,
            Actor.system(ABANDON_JOB),
            "case_import.abandoned",
            "case_entry_import",
            imp.id,
            after={"created_at": imp.created_at.isoformat(), "file_name": imp.file_name},
        )
    session.flush()
    return len(stale)


def run_job(session: Session, *, now: datetime | None = None) -> dict[str, int]:
    """The 03:50 IST job: `abandon_stale` as one `job_runs` row `case-imports-abandon`."""
    now = now or _now()
    run = JobRun(job=ABANDON_JOB, run_date=today_ist(now))
    session.add(run)
    session.flush()
    try:
        counters = {"abandoned": abandon_stale(session, now)}
    except Exception as exc:  # noqa: BLE001 - recorded on the run, then re-raised for the worker log
        run.status, run.error = JobStatus.FAILED, f"{exc.__class__.__name__}: {exc}"[:2000]
        run.finished_at = _now()
        session.flush()
        raise
    run.counters = counters
    run.status = JobStatus.SUCCEEDED
    run.finished_at = _now()
    session.flush()
    return counters
