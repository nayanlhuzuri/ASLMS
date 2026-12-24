"""The District Court request console's pure parts (design `system-health-tabs`, decisions 14a to 14h): the inputs
against the preview of `dc.py` (no network), the request built, the eCourts specification's pages, the District Court
field inventory, the status tables, the validation rules and the summaries of the District Court samples."""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import pytest

from aslms.core.config import Settings
from aslms.integration.napix.crypto import NapixCrypto
from aslms.integration.napix.preview import preview
from aslms.services import napix_api_check as check
from aslms.services import napix_inspect as ni
from aslms.services import napix_reference as ref
from aslms.services.system_health import DC_BY_KEY, DC_CATALOGUE

ROOT = Path(__file__).resolve().parents[3]
DC_INVENTORY = ROOT / "docs" / "specs" / "napix_dc_field_inventory.md"
DC_SAMPLES = ROOT / "docs" / "specs" / "samples" / "dc"
PDFS = ROOT / "docs" / "specs" / "pdf"
CNR = "ASKM010024792023"  # the 6 Dec 2026 live sample (docs/specs/samples/dc)
DC_VALUES: dict[str, dict] = {
    "dc_state": {},
    "dc_district": {"state_code": "18"},
    "dc_court_complex": {"state_code": "18", "dist_code": 301},
    "dc_court_list": {"est_code": "ASKM01"},
    "dc_case_type": {"est_code": "ASKM01"},
    "dc_cnr": {"cnr": CNR},
    "dc_current_status": {"cnr": CNR},
    "dc_show_business": {"cnr": CNR, "business_date": date(2026, 7, 13)},
    "dc_order": {"cnr": CNR, "order_no": "1", "order_date": date(2026, 7, 13)},
    "dc_case_number": {"est_code": "ASKM01", "case_type": 44, "reg_no": 49, "reg_year": 2023},
    "dc_filing_number": {"est_code": "ASKM01", "case_type": 44, "fil_no": 120, "fil_year": 2023},
}


def settings(**kw) -> Settings:
    return Settings(_env_file=None, napix_base_url="https://delhigw.napix.gov.in/nic/ecourts", **kw)


def test_dc_values_cover_the_catalogue():
    assert set(DC_VALUES) == set(DC_BY_KEY) == set(ref.DC_INVENTORY_SECTION) | {"dc_order"}


@pytest.mark.parametrize("key", list(DC_VALUES))
def test_dc_inputs_match_preview(key):
    """The `INPUTS` names and order equal the parameters `dc.py` sends (the preview stops before any network)."""
    e = DC_BY_KEY[key]
    p = preview(settings(), key, e.invoke, DC_VALUES[key], court="dc")
    assert [k for k, _v in p.params] == [i.name for i in ref.INPUTS[key]]
    assert [i.name for i in ref.INPUTS[key]] == list(e.input_fields)
    assert p.path == e.path and p.method == e.method
    body = ref.reference(key)
    assert body["family"] == "dc" and body["family_note"] == ref.DC_FAMILY_NOTE
    assert body["doc"]["doc"] == "ecourts_spec" and body["doc"]["page"] == ref.DOC_PAGES[key][1]
    assert [s["code"] for s in body["statuses"] if s["listed"]] == [str(c) for c in ref.SPEC_CODES[key]]
    assert body["general_links"][0] == {"doc": "ecourts_spec", "page": 5, "label": "List of eCourt APIs"}


def test_dc_preview_request():
    s = settings()
    e = DC_BY_KEY["dc_case_number"]
    p = preview(s, "dc_case_number", e.invoke, DC_VALUES["dc_case_number"], court="dc")
    assert p.url == "https://delhigw.napix.gov.in/nic/ecourts/dc-case-number-api/caseSearch"
    assert p.plain == "est_code=ASKM01|case_type=44|reg_no=49|reg_year=2023"
    assert p.request_token == NapixCrypto("any").token(p.plain)
    cs = DC_BY_KEY["dc_current_status"]
    p = preview(s, cs.key, cs.invoke, {"cnr": CNR}, court="dc")
    assert p.method == "POST" and p.plain == f"cino={CNR}"
    assert ni.request_part(s, cs, p)["method_note"] == ni.METHOD_NOTE_POST
    order = DC_BY_KEY["dc_order"]
    p = preview(s, order.key, order.invoke, DC_VALUES["dc_order"], court="dc")
    assert (
        p.url.endswith("/dc-oreder-api/order") and p.plain == f"cino={CNR}|order_no=1|order_date=2026-07-13"
    )
    # the District Court wrapper takes the form's state code, else NAPIX_DC_STATE_CODE (never the High Court's)
    d = DC_BY_KEY["dc_district"]
    assert preview(s, d.key, d.invoke, {}, court="dc").plain == "state_code=18"
    assert preview(settings(napix_dc_state_code="7"), d.key, d.invoke, {}, court="dc").plain == "state_code=7"
    assert ni.postman_name(order) == "District Court: Order PDF"


