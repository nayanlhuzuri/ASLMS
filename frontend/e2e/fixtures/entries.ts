/**
 * Cases entered by hand in the browser check (design manual-case-entry, decision 55; round 5, row 297): the courts
 * and forums with their case types, the Enter a Case lookup's outcomes by variant, a manual case page with its entry
 * (and a court record found later), the case chain with a suggestion, and Courts and Forums in Administration.
 *
 * Variants: `entry-found`, `entry-held`, `entry-unavailable`, `entry-not-covered` and `entry-yours` answer the lookup
 * (`POST /case-entries/lookup`, which writes nothing but the lookup row and is answered here as the one entry POST; no
 * variant: `not_found`); `manual-case` and `manual-found` make the sample case one entered by hand, the second with an
 * open link candidate. Every value is made up here; no CNR or code belongs to a real case.
 */
import type { components } from "@/lib/api/schema";

import { SAMPLE, STRESS } from "./synth";

type S = components["schemas"];

export const ENTRY_SAMPLE = {
  // the forum whose Case Types page is checked (`/admin/courts/[id]`)
  courtId: "0192a3b4-0000-7000-8000-0000000000f1",
  hcId: "0192a3b4-0000-7000-8000-0000000000f2",
  dcId: "0192a3b4-0000-7000-8000-0000000000f3",
  tribunalId: "0192a3b4-0000-7000-8000-0000000000f4",
  hcLamkaId: "0192a3b4-0000-7000-8000-0000000000f5",
};

const COURTS: S["CourtBriefOut"][] = [
  { id: ENTRY_SAMPLE.hcId, name: "Gauhati High Court, Principal Seat at Guwahati", short_name: "GHC", level: "hc", family: "hc", est_code: "GAHC01", ref_code: "GHC", district: null, complex: null, place: "Guwahati" },
  { id: ENTRY_SAMPLE.hcLamkaId, name: "Gauhati High Court, Kohima Bench", short_name: null, level: "hc", family: "hc", est_code: "GAHC02", ref_code: "GHCK", district: null, complex: null, place: "Kohima" },
  {
    id: ENTRY_SAMPLE.dcId,
    name: "Court of the District and Sessions Judge",
    short_name: null,
    level: "dc",
    family: "dc",
    est_code: "ASKM01",
    ref_code: "ASKM01",
    district: "Kamrup (Metro)",
    complex: "District and Sessions Court Complex, Guwahati",
    place: null,
  },
  { id: ENTRY_SAMPLE.courtId, name: "Supreme Court of India", short_name: "SCI", level: "sc", family: null, est_code: null, ref_code: "SCI", district: null, complex: null, place: "New Delhi" },
  {
    id: ENTRY_SAMPLE.tribunalId,
    name: "Central Administrative Tribunal, Guwahati Bench (Original Applications and Contempt Petitions)",
    short_name: "CAT",
    level: "tribunal",
    family: null,
    est_code: null,
    ref_code: "CATGH",
    district: null,
    complex: null,
    place: "Guwahati",
  },
];

function caseType(id: string, courtId: string, short: string, full: string | null, code: number | null): S["CourtCaseTypeOut"] {
  return { id, court_id: courtId, case_type_code: code, type_name: short, short_name: short, full_name: full, source: code === null ? "admin" : "napix", is_active: true };
}

function caseTypes(courtId: string): S["CourtCaseTypesOut"] {
  if (courtId === ENTRY_SAMPLE.courtId) {
    return {
      loaded: true,
      items: [
        caseType("0192a3b4-0000-7000-8000-0000000000t1", courtId, "SLP(C)", "Special Leave Petition (Civil)", null),
        caseType("0192a3b4-0000-7000-8000-0000000000t2", courtId, "CA", "Civil Appeal", null),
        { ...caseType("0192a3b4-0000-7000-8000-0000000000t3", courtId, "TP(C)", "Transfer Petition (Civil)", null), is_active: false },
      ],
    };
  }
  if (courtId === ENTRY_SAMPLE.tribunalId) return { loaded: true, items: [] };
  if (courtId === ENTRY_SAMPLE.dcId) return { loaded: false, items: [] };
  return {
    loaded: true,
    items: [
      caseType("0192a3b4-0000-7000-8000-0000000000t4", courtId, "WP(C)", "Writ Petition (Civil)", 111),
      caseType("0192a3b4-0000-7000-8000-0000000000t5", courtId, "WA", "Writ Appeal", 112),
    ],
  };
}

function courtAdmin(c: S["CourtBriefOut"], i: number): S["CourtAdminOut"] {
  return {
    ...c,
    is_active: i !== 4,
    deactivated_at: i === 4 ? "2026-11-30T05:30:00Z" : null,
    editable: !c.family,
    cases: [54_667, 120, 3_210, 4, 0][i] ?? 0,
    case_types: [312, 290, 0, 2, 0][i] ?? 0,
    dc_dist_code: c.family === "dc" ? 6 : null,
  };
}

