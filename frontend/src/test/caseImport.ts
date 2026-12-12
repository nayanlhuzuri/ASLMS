/**
 * Sample case sheets for the Enter From a Sheet tests (design manual-case-entry, round 6). Made-up values only: the
 * CNRs follow the pattern of the samples and name no real case.
 */
import type { CaseImport, CaseImportDetail, CaseImportRow, Me, Permission } from "@/lib/api/types";

import { enterer } from "./caseEntry";

export const IMPORT_ID = "0192a3b4-0000-7000-8000-00000000im01";

/** A Department Administrator of EDU with Enter Cases From a Sheet and Enter Cases. */
export function bulkEnterer(functions: Permission[] = []): Me {
  return enterer(["cases.enter_bulk", ...functions], "dept_admin");
}

export function sheet(extra: Partial<CaseImport> = {}): CaseImport {
  return {
    id: IMPORT_ID,
    department: { code: "EDU", name: "Education" },
    file_name: "education-register.xlsx",
    file_bytes: 24_576,
    file_sha256: "a".repeat(64),
    row_count: 4,
    status: "checked",
    fingerprint: "0123456789ab",
    counts: { ready: 2, not_covered: 1, error: 1 },
    applied: null,
    checked_by: "Anita Sharma",
    created_at: "2026-12-10T05:00:00Z",
    lookups_started_at: null,
    applied_at: null,
    abandoned_at: null,
    ...extra,
  };
}

export function row(extra: Partial<CaseImportRow> = {}): CaseImportRow {
  return {
    row_no: 2,
    state: "ready",
    typed: {
      court: "Gauhati High Court (Principal Seat)",
      case_type: "WP(C)",
      number: 1243,
      year: 2026,
      number_kind: "registration",
      cnr: null,
      petitioners: ["Ram Das"],
      respondents: ["State of Assam"],
      our_side: "respondent",
      next_hearing_date: null,
      status: "pending",
    },
    problems: [],
    exact: false,
    confirm: false,
    court_record: null,
    candidates: [],
    holder: null,
    case: null,
    ...extra,
  };
}

export const FOUND_ROW = row({
  row_no: 3,
  state: "found",
  exact: true,
  court_record: {
    case_id: "c-77",
    ref_no: "ASLMS/GHC/CASE/2026/000777",
    cnr: "GAHC010012432026",
    court: "Gauhati High Court (Principal Seat)",
    case_type: "WP(C)",
    case_no_text: "WP(C)/1243/2026",
    reg_no: 1243,
    reg_year: 2026,
    filing_no: null,
    filing_year: null,
    petitioner_summary: "Ram Das",
    respondent_summary: "State of Assam and 2 others",
    status: "pending",
    filing_date: null,
    registration_date: null,
    disposal_date: null,
    next_hearing_on: null,
    has_details: true,
  },
});

export const HELD_ROW = row({
  row_no: 4,
  state: "held_elsewhere",
  holder: { department: { code: "FIN", name: "Finance" }, ref_no: "ASLMS/GHC/CASE/2026/000555", case_id: null },
});

export const ERROR_ROW = row({
  row_no: 5,
  state: "error",
  problems: [{ column: "Year", code: "bad_year", message: "the year is not a year" }],
});

export function detail(extra: Partial<CaseImportDetail> = {}): CaseImportDetail {
  const rows = extra.rows ?? [row(), FOUND_ROW, HELD_ROW, ERROR_ROW];
  return {
    ...sheet(),
    waiting: 0,
    exact_matches: rows.filter((r) => r.exact).length,
    total: rows.length,
    rows,
    ...extra,
  } as CaseImportDetail;
}