def _pdf_text(page: int) -> str:
    pymupdf = pytest.importorskip("pymupdf")
    path = PDFS / ref.DOCS["ecourts_spec"]["file"]
    if not path.exists():
        pytest.skip("the pinned eCourts specification is not in this checkout")
    with pymupdf.open(path) as pdf:
        return " ".join(pdf[page - 1].get_text().split()).lower()


def test_dc_doc_pages_headings():
    for key in DC_BY_KEY:
        doc, page, section = ref.DOC_PAGES[key]
        assert doc == "ecourts_spec"
        assert " ".join(section.split()).lower() in _pdf_text(page), (key, page, section)
    for doc, page, _label, heading in ref.DC_GENERAL_LINKS:
        if doc == "ecourts_spec":
            assert heading.lower() in _pdf_text(page), (page, heading)


def test_dc_outputs_equal_inventory():
    parsed: dict[str, list[tuple[str, str]]] = {}
    current = None
    for line in DC_INVENTORY.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\w+)$", line)
        if m:
            current = m.group(1)
            parsed[current] = []
            continue
        m = re.match(r"^\| `([^`]*)` \| ([^|]*) \|", line)
        if m and current:
            parsed[current].append((m.group(1), m.group(2).strip()))
    assert set(ref.DC_INVENTORY_SECTION.values()) == set(ref.DC_OUTPUTS)
    for section, rows in ref.DC_OUTPUTS.items():
        assert list(rows) == parsed[section], section
        assert all(
            t in {"str", "int", "float", "bool", "null", "dict", "list", "empty-list"} or "," in t
            for _p, t in rows
        )
    assert ref.outputs("dc_order") == {
        "kind": "pdf",
        "note": "a PDF (Base64 inside response_str)",
        "paths": [],
    }
    assert ref.outputs("dc_case_type")["paths"][0] == {"path": "[].case_type", "type": "str"}


def test_dc_spec_codes_and_meanings():
    assert ref.SPEC_CODES["dc_court_complex"] == (624, 625, 626, 627, 628, 629, 632)
    assert ref.SPEC_CODES["dc_filing_number"] == (603, 604, 607, 608, 626, 627, 628, 629, 632)
    assert ref.napix_meaning(625).startswith("INVALID_DIST_CODE")
    assert "District Court's way of giving a court status" in ref.http_meaning(400)
    for key in DC_BY_KEY:
        assert set(ref.SPEC_CODES[key]) <= set(ref.NAPIX_MEANINGS), key
    # the HTTP 400 row is listed for the District Court only
    assert any(s["code"].startswith("HTTP 400") for s in ref.statuses("dc_cnr"))
    assert not any(s["code"].startswith("HTTP 400") for s in ref.statuses("cnr"))


# ------------------------------------------------------------------------------------------------ validation


class Masters(ni.HeldMasters):
    def __init__(self) -> None:
        pass

    def est_codes(self, family: str = "hc") -> list[str]:
        return ["ASKM01", "ASKM02"] if family == "dc" else ["GAHC01", "GAHC02", "GAHC03", "GAHC04"]

    def state_codes(self, family: str = "hc") -> set[int]:
        return {18} if family == "dc" else {18, 6}

    def dc_dist_codes(self) -> set[int]:
        return {301, 315}

    def case_type_held(self, est_code: str, code: int) -> bool:
        return (est_code, code) in {("ASKM01", 44), ("GAHC01", 111)}


TODAY = date(2026, 12, 23)


def run(key: str, values: dict) -> dict:
    try:
        return ni.check_values(None, settings(), key, values, Masters(), TODAY)  # type: ignore[arg-type]
    except ni.InvalidInput as exc:
        return {"errors": exc.errors}


