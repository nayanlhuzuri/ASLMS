/** The sample data of the manual-case-entry screen tests (design manual-case-entry, decision 55). */
import type {
  CaseChain,
  CaseEntry,
  CaseEntryLookup,
  CourtAdmin,
  CourtBrief,
  CourtCaseTypes,
  Me,
  Permission,
} from "@/lib/api/types";

import { makeMe } from "./render";

export const HC: CourtBrief = {
  id: "court-hc",
  name: "Gauhati High Court, Principal Seat",
  short_name: "GHC",
  level: "hc",
  family: "hc",
  est_code: "GAHC01",
  ref_code: "GHC",
  district: null,
  complex: null,
  place: "Guwahati",
};

export const DC: CourtBrief = {
  id: "court-dc",
  name: "District and Sessions Court, Kamrup (Metro)",
  short_name: null,
  level: "dc",
  family: "dc",
  est_code: "ASKM01",
  ref_code: "ASKM01",
  district: "Kamrup (Metro)",
  complex: "Guwahati",
  place: null,
};

export const SCI: CourtBrief = {
  id: "court-sci",
  name: "Supreme Court of India",
  short_name: "SCI",
  level: "sc",
  family: null,
  est_code: null,
  ref_code: "SCI",
  district: null,
  complex: null,
  place: "New Delhi",
};

export const TRIBUNAL: CourtBrief = {
  id: "court-cat",
  name: "Central Administrative Tribunal, Guwahati Bench",
  short_name: "CAT",
  level: "tribunal",
  family: null,
  est_code: null,
  ref_code: "CATGH",
  district: null,
  complex: null,
  place: "Guwahati",
};

export const COURTS: CourtBrief[] = [HC, DC, SCI, TRIBUNAL];

export const HC_TYPES: CourtCaseTypes = {
  loaded: true,
  items: [
    { id: "ct-wpc", court_id: HC.id, case_type_code: 111, type_name: "WP(C)", short_name: "WP(C)", full_name: "Writ Petition (Civil)", source: "napix", is_active: true },
    { id: "ct-wa", court_id: HC.id, case_type_code: 112, type_name: "WA", short_name: "WA", full_name: "Writ Appeal", source: "napix", is_active: true },
  ],
};

export const SCI_TYPES: CourtCaseTypes = {
  loaded: true,
  items: [
    { id: "ct-slp", court_id: SCI.id, case_type_code: null, type_name: "SLP(C)", short_name: "SLP(C)", full_name: "Special Leave Petition (Civil)", source: "admin", is_active: true },
  ],
};

/** A login holding `cases.enter` in Education (and the other functions given). */
export function enterer(functions: Permission[] = [], role: Parameters<typeof makeMe>[1] = "dept_officer"): Me {
  const all: Permission[] = ["cases.view_scope", "cases.enter", ...functions];
  const me = makeMe(all, role);
  return { ...me, memberships: (me.memberships ?? []).map((m) => ({ ...m, functions: all })) };
}

export function lookup(extra: Partial<CaseEntryLookup> = {}): CaseEntryLookup {
  return {
    lookup_id: "lk-1",
    outcome: "not_found",
    reason: null,
    calls: 1,
    expires_at: "2099-01-01T00:00:00Z",
    found: null,
    candidates: [],
    band: null,
    holder: null,
    ...extra,
  };
}

export const FOUND = lookup({
  outcome: "found",
  calls: 0,
  band: "high",
  found: {
    case_id: "c-found",
    ref_no: "ASLMS/GHC/CASE/2026/000777",
    case_no_text: "WP(C)/1234/2026",
    case_type: "WP(C)",
    cnr: "GAHC010012342026",
    court: "Gauhati High Court, Principal Seat",
    reg_no: 1234,
    reg_year: 2026,
    filing_no: null,
    filing_year: null,
    filing_date: "2026-01-10",
    registration_date: "2026-01-12",
    disposal_date: null,
    next_hearing_on: "2099-02-01",
    petitioner_summary: "Ram Das",
    respondent_summary: "State of Assam",
    status: "pending",
    has_details: true,
  },
});

