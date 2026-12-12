/**
 * Enter From a Sheet in the browser check (design manual-case-entry, round 6 `case-entry-import`, decisions 49 and 55):
 * the sheets checked, and one sheet in each of its states with a row in every row state, long names and parties from
 * `STRESS`, so the review table is measured at its widest.
 *
 * Variants: none answers the sheet ready to apply; `import-checked` before Check the Court Records; `import-looking-up`
 * while lookups wait; `import-applied` after Apply. No variant writes: Check a Sheet and Apply are never sent in the
 * browser check (only their dialogs are opened). Every value is made up; no CNR or number belongs to a real case.
 */
import type { components } from "@/lib/api/schema";

import { STRESS } from "./synth";

type S = components["schemas"];

export const IMPORT_SAMPLE = {
  id: "0192a3b4-0000-7000-8000-0000000000i1",
};

const DEPT = { code: "EDU", name: "Department of School Education, Government of Assam, Dispur" };
const HC = "Gauhati High Court, Principal Seat at Guwahati";

function sheet(extra: Partial<S["CaseImportOut"]> = {}): S["CaseImportOut"] {
  return {
    id: IMPORT_SAMPLE.id,
    department: DEPT,
    file_name: "School Education Department case register, writ petitions and appeals 2019 to 2026 (final).xlsx",
    file_bytes: 1_284_096,
    file_sha256: "c".repeat(64),
    row_count: 12,
    status: "ready",
    fingerprint: "3f9a0c71b2de",
    counts: { found: 3, not_found: 2, unavailable: 1, not_covered: 1, held_elsewhere: 1, already_held: 1, repeat_in_sheet: 1, error: 2 },
    applied: null,
    checked_by: "Anita Sharma Baruah",
    created_at: "2026-12-10T05:00:00Z",
    lookups_started_at: "2026-12-10T05:04:00Z",
    applied_at: null,
    abandoned_at: null,
    ...extra,
  };
}

type Row = S["CaseImportRowOut"];

function typed(n: number, extra: Partial<Row["typed"]> = {}): Row["typed"] {
  return {
    court: HC,
    case_type: "WP(C)",
    number: 10_000 + n,
    year: 2025,
    number_kind: "registration",
    cnr: null,
    petitioners: [STRESS.party.split(" VS ")[0]!],
    respondents: ["The State of Assam and 6 others"],
    our_side: "respondent",
    next_hearing_date: null,
    status: "pending",
    ...extra,
  };
}

function row(n: number, state: Row["state"], extra: Partial<Row> = {}): Row {
  return { row_no: n, state, typed: typed(n), problems: [], exact: false, confirm: false, court_record: null, candidates: [], holder: null, case: null, ...extra };
}

function record(n: number): NonNullable<Row["court_record"]> {
  return {
    case_id: `0192a3b4-0000-7000-8000-00000000c${String(n).padStart(3, "0")}`,
    ref_no: `ASLMS/GHC/CASE/2025/0${String(54_000 + n)}`,
    cnr: `GAHC0100${String(10_000 + n).padStart(6, "0")}2025`,
    court: HC,
    case_type: "WP(C)",
    case_no_text: `WP(C)/${10_000 + n}/2025`,
    reg_no: 10_000 + n,
    reg_year: 2025,
    filing_no: null,
    filing_year: null,
    petitioner_summary: STRESS.party.split(" VS ")[0]!,
    respondent_summary: "THE STATE OF ASSAM AND 6 ORS",
    status: "pending",
    filing_date: "2025-02-11",
    registration_date: "2025-02-14",
    disposal_date: null,
    next_hearing_on: "2026-12-18",
    has_details: true,
  };
}

