import { describe, expect, it } from "vitest";

import { COURTS, DC, enterer, FOUND, HC, SCI, TRIBUNAL } from "@/test/caseEntry";
import { caseDetail } from "@/test/caseDetail";
import { makeMe } from "@/test/render";

import {
  changedValues,
  cnrProblem,
  compareRecord,
  courtForCnr,
  detailsValues,
  draftsFromValues,
  EMPTY_DETAILS,
  EMPTY_IDENTITY,
  enterDepartments,
  enterFromSearch,
  fieldName,
  filterCourts,
  groupCourts,
  hearingBody,
  hearingProblems,
  holderLike,
  identityProblems,
  identityValues,
  lookupBody,
  matchNumber,
  matchParties,
  reasonWords,
  type HearingDraft,
} from "./caseEntry";

const NOW = new Date("2026-12-11T00:00:00Z");

describe("the Court Picker (decision 55, step 1)", () => {
  it("groups High Court seats, District Courts by district, the Supreme Court, then tribunals and other forums", () => {
    const groups = groupCourts(COURTS);
    expect(groups.map((g) => g.label)).toEqual([
      "High Court Seats",
      "District Courts · Kamrup (Metro)",
      "Supreme Court",
      "Tribunals and Other Forums",
    ]);
    expect(groups[0]!.options).toEqual([{ value: HC.id, label: HC.name }]);
    // a district court whose name does not say its complex carries it
    expect(groups[1]!.options[0]!.label).toBe("District and Sessions Court, Kamrup (Metro) · Guwahati");
    expect(groups[3]!.options).toEqual([{ value: TRIBUNAL.id, label: TRIBUNAL.name }]);
  });

  it("searches by name, place, district or code", () => {
    expect(filterCourts(COURTS, "kamrup")).toEqual([DC]);
    expect(filterCourts(COURTS, "sci")).toEqual([SCI]);
    expect(filterCourts(COURTS, "")).toEqual(COURTS);
  });

  it("finds the court a CNR belongs to by its first six characters", () => {
    expect(courtForCnr("askm010000012026", COURTS)).toEqual(DC);
    expect(courtForCnr("XXXX010000012026", COURTS)).toBeNull();
  });
});

describe("the identity checks before the lookup (decision 6)", () => {
  it("a covered court by CNR: the pattern and the court's prefix", () => {
    expect(cnrProblem("GAHC01", HC)).toBe("A CNR is four letters and twelve digits.");
    expect(cnrProblem("ASKM010000012026", HC)).toBe("A CNR of this court begins with GAHC01.");
    expect(cnrProblem("gahc010000012026", HC)).toBeNull();
  });

  it("by number: case type, a whole number and a year from 1950 to next year", () => {
    const id = { ...EMPTY_IDENTITY, courtId: SCI.id, number: "0", year: "2028" };
    expect(identityProblems(id, SCI, NOW)).toEqual({
      caseType: "Required.",
      number: "Enter a whole number above 0.",
      year: "Enter a year from 1950 to next year.",
    });
    expect(identityProblems({ ...id, caseTypeId: "ct-slp", number: "451", year: "2027" }, SCI, NOW)).toEqual({});
    expect(identityProblems(id, null, NOW)).toEqual({ court: "Required." });
  });

  it("the lookup body: a CNR in capitals, or the number with its kind (a filing number only for a covered court)", () => {
    const byCnr = { ...EMPTY_IDENTITY, courtId: HC.id, mode: "cnr" as const, cnr: "gahc010012342026" };
    expect(lookupBody(byCnr, HC, "EDU")).toEqual({ court_id: HC.id, office_code: "EDU", cnr: "GAHC010012342026" });
    const byNo = { ...EMPTY_IDENTITY, courtId: HC.id, caseTypeId: "ct-wpc", number: "1234", year: "2026", filing: true };
    expect(lookupBody(byNo, HC, null)).toEqual({
      court_id: HC.id,
      office_code: undefined,
      case_type_id: "ct-wpc",
      number: 1234,
      year: 2026,
      number_kind: "filing",
    });
    // a forum has no filing numbers and no CNR: the number as printed goes with the values
    const forum = { ...byNo, courtId: SCI.id, caseTypeId: "ct-slp", printed: " SLP(C) No. 1234 of 2026 " };
    expect(lookupBody(forum, SCI, null).number_kind).toBe("registration");
    expect(identityValues(forum, SCI).number_as_printed).toBe("SLP(C) No. 1234 of 2026");
    expect(identityValues({ ...forum, courtId: HC.id }, HC).number_as_printed).toBeNull();
  });
});

describe("What ASLMS Found (decision 55, step 2)", () => {
  it("marks the differences between the court record and what was typed", () => {
    const typed = { ...EMPTY_IDENTITY, courtId: HC.id, caseTypeId: "ct-wpc", number: "1243", year: "2026" };
    const rows = compareRecord(FOUND.found!, typed, { courtName: HC.name, typeName: "WP(C)" });
    const byKey = Object.fromEntries(rows.map((r) => [r.key, r]));
    expect(byKey.number).toMatchObject({ court: "1234", typed: "1243", differs: true });
    expect(byKey.year).toMatchObject({ court: "2026", typed: "2026", differs: false });
    expect(byKey.case_type!.differs).toBe(false);
    // the court's other facts are shown for recognition, never marked
    expect(byKey.parties).toMatchObject({ court: "Ram Das vs State of Assam", typed: "—", differs: false });
    expect(byKey.status!.court).toBe("Pending");
  });

  it("names the reason of an unavailable check in words", () => {
    expect(reasonWords("napix_busy")).toBe("the court gateway is busy");
    expect(reasonWords("something_new")).toBe("the reason was not given");
    expect(reasonWords(null)).toBe("the reason was not given");
  });
});

