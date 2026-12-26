"""Storage tidy-up without a database (design `storage-tidy-up`, Tests): the snapshot reference (whole answer, a
status block named by identity, refusals), the order-event rule, the slim cause-list `raw`, and source scans that every
dossier and status caller passes its recorder and that nothing writes `cases.raw` or `orders.raw` any more."""

from __future__ import annotations

import ast
import dataclasses
import uuid
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from aslms.domain.ops import FetchLane
from aslms.parsing.causelist_pdf import Entry, parse_causelist_pdf
from aslms.services.cases import SnapshotRef, snapshot_ref
from aslms.services.causelists import entry_values, slim_entry_raw
from aslms.services.orders import order_event_wanted

SERVICES = Path(__file__).resolve().parents[2] / "aslms" / "services"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "causelists"


class FakeRecorder:
    def __init__(self, fail: bool = False):
        self.stored: list[object] = []
        self.fail = fail
        self.id = uuid.uuid4()

    def store_now(self, session, result):
        if self.fail:
            raise RuntimeError("database gone")
        self.stored.append(result)
        return self.id


# ------------------------------------------------------------------------------------------------ snapshot_ref


def test_snapshot_ref_whole_answer_has_no_key():
    data = {"cino": "GAHC010129772026", "petparty_name": "X"}
    rec = FakeRecorder()
    ref = snapshot_ref(None, rec, SimpleNamespace(data=data), data)
    assert ref == SnapshotRef(rec.id, None) and len(rec.stored) == 1


def test_snapshot_ref_status_block_names_its_key_by_identity():
    a = {"cino": "GAHC010000012025", "date_next_list": "2026-10-20"}
    b = dict(a)  # equal content, a different object
    data = {"cases3": a, "cases7": b}
    rec = FakeRecorder()
    assert snapshot_ref(None, rec, SimpleNamespace(data=data), b) == SnapshotRef(rec.id, "cases7")
    assert snapshot_ref(None, rec, SimpleNamespace(data=data), a) == SnapshotRef(rec.id, "cases3")


def test_snapshot_ref_refuses_on_hash_mismatch_or_missing_recorder():
    data = {"cases1": {"cino": "GAHC010000012025"}}
    block = data["cases1"]
    result = SimpleNamespace(data=data)
    assert snapshot_ref(None, None, result, block) is None  # no recorder
    assert snapshot_ref(None, FakeRecorder(), None, block) is None  # no result
    # a block that is not in the answer (an equal copy is not the applied object)
    assert snapshot_ref(None, FakeRecorder(), result, dict(block)) is None
    # the block changed after the answer was read: the hashes differ, so the payload is kept

    class Shifty(dict):
        n = 0

        def items(self):
            Shifty.n += 1
            return super().items() if Shifty.n == 1 else [("cino", "OTHER")]

    shifty = Shifty(cino="GAHC010000012025")
    rec = FakeRecorder()
    assert snapshot_ref(None, rec, SimpleNamespace(data={"cases1": shifty}), shifty) is None
    assert rec.stored == []
    # a failing write: None, never raised
    assert snapshot_ref(None, FakeRecorder(fail=True), result, block) is None
    # a key longer than the column
    long = {"k" * 41: block}
    assert snapshot_ref(None, FakeRecorder(), SimpleNamespace(data=long), block) is None
    # a list answer has no top-level key to name
    assert snapshot_ref(None, FakeRecorder(), SimpleNamespace(data=[block]), block) is None


# ------------------------------------------------------------------------------------------------ order events


def test_order_event_wanted():
    today = date(2026, 12, 26)
    old, recent, future = today - timedelta(days=15), today - timedelta(days=14), today + timedelta(days=3)
    for lane in (FetchLane.REQUEST, "request"):
        assert order_event_wanted(old, lane, today, 14) and order_event_wanted(None, lane, today, 14)
    for lane in (FetchLane.DAILY, FetchLane.LOAD, FetchLane.DISCOVERY, None):
        assert not order_event_wanted(old, lane, today, 14)
        assert order_event_wanted(recent, lane, today, 14)
        assert order_event_wanted(future, lane, today, 14)
        assert not order_event_wanted(None, lane, today, 14)


# ------------------------------------------------------------------------------------------------ cause-list raw