export const HELD = lookup({
  outcome: "held_elsewhere",
  calls: 0,
  holder: {
    case_id: null,
    ref_no: "ASLMS/GHC/CASE/2026/000778",
    department: { code: "HLT", name: "Health" },
    office: { code: "HLT", name: "Health" },
  },
});

export function entry(extra: Partial<CaseEntry> = {}): CaseEntry {
  return {
    id: "e-1",
    case_id: "c-1",
    state: "manual",
    origin: "form",
    lookup_outcome: "not_covered",
    court: { id: SCI.id, name: SCI.name, family: null },
    department: { code: "EDU", name: "Education" },
    entered_by: { at: "2026-12-01T05:30:00Z", name: "Anita Sharma", designation: "Under Secretary", office_code: "EDU", office_name: "Education" },
    current_version: 2,
    current: {
      court_id: SCI.id,
      case_type_id: "ct-slp",
      number: 451,
      year: 2026,
      number_kind: "registration",
      number_as_printed: "SLP(C) No. 451 of 2026",
      parties: { petitioners: [{ name: "State of Assam" }], respondents: [{ name: "Ram Das" }] },
      our_side: "petitioner",
      status: "pending",
      next_hearing_date: "2099-01-15",
      subject: "Service matter",
    },
    linked_at: null,
    typed_cnr: null,
    recheck: { count: 0, last_at: null, last_outcome: null, next_at: null },
    matches: [],
    versions: [
      {
        version: 1,
        kind: "entered",
        at: "2026-12-01T05:30:00Z",
        by: { name: "Anita Sharma", designation: "Under Secretary", office_code: "EDU", office_name: "Education" },
        changed: [],
        reason: null,
        values: {},
      },
      {
        version: 2,
        kind: "corrected",
        at: "2026-12-02T05:30:00Z",
        by: { name: "Anita Sharma", designation: "Under Secretary", office_code: "EDU", office_name: "Education" },
        changed: ["subject"],
        reason: "The subject was missing.",
        values: {},
      },
    ],
    ...extra,
  } as CaseEntry;
}

export const MATCH = {
  id: "m-1",
  cnr: "GAHC010099992026",
  court_case_ref_no: null,
  created_at: "2026-12-05T05:30:00Z",
  decided_at: null,
  decided_by: null,
  decision_remark: null,
  found_by: "recheck" as const,
  result: null,
  status: "open" as const,
  summary: { type_name: "WP(C)", reg_no: 9999, reg_year: 2026, pet_name: "State of Assam", res_name: "Ram Das" },
};

export function chain(extra: Partial<CaseChain> = {}): CaseChain {
  return {
    case: { case_id: "c-1", ref_no: "ASLMS/SCI/CASE/2026/000001", case_no_text: "SLP(C)/451/2026", court: { id: SCI.id, name: SCI.name, level: "sc" }, petitioner_summary: null, respondent_summary: null, visible: true },
    earlier: [
      {
        case_id: "c-hc",
        ref_no: "ASLMS/GHC/CASE/2025/000100",
        case_no_text: "WA/100/2025",
        court: { id: HC.id, name: HC.name, level: "hc" },
        petitioner_summary: "State of Assam",
        respondent_summary: "Ram Das",
        visible: true,
        link: { id: "l-1", relation: "appeal", note: null, source: "officer", linked_by: "Anita Sharma", linked_at: "2026-12-03T05:30:00Z" },
      },
    ],
    later: [],
    ...extra,
  };
}

export function courtAdmin(c: CourtBrief, extra: Partial<CourtAdmin> = {}): CourtAdmin {
  return { ...c, is_active: true, deactivated_at: null, editable: !c.family, cases: 0, case_types: 1, dc_dist_code: null, ...extra };
}