/** A lookup's answer by variant (`not_found` by default). */
function lookupAnswer(variant: string | undefined): S["CaseEntryLookupOut"] {
  const base: S["CaseEntryLookupOut"] = {
    lookup_id: "0192a3b4-0000-7000-8000-0000000000k1",
    outcome: "not_found",
    reason: null,
    calls: 1,
    expires_at: "2099-01-01T00:00:00Z",
    found: null,
    candidates: [],
    band: null,
    holder: null,
  };
  if (variant === "entry-found") {
    return {
      ...base,
      outcome: "found",
      calls: 0,
      band: "high",
      found: {
        case_id: "0192a3b4-0000-7000-8000-0000000000k2",
        ref_no: "ASLMS/GHC/CASE/2026/000777",
        case_no_text: "WP(C)/1234/2026",
        case_type: "WP(C)",
        cnr: "GAHC010012342026",
        court: "Gauhati High Court, Principal Seat at Guwahati",
        reg_no: 1234,
        reg_year: 2026,
        filing_no: null,
        filing_year: null,
        filing_date: "2026-01-10",
        registration_date: "2026-01-12",
        disposal_date: null,
        next_hearing_on: "2099-02-01",
        petitioner_summary: STRESS.party,
        respondent_summary: "The State of Assam, represented by the Commissioner and Secretary to the Government of Assam",
        status: "pending",
        has_details: true,
      },
    };
  }
  if (variant === "entry-held" || variant === "entry-yours") {
    return {
      ...base,
      outcome: variant === "entry-held" ? "held_elsewhere" : "already_held",
      calls: 0,
      holder: {
        case_id: null,
        ref_no: "ASLMS/GHC/CASE/2026/000778",
        department: { code: "HEALTH", name: "Health and Family Welfare" },
        office: { code: "HEALTH", name: "Health and Family Welfare" },
      },
    };
  }
  if (variant === "entry-unavailable") return { ...base, outcome: "unavailable", reason: "napix_busy", calls: 0 };
  if (variant === "entry-not-covered") return { ...base, outcome: "not_covered", calls: 0 };
  return base;
}

const BY = { name: "Anita Sharma Baruah", designation: STRESS.designation, office_code: "EDU", office_name: "Education" };

function entryOf(variant: string): S["CaseEntryOut"] {
  return {
    id: "0192a3b4-0000-7000-8000-0000000000e1",
    case_id: "0192a3b4-0000-7000-8000-0000000000e2",
    state: "manual",
    origin: "form",
    lookup_outcome: "not_covered",
    court: { id: ENTRY_SAMPLE.courtId, name: "Supreme Court of India", family: null },
    department: { code: "EDU", name: "Education" },
    entered_by: { at: "2026-12-01T05:30:00Z", ...BY },
    current_version: 3,
    current: {
      court_id: ENTRY_SAMPLE.courtId,
      case_type_id: "0192a3b4-0000-7000-8000-0000000000t1",
      number: 451,
      year: 2026,
      number_kind: "registration",
      number_as_printed: "SLP(C) No. 451 of 2026 (Arising out of WA No. 100 of 2025)",
      parties: { petitioners: [{ name: "The State of Assam" }], respondents: [{ name: STRESS.party }] },
      our_side: "petitioner",
      filing_date: "2026-11-20",
      status: "pending",
      next_hearing_date: "2099-01-15",
      next_purpose: "Admission",
      subject: "Pay fixation of a retired teacher under the revised pay rules; the High Court allowed the writ appeal.",
      advocates: { ours: [{ name: "Standing Counsel, Education", counsel_code: null, bar_reg_no: null }], other: [] },
    },
    linked_at: null,
    typed_cnr: null,
    recheck: { count: 0, last_at: null, last_outcome: null, next_at: null },
    matches:
      variant === "manual-found"
        ? [
            {
              id: "0192a3b4-0000-7000-8000-0000000000e3",
              cnr: "GAHC010099992026",
              court_case_ref_no: null,
              created_at: "2026-12-05T05:30:00Z",
              decided_at: null,
              decided_by: null,
              decision_remark: null,
              found_by: "recheck",
              result: null,
              status: "open",
              summary: { type_name: "WP(C)", reg_no: 9999, reg_year: 2026, pet_name: STRESS.party, res_name: "The State of Assam" },
            },
          ]
        : [],
    versions: [
      { version: 1, kind: "entered", at: "2026-12-01T05:30:00Z", by: BY, changed: [], reason: null, values: {} },
      { version: 2, kind: "corrected", at: "2026-12-02T05:30:00Z", by: BY, changed: ["subject", "advocates"], reason: "The subject and our advocate were missing when the case was entered.", values: {} },
      { version: 3, kind: "hearing_update", at: "2026-12-09T05:30:00Z", by: BY, changed: ["next_hearing_date", "next_purpose", "last_hearing"], reason: null, values: {} },
    ],
  };
}

