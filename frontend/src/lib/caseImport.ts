/**
 * Enter From a Sheet (design manual-case-entry, round 6 `case-entry-import`, decisions 49 and 55): the pure rules of
 * the sheet screens. Display only: the API checks the sheet, queues the court lookups, refreshes the rows on every
 * read and decides every apply again with the plan's fingerprint.
 */
import type { CaseImport, CaseImportDetail, CaseImportRow, CaseImportRowState, Me } from "./api/types";
import { labelFor } from "./displayLabels";
import { formatBytes } from "./format";
import { T } from "./messages";

/** The largest sheet the API reads (`CASE_IMPORT_MAX_BYTES`, 5 MB) and its row limit (`CASE_IMPORT_MAX_ROWS`). */
export const SHEET_MAX_BYTES = 5 * 1024 * 1024;
export const SHEET_MAX_ROWS = 500;
export const SHEET_ACCEPT = ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
export const TEMPLATE_URL = "/api/backend/case-entries/imports/template";

/** The rows of one review page, and the most rows the API returns in one read (the found rows, for the ticks). */
export const REVIEW_PAGE = 50;
export const ALL_ROWS = 500;

/** The departments where the reader may enter cases from a sheet: `cases.enter_bulk` and `cases.enter` there. */
export function bulkDepartments(me: Pick<Me, "memberships"> | null | undefined): string[] {
  const out: string[] = [];
  for (const m of me?.memberships ?? []) {
    if (m.is_active === false || !m.department_code) continue;
    const fns = m.functions ?? [];
    if (!fns.includes("cases.enter_bulk") || !fns.includes("cases.enter")) continue;
    if (!out.includes(m.department_code)) out.push(m.department_code);
  }
  return out;
}

/** Why a chosen file is refused before it is sent, or null (the API checks again, and scans it). */
export function sheetProblem(file: File | null): string | null {
  if (!file) return T.caseImport.fileMissing;
  if (!file.name.toLowerCase().endsWith(".xlsx")) return T.caseImport.fileWrongType;
  if (file.size > SHEET_MAX_BYTES) return T.caseImport.fileTooLarge(formatBytes(SHEET_MAX_BYTES));
  return null;
}

/** The row states in the order the filter chips show them. */
export const ROW_STATES: readonly CaseImportRowState[] = [
  "found",
  "not_found",
  "unavailable",
  "not_covered",
  "held_elsewhere",
  "already_held",
  "repeat_in_sheet",
  "error",
  "ready",
  "looking_up",
  "applied",
  "skipped",
];

export function parseRowState(value: string | undefined): CaseImportRowState | null {
  return value && (ROW_STATES as readonly string[]).includes(value) ? (value as CaseImportRowState) : null;
}

/** The kit's badge tones; undefined is the neutral badge. */
export type Tone = "success" | "warning" | "danger" | "info" | undefined;

/** A row state's badge tone: found and applied green, held and errors red, waiting navy, the rest neutral. */
export function stateTone(state: CaseImportRowState): Tone {
  if (state === "found" || state === "applied") return "success";
  if (state === "error" || state === "held_elsewhere") return "danger";
  if (state === "unavailable" || state === "repeat_in_sheet") return "warning";
  if (state === "ready" || state === "looking_up") return "info";
  return undefined;
}

export function statusTone(status: CaseImport["status"]): Tone {
  if (status === "applied") return "success";
  if (status === "abandoned") return undefined;
  if (status === "looking_up") return "info";
  return "warning";
}

function n(counts: Record<string, number> | undefined, key: string): number {
  return counts?.[key] ?? 0;
}

/** Check the Court Records is offered: the sheet is checked (or ready, with rows waiting again) and some rows wait for a lookup. */
export function canLookUp(imp: Pick<CaseImport, "status" | "counts">): boolean {
  return (imp.status === "checked" || imp.status === "ready") && n(imp.counts, "ready") > 0;
}

/** Apply is offered: not applied or closed, and no row waits for the court system. */
export function canApply(imp: Pick<CaseImport, "status" | "counts">): boolean {
  if (imp.status !== "checked" && imp.status !== "ready") return false;
  return n(imp.counts, "ready") === 0 && n(imp.counts, "looking_up") === 0;
}

