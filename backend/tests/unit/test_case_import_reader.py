"""The sheet reader of bulk entry (design `manual-case-entry`, round 6, `test_import_sheet_reader`): headers found by
their text in any column order, empty rows skipped, the size and row limits, a file that is not an .xlsx refused, the
template readable by the reader, and the cell helpers."""

from __future__ import annotations

import io
from datetime import date, datetime

import pytest

from aslms.services import case_import
from aslms.services.case_import import ImportRefused, read_sheet


def _book(rows: list[list], title: str = "Cases", before: list[list] | None = None) -> bytes:
    import openpyxl

    book = openpyxl.Workbook()
    ws = book.active
    ws.title = title
    for r in before or []:
        ws.append(r)
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_headers_by_text_in_any_order_and_empty_rows_skipped():
    data = _book(
        [
            ["Year", "CNR", "Number", "case type", "COURT", "Remarks"],
            [2026, "", 12, "WP(C)", "GAHC01", "ignored"],
            [None, None, None, None, None, None],
            [2025, "", 3.0, "OA", "AATG", ""],
        ],
        before=[["ASLMS case register"], []],
    )
    sheet = read_sheet(data, max_bytes=5_000_000, max_rows=500)
    assert [n for n, _ in sheet.rows] == [4, 6]
    first = sheet.rows[0][1]
    assert first["court"] == "GAHC01" and first["case_type"] == "WP(C)" and first["number"] == "12"
    assert "remarks" not in first and sheet.rows[1][1]["number"] == "3"  # a whole number typed as 3.0
    assert len(sheet.sha256) == 64 and sheet.size == len(data)


def test_limits_and_refusals():
    header = ["Court", "Case Type", "Number", "Year", "CNR"]
    ok = _book([header] + [["AATG", "OA", n, 2026, ""] for n in range(1, 4)])
    with pytest.raises(ImportRefused) as exc:
        read_sheet(ok, max_bytes=5_000_000, max_rows=2)
    assert exc.value.code == "bad_file" and "more than 2" in str(exc.value)
    with pytest.raises(ImportRefused) as exc:
        read_sheet(ok, max_bytes=len(ok) - 1, max_rows=500)
    assert exc.value.code == "too_large" and exc.value.http_status == 413
    with pytest.raises(ImportRefused) as exc:
        read_sheet(b"%PDF-1.7 not a workbook", max_bytes=5_000_000, max_rows=500)
    assert exc.value.code == "bad_file"
    with pytest.raises(ImportRefused) as exc:
        read_sheet(b"PK\x03\x04broken zip", max_bytes=5_000_000, max_rows=500)
    assert exc.value.code == "bad_file"
    with pytest.raises(ImportRefused) as exc:
        read_sheet(_book([["Court", "Number"], ["AATG", 1]]), max_bytes=5_000_000, max_rows=500)
    assert "Case Type" in str(exc.value)
    with pytest.raises(ImportRefused) as exc:
        read_sheet(_book([["Court", "Case Type", "Number", "Year"]]), max_bytes=5_000_000, max_rows=500)
    assert 'no column "CNR"' in str(exc.value)
    with pytest.raises(ImportRefused) as exc:
        read_sheet(_book([header]), max_bytes=5_000_000, max_rows=500)
    assert "no case rows" in str(exc.value)


def test_first_sheet_read_when_no_cases_sheet():
    data = _book(
        [["Court", "Case Type", "Number", "Year", "CNR"], ["AATG", "OA", 1, 2026, ""]], title="Register"
    )
    assert len(read_sheet(data, max_bytes=5_000_000, max_rows=500).rows) == 1


def test_cell_helpers():
    assert case_import.clean(datetime(2026, 12, 3, 0, 0)) == "2026-12-03"
    assert case_import.clean(date(2026, 12, 3)) == "2026-12-03"
    assert case_import.clean("  Ram  Das ") == "Ram Das"
    assert case_import._date("03-12-2026") == "2026-12-03"
    assert case_import._date("03/12/2026") == "2026-12-03"
    assert case_import._date("2026-12-03") == "2026-12-03"
    with pytest.raises(ValueError):
        case_import._date("3rd December")
    assert case_import._names("Ram Das; Sita Devi ;") == [{"name": "Ram Das"}, {"name": "Sita Devi"}]
    assert case_import._advocates("A. Sharma [GA-12]; B. Roy") == [
        {"name": "A. Sharma", "counsel_code": "GA-12"},
        {"name": "B. Roy"},
    ]
    assert (
        case_import._yes("Yes") is True
        and case_import._yes("") is False
        and case_import._yes("maybe") is None
    )
    assert set(case_import.REQUIRED) <= set(case_import.COLUMNS) and set(case_import.HELP) == set(
        case_import.COLUMNS
    )


def test_identity_keys_of_a_row():
    keys = case_import.identity_keys(
        {"court_id": "c", "case_type_id": "t", "number": 1, "year": 2026, "cnr": "ASKM010024792023"}
    )
    assert keys == ["cnr:ASKM010024792023", "num:c:t:registration:1:2026"]
    assert case_import.identity_keys({"court_id": "c"}) == []