function chainOf(): S["CaseChainOut"] {
  return {
    case: {
      case_id: "0192a3b4-0000-7000-8000-0000000000e2",
      ref_no: SAMPLE.caseRef,
      case_no_text: STRESS.caseNo,
      court: { id: ENTRY_SAMPLE.courtId, name: "Supreme Court of India", level: "sc" },
      petitioner_summary: null,
      respondent_summary: null,
      visible: true,
    },
    earlier: [
      {
        case_id: "0192a3b4-0000-7000-8000-0000000000e4",
        ref_no: "ASLMS/GHC/CASE/2025/000100",
        case_no_text: "WA/100/2025",
        court: { id: ENTRY_SAMPLE.hcId, name: "Gauhati High Court, Principal Seat at Guwahati", level: "hc" },
        petitioner_summary: "The State of Assam",
        respondent_summary: STRESS.party,
        visible: true,
        link: { id: "0192a3b4-0000-7000-8000-0000000000l1", relation: "appeal", note: "The State's appeal against the writ appeal's judgment.", source: "officer", linked_by: "Anita Sharma Baruah", linked_at: "2026-12-03T05:30:00Z" },
      },
      {
        case_id: null,
        ref_no: "ASLMS/ASKM01/CASE/2020/000012",
        case_no_text: "Title Suit 12/2020",
        court: { id: ENTRY_SAMPLE.dcId, name: "Court of the District and Sessions Judge", level: "dc" },
        petitioner_summary: null,
        respondent_summary: null,
        visible: false,
        link: { id: "0192a3b4-0000-7000-8000-0000000000l2", relation: "other", note: null, source: "suggestion", linked_by: null, linked_at: "2026-12-04T05:30:00Z" },
      },
    ],
    later: [],
  };
}

function suggestionsOf(): S["ChainSuggestionsOut"] {
  return {
    items: [
      {
        lower_court_row_id: "0192a3b4-0000-7000-8000-0000000000s1",
        level: "dc",
        court_name: "Court of the Civil Judge (Senior Division), Kamrup (Metro)",
        case_no_text: "Money Suit 45/2019",
        decision_date: "2021-03-01",
        action: "enter",
        case: null,
        enter: { court_id: ENTRY_SAMPLE.dcId, court_name: "Court of the District and Sessions Judge", number_as_printed: "M.S. 45/2019" },
      },
    ],
  };
}

/**
 * The answers of the manual-case-entry screens, or undefined for every other request. `caseDetail` is the sample
 * case as the general fixtures answer it (tidied), made one entered by hand for the manual variants.
 */
export function entriesAnswer(
  method: string,
  apiPath: string,
  url: URL,
  variant: string | undefined,
  caseDetail: () => S["CaseDetailOut"],
): { status: number; body: unknown } | undefined {
  if (method === "POST" && apiPath === "/case-entries/lookup") return { status: 200, body: lookupAnswer(variant) };
  if (method !== "GET") return undefined;
  if (apiPath === "/reference/courts") {
    const active = url.searchParams.get("active") !== "false";
    return { status: 200, body: { items: COURTS.filter((_, i) => (active ? i !== 4 : true)) } };
  }
  const types = /^\/(?:reference|admin)\/courts\/([^/]+)\/case-types$/.exec(apiPath);
  if (types) return { status: 200, body: caseTypes(types[1]!) };
  if (apiPath === "/admin/courts") {
    const items = COURTS.map(courtAdmin);
    return { status: 200, body: { items, total: items.length, limit: 50, offset: 0 } };
  }
  const manual = variant === "manual-case" || variant === "manual-found";
  if (/^\/cases\/[^/]+\/entry$/.test(apiPath)) {
    return manual ? { status: 200, body: entryOf(variant) } : { status: 404, body: { detail: { code: "not_found", message: "not entered by hand" } } };
  }
  if (/^\/cases\/[^/]+\/chain$/.test(apiPath)) return { status: 200, body: chainOf() };
  if (/^\/cases\/[^/]+\/chain\/suggestions$/.test(apiPath)) return { status: 200, body: suggestionsOf() };
  if (manual && /^\/cases\/[^/]+$/.test(apiPath)) {
    const c = caseDetail();
    return {
      status: 200,
      body: {
        ...c,
        manual_entry: true,
        court_family: null,
        dossier_status: "not_fetched",
        court: { ...c.court, est_code: null, name: "Supreme Court of India" },
        identity: { ...c.identity, case_no_text: "SLP(C)/451/2026", cnr: null },
        workflow: { ...c.workflow, upload: true, next_dates: true },
        // owned by the login's department, so the holder's actions show (the API decides them all)
        ownership: {
          ...c.ownership,
          primary: { office_code: "EDU", office_name: "Education", unit: null, officer: null, claimed_at: "2026-12-01T05:30:00Z" },
        },
      },
    };
  }
  return undefined;
}