def test_dc_validation():
    good = run(
        "dc_case_number", {"est_code": "askm01", "case_type": "44", "reg_no": "49", "reg_year": "2023"}
    )
    assert good == {"est_code": "ASKM01", "case_type": 44, "reg_no": 49, "reg_year": 2023}
    # a High Court code and an unknown code are refused, with a message that lists no code
    for est in ("GAHC01", "ASXX99"):
        bad = run("dc_case_type", {"est_code": est})["errors"]["est_code"]
        assert bad == ni.DC_EST_UNKNOWN and "GAHC" not in bad and "ASKM" not in bad
    assert run("dc_district", {"state_code": "18"}) == {"state_code": "18"}
    assert "state_code" in run("dc_district", {"state_code": "6"})["errors"]  # a High Court state code
    assert run("dc_court_complex", {"state_code": "18", "dist_code": "301"}) == {
        "state_code": "18",
        "dist_code": 301,
    }
    assert "dist_code" in run("dc_court_complex", {"state_code": "18", "dist_code": "302"})["errors"]
    assert "dist_code" in run("dc_court_complex", {"state_code": "18", "dist_code": "3011"})["errors"]
    # the case type must be held for the typed establishment; no configured fallback
    held_elsewhere = run(
        "dc_case_number", {"est_code": "ASKM02", "case_type": "44", "reg_no": "1", "reg_year": "2023"}
    )
    assert held_elsewhere["errors"]["case_type"] == "Not a case type ASLMS holds for ASKM02"
    no_est = run("dc_filing_number", {"case_type": "44", "fil_no": "1", "fil_year": "2023"})["errors"]
    assert no_est["est_code"] == "Required"
    assert no_est["case_type"] == "Choose a District Court establishment code ASLMS holds first"
    # one CNR only on Case Status
    assert "cino" in run("dc_current_status", {"cino": f"{CNR},{CNR}"})["errors"]
    # a District Court code on a High Court card (decision 14f)
    hc = run("case_type", {"est_code": "ASKM01"})["errors"]["est_code"]
    assert hc == "Not a court code ASLMS holds (GAHC01, GAHC02, GAHC03, GAHC04)"


def test_dc_form_never_takes_the_high_court_codes():
    s = settings(napix_est_code="GAHC01", napix_state_code="18", napix_dc_state_code="18")
    from aslms.services.napix_samples import NoSample

    rows, _values, marks = ni.form(s, "dc_case_type", NoSample("nothing held"))
    assert rows[0]["value"] == "" and rows[0]["source"] == "empty" and rows[0]["hint"] == "nothing held"
    assert marks == {"est_code": "‹type a value›"}
    rows, values, _marks = ni.form(s, "dc_court_complex", NoSample("no district"))
    assert (rows[0]["value"], rows[0]["source"]) == ("18", "settings") and rows[1]["value"] == ""
    assert values["state_code"] == "18"


# ------------------------------------------------------------------------------------------------ summaries


def _sample(name: str):
    return json.loads((DC_SAMPLES / name).read_text(encoding="utf-8"))


def test_dc_summaries_of_the_samples():
    files = {p.name for p in DC_SAMPLES.glob("*.json")}
    # the sample whose case is CNR (two case-number samples exist; a set has no order)
    case_number = "dc_case_number_ASKM01_44_49_2023_2026-12-06.json"
    assert case_number in files
    out = check.summarise_payload("dc_case_number", _sample(case_number), {}, CNR)
    facts = {f["label"]: f["value"] for f in out["facts"]}
    assert out["kind"] == "rows" and out["row_count"] >= 1
    assert facts["Distinct cases (CNR)"] == "1" and facts["The source case is among the rows"] == "yes"
    complex_file = next((f for f in sorted(files) if "court_complex" in f), None)
    if complex_file:
        out = check.summarise_payload("dc_court_complex", _sample(complex_file), {"dist_code": 301})
        facts = {f["label"]: f["value"] for f in out["facts"]}
        assert int(facts["Court complexes"]) >= 1 and int(facts["Establishments"]) >= 1
    status_file = next((f for f in sorted(files) if "current_status" in f), None)
    if status_file:
        data = _sample(status_file)
        out = check.summarise_payload("dc_current_status", data, {"cnr": "XXXX000000000000"})
        facts = {f["label"]: f["value"] for f in out["facts"]}
        assert int(facts["Blocks returned"]) >= 1 and facts["The CNR matches"] == "no"
    # never a value from a name field
    for f in sorted(files):
        key = next((k for k, s in ref.DC_INVENTORY_SECTION.items() if f.startswith(f"dc_{s}")), None)
        if key is None:
            continue
        text = json.dumps(check.summarise_payload(key, _sample(f), {}))
        assert "Elu Phukan" not in text and "Deputy Commissioner" not in text, f


def test_dc_catalogue_kinds():
    kinds = {e.key: e.kind for e in DC_CATALOGUE}
    assert kinds["dc_order"] == "pdf" and kinds["dc_court_complex"] == "record"
    assert {k for k, v in kinds.items() if v == "rows"} == {
        "dc_state",
        "dc_district",
        "dc_court_list",
        "dc_case_type",
        "dc_case_number",
        "dc_filing_number",
    }
