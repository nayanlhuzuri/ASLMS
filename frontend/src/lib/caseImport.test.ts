import { describe, expect, it } from "vitest";

import { makeMe } from "@/test/render";
import { detail, FOUND_ROW, row, sheet } from "@/test/caseImport";

import {
  appliedLines,
  applyPlan,
  bulkDepartments,
  canApply,
  canLookUp,
  cnrDiffers,
  exactRows,
  lookupProgress,
  parseRowState,
  recordCase,
  sheetProblem,
  typedCase,
  typedParties,
} from "./caseImport";

describe("Enter From a Sheet, the rules (design manual-case-entry, round 6)", () => {
  it("offers sheets only where a membership holds both functions", () => {
    const base = makeMe(["cases.enter_bulk"]);
    const only = { ...base, memberships: base.memberships!.map((m) => ({ ...m, functions: ["cases.enter_bulk"] })) };
    const both = { ...base, memberships: base.memberships!.map((m) => ({ ...m, functions: ["cases.enter_bulk", "cases.enter"] })) };
    const off = { ...base, memberships: both.memberships.map((m) => ({ ...m, is_active: false })) };
    expect(bulkDepartments(only as never)).toEqual([]);
    expect(bulkDepartments(both as never)).toEqual(["EDU"]);
    expect(bulkDepartments(off as never)).toEqual([]);
  });

  it("refuses a missing, non-Excel or too large file before sending it", () => {
    expect(sheetProblem(null)).toBe("Choose the Excel sheet to check.");
    expect(sheetProblem(new File(["x"], "cases.csv"))).toBe("Choose an Excel workbook (.xlsx).");
    const big = new File(["x"], "cases.xlsx");
    Object.defineProperty(big, "size", { value: 6 * 1024 * 1024 });
    expect(sheetProblem(big)).toBe("The sheet is larger than 5.0 MB.");
    expect(sheetProblem(new File(["x"], "Cases.XLSX"))).toBeNull();
  });

  it("offers the next step: the court records while rows wait, then Apply", () => {
    expect(canLookUp(sheet())).toBe(true);
    expect(canApply(sheet())).toBe(false);
    expect(canLookUp(sheet({ status: "looking_up", counts: { looking_up: 2 } }))).toBe(false);
    expect(canApply(sheet({ status: "looking_up", counts: { looking_up: 2 } }))).toBe(false);
    expect(canApply(sheet({ status: "ready", counts: { found: 1, not_found: 1 } }))).toBe(true);
    // a ready sheet whose row waits again (Apply refused it with lookups_pending) offers the court records again
    expect(canLookUp(sheet({ status: "ready", counts: { ready: 1, not_found: 1 } }))).toBe(true);
    expect(canApply(sheet({ status: "ready", counts: { ready: 1, not_found: 1 } }))).toBe(false);
    expect(canLookUp(sheet({ status: "ready", counts: { found: 1 } }))).toBe(false);
    // a sheet whose rows were all decided from ASLMS's own records needs no lookup
    expect(canApply(sheet({ counts: { not_covered: 3 } }))).toBe(true);
    expect(canApply(sheet({ status: "applied", counts: { applied: 3 } }))).toBe(false);
    expect(canApply(sheet({ status: "abandoned", counts: { not_covered: 3 } }))).toBe(false);
  });

  it("counts what Apply will do with the ticks", () => {
    const counts = { found: 3, not_found: 1, unavailable: 1, not_covered: 1, held_elsewhere: 1, error: 2, already_held: 1 };
    expect(applyPlan(counts, 2)).toEqual({ claim: 2, byHand: 3, skip: 1, leave: 4, any: true });
    expect(applyPlan({ error: 2 }, 0)).toEqual({ claim: 0, byHand: 0, skip: 0, leave: 2, any: false });
  });

  it("reads the progress, the exact rows and the row filter", () => {
    expect(lookupProgress(detail({ waiting: 3, row_count: 10 }))).toEqual({ done: 7, waiting: 3, total: 10 });
    expect(exactRows([row(), FOUND_ROW])).toEqual([3]);
    expect(parseRowState("found")).toBe("found");
    expect(parseRowState("nonsense")).toBeNull();
    expect(parseRowState(undefined)).toBeNull();
  });

  it("writes the typed case and the court record in one line each", () => {
    expect(typedCase(row().typed)).toBe("WP(C) 1243/2026");
    expect(typedCase({ ...row().typed, number_kind: "filing" })).toBe("WP(C) 1243/2026 (Filing Number)");
    expect(typedCase({ ...row().typed, case_type: null, number: null, year: null, cnr: "GAHC010012432026" })).toBe("GAHC010012432026");
    expect(typedParties(row().typed)).toBe("Ram Das vs State of Assam");
    expect(typedParties({ ...row().typed, petitioners: [], respondents: [] })).toBeNull();
    expect(recordCase(FOUND_ROW.court_record!)).toBe("WP(C)/1243/2026 · GAHC010012432026");
    expect(cnrDiffers(FOUND_ROW)).toBe(false);
    expect(cnrDiffers({ ...FOUND_ROW, typed: { ...FOUND_ROW.typed, cnr: "GAHC010099992026" } })).toBe(true);
  });

  it("lists what the apply did, claims first and the rows left alone by state", () => {
    expect(appliedLines({ entered_by_hand: 2, claimed_court_record: 1, left_held_elsewhere: 1, skipped: 0 })).toEqual([
      { key: "claimed_court_record", label: "Claimed with the Court's Record", value: 1 },
      { key: "entered_by_hand", label: "Entered by Hand", value: 2 },
      { key: "left_held_elsewhere", label: "Left: Held by Another Department", value: 1 },
    ]);
    expect(appliedLines(null)).toEqual([]);
  });
});