/** The lookups' progress: the rows that still wait, of the rows the sheet has. */
export function lookupProgress(imp: Pick<CaseImportDetail, "waiting" | "row_count">): { done: number; waiting: number; total: number } {
  const total = imp.row_count;
  const waiting = Math.min(imp.waiting, total);
  return { done: total - waiting, waiting, total };
}

/** What Apply will do with these ticks, as the API counts it (decision 49). */
export function applyPlan(counts: Record<string, number> | undefined, ticked: number) {
  const found = n(counts, "found");
  const claim = Math.min(ticked, found);
  const byHand = n(counts, "not_found") + n(counts, "unavailable") + n(counts, "not_covered");
  const skip = found - claim;
  const leave = n(counts, "error") + n(counts, "held_elsewhere") + n(counts, "already_held") + n(counts, "repeat_in_sheet");
  return { claim, byHand, skip, leave, any: claim + byHand > 0 };
}

/** The exact matches among rows (what Tick All Exact Matches ticks). */
export function exactRows(rows: readonly Pick<CaseImportRow, "row_no" | "exact">[]): number[] {
  return rows.filter((r) => r.exact).map((r) => r.row_no);
}

/** The case as typed in one line: "WP(C) 12/2024" (a filing number says so), or the CNR when only that is typed. */
export function typedCase(typed: CaseImportRow["typed"]): string {
  const parts: string[] = [];
  if (typed.case_type && typed.number && typed.year) {
    const no = `${typed.case_type} ${typed.number}/${typed.year}`;
    parts.push(typed.number_kind === "filing" ? `${no} (${T.caseImport.numberKinds.filing})` : no);
  }
  if (typed.cnr) parts.push(typed.cnr);
  return parts.join(" · ") || T.caseImport.emptyCell;
}

/** The parties as typed, "A vs B", or null when neither side is typed. */
export function typedParties(typed: CaseImportRow["typed"]): string | null {
  const p = typed.petitioners.join(", ");
  const r = typed.respondents.join(", ");
  if (!p && !r) return null;
  return `${p || T.caseImport.emptyCell} ${T.vs} ${r || T.caseImport.emptyCell}`;
}

/** The court record in one line: its number as the court prints it, else type number/year, and its CNR. */
export function recordCase(found: NonNullable<CaseImportRow["court_record"]>): string {
  const no =
    found.case_no_text ?? (found.case_type && found.reg_no && found.reg_year ? `${found.case_type} ${found.reg_no}/${found.reg_year}` : null);
  return [no, found.cnr].filter(Boolean).join(" · ") || T.caseImport.emptyCell;
}

export function recordParties(found: NonNullable<CaseImportRow["court_record"]>): string | null {
  if (!found.petitioner_summary && !found.respondent_summary) return null;
  return `${found.petitioner_summary ?? T.caseImport.emptyCell} ${T.vs} ${found.respondent_summary ?? T.caseImport.emptyCell}`;
}

/** The typed CNR differs from the court record's (both present). */
export function cnrDiffers(row: Pick<CaseImportRow, "typed" | "court_record">): boolean {
  const typed = row.typed.cnr?.replace(/\s+/g, "").toUpperCase();
  const court = row.court_record?.cnr?.toUpperCase();
  return !!typed && !!court && typed !== court;
}

/** What the apply did, as lines in a fixed order (the claims first, the rows left alone last). */
export function appliedLines(applied: Record<string, number> | null | undefined): { key: string; label: string; value: number }[] {
  if (!applied) return [];
  const out: { key: string; label: string; value: number }[] = [];
  for (const key of ["claimed_court_record", "entered_by_hand", "skipped"]) {
    if (applied[key]) out.push({ key, label: T.caseImport.appliedWords[key]!, value: applied[key]! });
  }
  for (const [key, value] of Object.entries(applied)) {
    if (!key.startsWith("left_") || !value) continue;
    const state = key.slice(5);
    out.push({ key, label: T.caseImport.leftWords(labelFor(T.caseImport.rowStates, state)), value });
  }
  return out;
}

/** The sheet's own page. */
export function importPath(id: string): string {
  return `/case-entries/imports/${encodeURIComponent(id)}`;
}