function rows(variant: string | undefined): Row[] {
  if (variant === "import-checked" || variant === "import-looking-up") {
    const waiting: Row["state"] = variant === "import-checked" ? "ready" : "looking_up";
    return [
      ...[2, 3, 4, 5, 6, 7, 8].map((n) => row(n, waiting)),
      row(9, "not_covered", { typed: typed(9, { court: "Central Administrative Tribunal, Guwahati Bench", case_type: "OA", number: 451, year: 2024 }) }),
      row(10, "repeat_in_sheet"),
      row(11, "already_held", { holder: { department: DEPT, ref_no: "ASLMS/GHC/CASE/2025/054011", case_id: "0192a3b4-0000-7000-8000-00000000c011" } }),
      row(12, "error", { problems: [{ column: "Year", code: "bad_year", message: "the year is not a year between 1950 and this year" }] }),
      row(13, "error", {
        typed: typed(13, { case_type: null, number: null, year: null }),
        problems: [
          { column: "Case Type", code: "unknown_case_type", message: `the case type "${STRESS.caseNo}" is not one of the court's case types` },
          { column: "", code: "identity_missing", message: "a row needs a CNR, or the case type, number and year" },
        ],
      }),
    ];
  }
  const applied = variant === "import-applied";
  const found = (n: number): Row =>
    applied
      ? row(n, "applied", { confirm: true, case: { case_id: record(n).case_id, ref_no: record(n).ref_no } })
      : row(n, "found", { exact: true, court_record: record(n) });
  return [
    found(2),
    found(3),
    row(4, "found", {
      candidates: [1, 2].map((k) => ({
        case_id: `0192a3b4-0000-7000-8000-00000000d00${k}`,
        ref_no: `ASLMS/GHC/CASE/2025/05410${k}`,
        cnr: `GAHC01000${k}0042025`,
        case_no_text: `WP(C)/10004/2025`,
        petitioner_summary: "RAMESWAR KALITA",
        respondent_summary: "THE STATE OF ASSAM",
      })) as Row["candidates"],
    }),
    applied
      ? row(5, "applied", { case: { case_id: "0192a3b4-0000-7000-8000-00000000c005", ref_no: "ASLMS/GHC/CASE/2025/054005" } })
      : row(5, "not_found", { typed: typed(5, { number_kind: "filing", cnr: "GAHC010100052025" }) }),
    applied ? row(6, "applied", { case: { case_id: "0192a3b4-0000-7000-8000-00000000c006", ref_no: "ASLMS/GHC/CASE/2025/054006" } }) : row(6, "not_found"),
    applied ? row(7, "applied", { case: { case_id: "0192a3b4-0000-7000-8000-00000000c007", ref_no: "ASLMS/GHC/CASE/2025/054007" } }) : row(7, "unavailable"),
    row(8, applied ? "applied" : "not_covered", {
      typed: typed(8, { court: "Central Administrative Tribunal, Guwahati Bench (Original Applications and Contempt Petitions)", case_type: "OA", number: 451, year: 2024 }),
      case: applied ? { case_id: "0192a3b4-0000-7000-8000-00000000c008", ref_no: "ASLMS/CATGH/CASE/2024/000451" } : null,
    }),
    row(9, "held_elsewhere", { holder: { department: { code: "FIN", name: "Finance Department, Government of Assam" }, ref_no: "ASLMS/GHC/CASE/2025/054009", case_id: null } }),
    row(10, "already_held", { holder: { department: DEPT, ref_no: "ASLMS/GHC/CASE/2025/054010", case_id: "0192a3b4-0000-7000-8000-00000000c010" } }),
    row(11, "repeat_in_sheet"),
    row(12, "error", { problems: [{ column: "Year", code: "bad_year", message: "the year is not a year between 1950 and this year" }] }),
    row(13, "error", { problems: [{ column: "CNR", code: "bad_cnr", message: "a CNR is four letters and twelve digits" }] }),
  ];
}

function detail(variant: string | undefined, url: URL): S["CaseImportDetailOut"] {
  const all = rows(variant);
  const states = url.searchParams.getAll("state");
  const shown = states.length ? all.filter((r) => states.includes(r.state)) : all;
  const counts: Record<string, number> = {};
  for (const r of all) counts[r.state] = (counts[r.state] ?? 0) + 1;
  const status: S["CaseImportOut"]["status"] =
    variant === "import-checked" ? "checked" : variant === "import-looking-up" ? "looking_up" : variant === "import-applied" ? "applied" : "ready";
  return {
    ...sheet({
      status,
      counts,
      row_count: all.length,
      lookups_started_at: variant === "import-checked" ? null : "2026-12-10T05:04:00Z",
      applied_at: variant === "import-applied" ? "2026-12-10T07:30:00Z" : null,
      applied: variant === "import-applied" ? { claimed_court_record: 2, entered_by_hand: 4, skipped: 1, left_held_elsewhere: 1, left_already_held: 1, left_repeat_in_sheet: 1, left_error: 2 } : null,
    }),
    waiting: variant === "import-looking-up" ? 7 : 0,
    exact_matches: shown.filter((r) => r.exact).length,
    total: shown.length,
    rows: shown,
  };
}

/** The answers of the sheet screens, or undefined for every other request. */
export function importsAnswer(method: string, apiPath: string, url: URL, variant: string | undefined): { status: number; body: unknown } | undefined {
  if (method !== "GET" || !apiPath.startsWith("/case-entries/imports")) return undefined;
  if (apiPath === "/case-entries/imports") {
    const items: S["CaseImportOut"][] = [
      sheet(),
      sheet({ id: "0192a3b4-0000-7000-8000-0000000000i2", file_name: "register-2024.xlsx", status: "applied", row_count: 48, applied_at: "2026-12-01T06:00:00Z", applied: { claimed_court_record: 40, entered_by_hand: 8 } }),
      sheet({ id: "0192a3b4-0000-7000-8000-0000000000i3", file_name: "old-register.xlsx", status: "abandoned", row_count: 7, abandoned_at: "2026-11-20T22:20:00Z" }),
      sheet({ id: "0192a3b4-0000-7000-8000-0000000000i4", file_name: "pending.xlsx", status: "looking_up", row_count: STRESS.count % 500 }),
    ];
    return { status: 200, body: { items, total: items.length } };
  }
  if (apiPath === `/case-entries/imports/${IMPORT_SAMPLE.id}`) return { status: 200, body: detail(variant, url) };
  return undefined;
}