describe("the details and Edit Entry (decisions 7 and 38)", () => {
  it("a confirmed court record or a linked case sends only our side, the subject and the group", () => {
    const d = { ...EMPTY_DETAILS, ourSide: "respondent" as const, subject: " Pay ", petitioners: ["A"] };
    expect(detailsValues(d, { entryOnly: true })).toEqual({ our_side: "respondent", subject: "Pay", insight_group_id: null });
    const full = detailsValues({ ...d, status: "disposed", nextDate: "2099-01-01", decisionDate: "2026-12-01" });
    expect(full.next_hearing_date).toBeNull();
    expect(full.decision_date).toBe("2026-12-01");
    expect(full.parties).toEqual({ petitioners: [{ name: "A" }], respondents: [] });
  });

  it("reads stored values back into the form and sends only what changed", () => {
    const stored = { court_id: SCI.id, case_type_id: "ct-slp", number: 451, year: 2026, number_kind: "registration", our_side: "petitioner", subject: "Pay", status: "pending" };
    const drafts = draftsFromValues(stored);
    expect(drafts.identity).toMatchObject({ courtId: SCI.id, caseTypeId: "ct-slp", number: "451", year: "2026", mode: "number" });
    const after = { ...identityValues(drafts.identity, SCI), ...detailsValues({ ...drafts.details, subject: "Pay and allowances" }) };
    expect(changedValues(stored, after)).toEqual({ subject: "Pay and allowances" });
    expect(fieldName("next_hearing_date")).toBe("Next Hearing");
    expect(fieldName("brand_new")).toBe("Brand New");
  });
});

describe("Update After Hearing (decision 42)", () => {
  const base: HearingDraft = {
    hearingDate: "2026-12-10",
    whatHappened: "Heard in part.",
    outcome: "adjourned",
    nextDate: "",
    nextPurpose: "",
    noDate: false,
    noDateReason: "",
    decisionDate: "",
    disposalNature: "",
  };

  it("needs the next date, or No Date Given with a reason; a disposal needs its date", () => {
    expect(hearingProblems(base)).toEqual({ nextDate: "Enter the next date, or tick No Date Given with a reason." });
    expect(hearingProblems({ ...base, noDate: true })).toEqual({ noDateReason: "Required." });
    expect(hearingProblems({ ...base, outcome: "disposed" })).toEqual({ decisionDate: "Required." });
    expect(hearingProblems({ ...base, whatHappened: "x", outcome: "" })).toMatchObject({ outcome: "Required." });
  });

  it("sends only the fields of the chosen outcome", () => {
    expect(hearingBody({ ...base, nextDate: "2099-01-05", nextPurpose: "Orders" }, "EDU")).toEqual({
      hearing_date: "2026-12-10",
      what_happened: "Heard in part.",
      outcome: "adjourned",
      next_date: "2099-01-05",
      next_purpose: "Orders",
      no_date_reason: null,
      decision_date: null,
      disposal_nature: null,
      office_code: "EDU",
    });
    const disposed = hearingBody({ ...base, outcome: "disposed", nextDate: "2099-01-05", decisionDate: "2026-12-10", disposalNature: "Allowed" });
    expect(disposed).toMatchObject({ next_date: null, decision_date: "2026-12-10", disposal_nature: "Allowed" });
  });
});

describe("who may enter and act (display only)", () => {
  it("enters for the departments whose membership holds cases.enter", () => {
    expect(enterDepartments(enterer())).toEqual(["EDU"]);
    // the login's functions alone are not enough: the membership must hold it
    expect(enterDepartments(makeMe(["cases.enter"]))).toEqual([]);
  });

  it("the holder rule as the page sees it: the case is with the reader, or the owning department is the reader's", () => {
    const me = makeMe(["cases.view_scope"]);
    const mine = caseDetail();
    expect(holderLike(me, mine)).toBe(true);
    const other = caseDetail({ ownership: { ...mine.ownership, primary: { ...mine.ownership.primary!, office_code: "HLT" } }, custody: null });
    expect(holderLike(me, other)).toBe(false);
    expect(holderLike(null, mine)).toBe(false);
  });
});

describe("from Search and a court record found later", () => {
  it("Not Found? Enter This Case carries the court, the kind and the values searched", () => {
    expect(enterFromSearch({ kind: "cnr", cnr: "GAHC010012342026" })).toBe("/case-entries/new?cnr=GAHC010012342026");
    expect(enterFromSearch({ kind: "case_number", case_type: "WP(C)", reg_no: 12, reg_year: 2026 })).toBe(
      "/case-entries/new?est=GAHC01&type_name=WP%28C%29&number=12&year=2026",
    );
    expect(enterFromSearch({ kind: "filing", case_type: "WP(C)", fil_no: 7, fil_year: 2025 })).toContain("kind=filing");
    expect(enterFromSearch({ kind: "party", name: "Das" })).toBeNull();
  });

  it("shows a candidate's number and parties as the court gives them", () => {
    expect(matchNumber({ type_name: "WP(C)", reg_no: 9, reg_year: 2026 })).toBe("WP(C) 9/2026");
    expect(matchNumber({ case_no_text: "WP(C)/9/2026" })).toBe("WP(C)/9/2026");
    expect(matchParties({ pet_name: "A" })).toBe("A vs —");
    expect(matchParties({})).toBeNull();
  });
});