# Entry field → the column `entry_values` writes it to
TYPED = {
    "seq": "sr_no",
    "printed_sr_no": "printed_sr_no",
    "court_no": "court_no",
    "bench_text": "bench_text",
    "section": "section",
    "cnr": "cnr",
    "case_no_text": "case_no_text",
    "is_connected": "is_connected",
    "petitioner_text": "petitioner_text",
    "respondent_text": "respondent_text",
    "pet_advocate_text": "pet_advocate_text",
    "res_advocate_text": "res_advocate_text",
    "parent_case_no": "with_text",
    "remarks": "remarks",
}


def _no_field_lost(e: Entry) -> None:
    stored, raw = entry_values(e), slim_entry_raw(e)
    for f in dataclasses.fields(Entry):
        v = getattr(e, f.name)
        col = TYPED.get(f.name)
        if col is None:
            assert f.name in raw and raw[f.name] == v, f.name
        elif stored[col] == v or (not v and stored[col] in (None, "")):
            assert f.name not in raw, f.name
        else:
            assert raw[f.name] == v, f.name  # truncated in its column: the original is kept
    codes = e.counsel_codes
    assert stored["counsel_codes"] == codes or raw["counsel_codes"] == codes


@pytest.mark.parametrize(
    "pdf", ["napix_lawazima_bench2048_2025-01-06.pdf", "website_daily_01-04-2025_p1-3.pdf"]
)
def test_slim_entry_raw_loses_no_parser_field(pdf):
    parsed = parse_causelist_pdf(FIXTURES / pdf)
    assert parsed.entries
    for e in parsed.entries:
        _no_field_lost(e)
    e = dataclasses.replace(parsed.entries[0], case_no_text="W" * 250, res_counsel_codes=["C" * 70])
    raw = slim_entry_raw(e)
    assert raw["case_no_text"] == "W" * 250 and raw["counsel_codes"][-1] == "C" * 70
    _no_field_lost(e)
    # the slim form is smaller than the old one (every field plus raw_lines)
    assert len(str(slim_entry_raw(parsed.entries[0]))) < len(str(parsed.entries[0].as_dict()))


# ------------------------------------------------------------------------------------------------ source scans


def _calls(path: Path, names: set[str]) -> list[ast.Call]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
            if name in names:
                out.append(node)
    return out


def test_every_dossier_and_status_caller_passes_the_recorder():
    seen = 0
    for module in ("runner.py", "court_search.py", "case_entry.py"):
        for call in _calls(SERVICES / module, {"fetch_dossier", "run_status_batch"}):
            seen += 1
            assert any(k.arg == "recorder" for k in call.keywords), (
                f"{module}:{call.lineno} passes no recorder"
            )
    # 2 runner dossiers, 1 runner status batch, 4 in court_search (3 searches, Fetch From Court), 2 entry lookups
    assert seen == 9


def test_no_writer_sets_cases_or_orders_raw():
    # no Case(...) or Order(...) built with raw, and no `case.raw` / `Case.raw` / `Order.raw` write anywhere
    for path in SERVICES.glob("*.py"):
        if path.name == "storage_tidy.py":  # the one step that empties verified copies
            continue
        src = path.read_text(encoding="utf-8")
        for call in _calls(path, {"Case", "Order"}):
            assert not any(k.arg == "raw" for k in call.keywords), f"{path.name}:{call.lineno}"
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign | ast.AugAssign | ast.AnnAssign):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Attribute) and t.attr == "raw" and isinstance(t.value, ast.Name):
                        assert t.value.id not in ("case", "Case", "Order", "order"), (
                            f"{path.name}:{node.lineno}"
                        )
        lowered = src.lower()
        assert "update cases set raw" not in lowered and "update orders set raw" not in lowered, path.name
    # the dossier's order rows: `_sync_orders` assigns no `raw`
    tree = ast.parse((SERVICES / "cases.py").read_text(encoding="utf-8"))
    for fn in (n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)):
        if fn.name in ("_sync_orders", "apply_dossier", "apply_status", "apply_core_fields"):
            for node in ast.walk(fn):
                if isinstance(node, ast.Attribute) and node.attr == "raw" and isinstance(node.ctx, ast.Store):
                    pytest.fail(f"cases.py {fn.name} writes .raw at line {node.lineno}")
