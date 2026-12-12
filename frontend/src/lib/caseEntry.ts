/**
 * Cases entered by hand in the portal (design manual-case-entry, round 5 `manual-case-entry-portal`, decision 55): the
 * pure rules of the Enter a Case steps, the comparison with the court's record, the Entry Record, Edit Entry, Update
 * After Hearing and the case chain. Display only: the API decides every lookup, save, claim and correction, and runs
 * every check again (decisions 30 to 46).
 */
import type {
  CaseDetail,
  CaseEntry,
  CaseEntryFound,
  CaseEntryLookupBody,
  CaseEntryMatch,
  CaseEntryValues,
  CourtBrief,
  CourtCaseType,
  HearingUpdateBody,
  Me,
} from "./api/types";
import { departmentsOf } from "./can";
import { labelFor } from "./displayLabels";
import { T } from "./messages";
import { queryString } from "./params";

/** The CNR pattern of the API (`CNR_RE`): four letters and twelve digits. */
export const CNR_RE = /^[A-Z]{4}\d{12}$/;

export const YEAR_MIN = 1950;

/** Spaces dropped and capitals, as a CNR is typed. */
export function normaliseCnr(value: string): string {
  return value.replace(/\s+/g, "").toUpperCase();
}

/** A court ASLMS can look up in NAPIX (a High Court seat or an Assam district court): it has a NAPIX family. */
export function coveredCourt(court: Pick<CourtBrief, "family"> | null | undefined): boolean {
  return court?.family === "hc" || court?.family === "dc";
}

/** The court whose establishment code begins the CNR, among the courts ASLMS can check (decision 34). */
export function courtForCnr(cnr: string, courts: readonly CourtBrief[]): CourtBrief | null {
  const prefix = normaliseCnr(cnr).slice(0, 6);
  if (prefix.length < 6) return null;
  return courts.find((c) => coveredCourt(c) && c.est_code === prefix) ?? null;
}

/** Why a typed CNR is refused before any call, or null. */
export function cnrProblem(cnr: string, court: Pick<CourtBrief, "est_code"> | null): string | null {
  const v = normaliseCnr(cnr);
  if (!v) return T.entry.required;
  if (!CNR_RE.test(v)) return T.entry.cnrPattern;
  if (court?.est_code && !v.startsWith(court.est_code)) return T.entry.cnrPrefix(court.est_code);
  return null;
}

// ------------------------------------------------------------------------------------------------ the Court Picker

/** The words a court is found by: its name, short name, codes, district, complex and place. */
function haystack(c: CourtBrief): string {
  return [c.name, c.short_name, c.est_code, c.ref_code, c.district, c.complex, c.place].filter(Boolean).join(" ").toLowerCase();
}

export function filterCourts(courts: readonly CourtBrief[], q: string): CourtBrief[] {
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (words.length === 0) return [...courts];
  return courts.filter((c) => {
    const text = haystack(c);
    return words.every((w) => text.includes(w));
  });
}

export interface CourtGroup {
  label: string;
  options: { value: string; label: string }[];
}

/** One court's line in the picker: its name, and the complex for a district court whose name does not say it. */
export function courtLabel(c: CourtBrief): string {
  if (c.level === "dc" && c.complex && !c.name.toLowerCase().includes(c.complex.toLowerCase())) return `${c.name} · ${c.complex}`;
  return c.name;
}

const byName = (a: CourtBrief, b: CourtBrief) => a.name.localeCompare(b.name);

/**
 * The Court Picker's groups (decision 55): High Court Seats, District Courts (one group per district, by name, a
 * district NAPIX did not name last), Supreme Court, and Tribunals and Other Forums. An empty group is left out.
 */
export function groupCourts(courts: readonly CourtBrief[]): CourtGroup[] {
  const option = (c: CourtBrief) => ({ value: c.id, label: courtLabel(c) });
  const out: CourtGroup[] = [];
  const high = courts.filter((c) => c.level === "hc").sort((a, b) => {
    // the Gauhati High Court's seats (read from NAPIX) first, then the other High Courts kept as forums
    if (!!a.family !== !!b.family) return a.family ? -1 : 1;
    return (a.est_code ?? "").localeCompare(b.est_code ?? "") || byName(a, b);
  });
  if (high.length) out.push({ label: T.entry.groupHighCourt, options: high.map(option) });
  const districts = new Map<string, CourtBrief[]>();
  for (const c of courts.filter((x) => x.level === "dc")) {
    const key = c.district ?? "";
    districts.set(key, [...(districts.get(key) ?? []), c]);
  }
  const keys = [...districts.keys()].sort((a, b) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
  for (const key of keys) {
    out.push({ label: T.entry.groupDistrict(key || null), options: (districts.get(key) ?? []).sort(byName).map(option) });
  }
  const supreme = courts.filter((c) => c.level === "sc").sort(byName);
  if (supreme.length) out.push({ label: T.entry.groupSupreme, options: supreme.map(option) });
  const forums = courts.filter((c) => c.level === "tribunal" || c.level === "other").sort(byName);
  if (forums.length) out.push({ label: T.entry.groupForums, options: forums.map(option) });
  return out;
}

// ------------------------------------------------------------------------------------------------ who enters

/** The departments the login may enter a case for: active memberships with a department holding `cases.enter`. */
export function enterDepartments(me: Pick<Me, "memberships"> | null | undefined): string[] {
  const out: string[] = [];
  for (const m of me?.memberships ?? []) {
    if (m.is_active === false || !m.department_code) continue;
    if (!(m.functions ?? []).includes("cases.enter")) continue;
    if (!out.includes(m.department_code)) out.push(m.department_code);
  }
  return out;
}

/**
 * The holder rule as the case page can see it (API "the holder rule"): the case is with the reader, or the owning
 * department is one of the reader's. Display only: the server checks the exact rule (membership, officer type and
 * function) on every write and answers 403 `not_holder`.
 */
export function holderLike(me: Pick<Me, "memberships" | "user"> | null | undefined, c: Pick<CaseDetail, "custody" | "ownership">): boolean {
  if (!me) return false;
  if (c.custody?.holder_user && c.custody.holder_user.id === me.user.id) return true;
  const owner = c.ownership.primary?.office_code;
  return !!owner && departmentsOf(me).includes(owner);
}

// ------------------------------------------------------------------------------------------------ step 1: which case

export interface Identity {
  courtId: string;
  /** For a court ASLMS can check: by CNR or by case type, number and year. */
  mode: "number" | "cnr";
  cnr: string;
  caseTypeId: string;
  number: string;
  year: string;
  filing: boolean;
  printed: string;
}

export const EMPTY_IDENTITY: Identity = { courtId: "", mode: "number", cnr: "", caseTypeId: "", number: "", year: "", filing: false, printed: "" };

/** Whether the identity is given by CNR (only for a court ASLMS can check, decision 34). */
export function byCnr(identity: Identity, court: CourtBrief | null): boolean {
  return coveredCourt(court) && identity.mode === "cnr";
}

function wholeNumber(value: string, min: number, max: number): number | null {
  if (!/^\d+$/.test(value.trim())) return null;
  const n = Number(value.trim());
  return n >= min && n <= max ? n : null;
}

/** The field errors of step 1 (the API checks again): the minimum of decision 6. */
export function identityProblems(identity: Identity, court: CourtBrief | null, now: Date = new Date()): Record<string, string> {
  const out: Record<string, string> = {};
  if (!court) {
    out.court = T.entry.required;
    return out;
  }
  if (byCnr(identity, court)) {
    const p = cnrProblem(identity.cnr, court);
    if (p) out.cnr = p;
    return out;
  }
  if (!identity.caseTypeId) out.caseType = T.entry.required;
  if (wholeNumber(identity.number, 1, 99_999_999) === null) out.number = identity.number.trim() ? T.entry.numberRange : T.entry.required;
  if (wholeNumber(identity.year, YEAR_MIN, now.getFullYear() + 1) === null) out.year = identity.year.trim() ? T.entry.yearRange : T.entry.required;
  return out;
}

/** `POST /case-entries/lookup`'s body. */
export function lookupBody(identity: Identity, court: CourtBrief, office: string | null): CaseEntryLookupBody {
  const base = { court_id: court.id, office_code: office ?? undefined } as CaseEntryLookupBody;
  if (byCnr(identity, court)) return { ...base, cnr: normaliseCnr(identity.cnr) };
  return {
    ...base,
    case_type_id: identity.caseTypeId,
    number: Number(identity.number.trim()),
    year: Number(identity.year.trim()),
    number_kind: identity.filing && coveredCourt(court) ? "filing" : "registration",
  };
}

/** The identity part of the save's values: exactly the lookup's (the API refuses another). */
export function identityValues(identity: Identity, court: CourtBrief): CaseEntryValues {
  if (byCnr(identity, court)) {
    return { court_id: court.id, cnr: normaliseCnr(identity.cnr), number_kind: "registration", status: "pending" };
  }
  const printed = identity.printed.trim();
  return {
    court_id: court.id,
    case_type_id: identity.caseTypeId,
    number: Number(identity.number.trim()),
    year: Number(identity.year.trim()),
    number_kind: identity.filing && coveredCourt(court) ? "filing" : "registration",
    number_as_printed: !coveredCourt(court) && printed ? printed : null,
    status: "pending",
  };
}

// ------------------------------------------------------------------------------------------------ step 2: the comparison

export interface CompareRow {
  key: string;
  label: string;
  court: string;
  typed: string;
  /** Both sides have a value and they differ. */
  differs: boolean;
}

const dash = "—";

function same(a: string, b: string): boolean {
  return a.replace(/\s+/g, "").toLowerCase() === b.replace(/\s+/g, "").toLowerCase();
}

/**
 * The found court record beside what the officer typed (decision 31 and 55, step 2), with the differences marked. Only
 * the fields the officer typed are compared; the court's other facts are shown for recognition.
 */
export function compareRecord(
  found: CaseEntryFound,
  identity: Identity,
  { courtName, typeName }: { courtName: string; typeName: string | null },
): CompareRow[] {
  const rows: CompareRow[] = [];
  const add = (key: string, label: string, court: string | number | null | undefined, typed: string | number | null | undefined) => {
    const c = court === null || court === undefined || court === "" ? dash : String(court);
    const t = typed === null || typed === undefined || typed === "" ? dash : String(typed);
    rows.push({ key, label, court: c, typed: t, differs: c !== dash && t !== dash && !same(c, t) });
  };
  add("court", T.entry.rowCourt, found.court, courtName);
  const cnr = identity.mode === "cnr";
  const filing = identity.filing;
  add("case_type", T.entry.rowCaseType, found.case_type, cnr ? null : typeName);
  add(
    "number",
    filing ? T.entry.rowFiling : T.entry.rowNumber,
    filing ? found.filing_no : found.reg_no,
    cnr ? null : identity.number.trim(),
  );
  add("year", T.entry.rowYear, filing ? found.filing_year : found.reg_year, cnr ? null : identity.year.trim());
  add("cnr", T.entry.rowCnr, found.cnr, cnr ? normaliseCnr(identity.cnr) : null);
  const parties = [found.petitioner_summary, found.respondent_summary].some(Boolean)
    ? `${found.petitioner_summary ?? dash} ${T.vs} ${found.respondent_summary ?? dash}`
    : null;
  add("parties", T.entry.rowParties, parties, null);
  add("status", T.entry.rowStatus, labelFor(T.entry.statuses, found.status), null);
  return rows;
}

/** The reason of an `unavailable` lookup in words (decision 53). */
export function reasonWords(reason: string | null | undefined): string {
  return (reason && T.entry.reasons[reason]) || T.entry.reasonUnknown;
}

// ------------------------------------------------------------------------------------------------ step 3: the details

export interface AdvocateDraft {
  name: string;
  counsel_code: string;
  bar_reg_no: string;
}

export interface DetailsDraft {
  petitioners: string[];
  respondents: string[];
  ourSide: "" | "petitioner" | "respondent" | "proforma";
  filingDate: string;
  status: "pending" | "disposed";
  nextDate: string;
  nextPurpose: string;
  decisionDate: string;
  disposalNature: string;
  subject: string;
  groupId: string;
  ours: AdvocateDraft[];
  other: AdvocateDraft[];
}

export const EMPTY_DETAILS: DetailsDraft = {
  petitioners: [],
  respondents: [],
  ourSide: "",
  filingDate: "",
  status: "pending",
  nextDate: "",
  nextPurpose: "",
  decisionDate: "",
  disposalNature: "",
  subject: "",
  groupId: "",
  ours: [],
  other: [],
};

const orNull = (v: string): string | null => (v.trim() ? v.trim() : null);

function advocates(list: AdvocateDraft[]) {
  return list
    .filter((a) => a.name.trim())
    .map((a) => ({ name: a.name.trim(), counsel_code: orNull(a.counsel_code), bar_reg_no: orNull(a.bar_reg_no) }));
}

/**
 * The detail values of the save and of Edit Entry. `entryOnly` (a confirmed court record, decision 55 step 3, or a
 * case linked to the court record, decision 38): only our side, the subject and the Insights group.
 */
export function detailsValues(d: DetailsDraft, { entryOnly = false }: { entryOnly?: boolean } = {}): Partial<CaseEntryValues> {
  const own: Partial<CaseEntryValues> = {
    our_side: d.ourSide || null,
    subject: orNull(d.subject),
    insight_group_id: d.groupId || null,
  };
  if (entryOnly) return own;
  const disposed = d.status === "disposed";
  return {
    ...own,
    parties: {
      petitioners: d.petitioners.filter((n) => n.trim()).map((name) => ({ name: name.trim() })),
      respondents: d.respondents.filter((n) => n.trim()).map((name) => ({ name: name.trim() })),
    },
    filing_date: d.filingDate || null,
    status: d.status,
    next_hearing_date: disposed ? null : d.nextDate || null,
    next_purpose: disposed ? null : orNull(d.nextPurpose),
    decision_date: disposed ? d.decisionDate || null : null,
    disposal_nature: disposed ? orNull(d.disposalNature) : null,
    advocates: { ours: advocates(d.ours), other: advocates(d.other) },
  };
}

function str(v: unknown): string {
  return typeof v === "string" ? v : typeof v === "number" ? String(v) : "";
}

function names(v: unknown): string[] {
  return Array.isArray(v) ? v.map((p) => str((p as { name?: unknown })?.name)).filter(Boolean) : [];
}

function advocateDrafts(v: unknown): AdvocateDraft[] {
  return Array.isArray(v)
    ? v.map((a) => {
        const x = (a ?? {}) as Record<string, unknown>;
        return { name: str(x.name), counsel_code: str(x.counsel_code), bar_reg_no: str(x.bar_reg_no) };
      })
    : [];
}

/** An entry's stored values (`current` of `GET /cases/{ref}/entry`) as the form's drafts. */
export function draftsFromValues(values: Record<string, unknown>): { identity: Identity; details: DetailsDraft } {
  const parties = (values.parties ?? {}) as Record<string, unknown>;
  const adv = (values.advocates ?? {}) as Record<string, unknown>;
  const side = str(values.our_side);
  return {
    identity: {
      courtId: str(values.court_id),
      mode: values.cnr && !values.number ? "cnr" : "number",
      cnr: str(values.cnr),
      caseTypeId: str(values.case_type_id),
      number: str(values.number),
      year: str(values.year),
      filing: values.number_kind === "filing",
      printed: str(values.number_as_printed),
    },
    details: {
      petitioners: names(parties.petitioners),
      respondents: names(parties.respondents),
      ourSide: side === "petitioner" || side === "respondent" || side === "proforma" ? side : "",
      filingDate: str(values.filing_date),
      status: values.status === "disposed" ? "disposed" : "pending",
      nextDate: str(values.next_hearing_date),
      nextPurpose: str(values.next_purpose),
      decisionDate: str(values.decision_date),
      disposalNature: str(values.disposal_nature),
      subject: str(values.subject),
      groupId: str(values.insight_group_id),
      ours: advocateDrafts(adv.ours),
      other: advocateDrafts(adv.other),
    },
  };
}

/** Empty, null and missing read alike (an empty list, or a block of empty lists, too), so an untouched field is never
 * sent as a change. */
function normal(v: unknown): unknown {
  if (v === undefined || v === "") return null;
  if (Array.isArray(v)) return v.length === 0 ? null : v.map(normal);
  if (v && typeof v === "object") {
    const out: Record<string, unknown> = {};
    for (const k of Object.keys(v as Record<string, unknown>).sort()) out[k] = normal((v as Record<string, unknown>)[k]);
    return Object.values(out).every((x) => x === null) ? null : out;
  }
  return v;
}

/** The fields of `after` that differ from `before` (Edit Entry sends only the fields that change, decision 38). */
export function changedValues(before: Record<string, unknown>, after: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const key of Object.keys(after)) {
    if (JSON.stringify(normal(before[key])) !== JSON.stringify(normal(after[key]))) out[key] = after[key];
  }
  return out;
}

/** The plain name of an entry field (`changed` of a version). */
export function fieldName(key: string): string {
  return labelFor(T.entry.fields, key);
}

/** The case type's short name, else its whole name. */
export function typeName(t: Pick<CourtCaseType, "short_name" | "type_name"> | null | undefined): string | null {
  return t ? t.short_name || t.type_name : null;
}

/** A case type in a select: the short name with the full name when there is one. */
export function typeOption(t: CourtCaseType): { value: string; label: string } {
  const short = t.short_name || t.type_name;
  return { value: t.id, label: t.full_name && t.full_name !== short ? `${short} — ${t.full_name}` : short };
}

// ------------------------------------------------------------------------------------------------ a court record found later

/** The open link candidate of an entry (decision 39: at most one at a time). */
export function openMatch(entry: Pick<CaseEntry, "matches"> | null | undefined): CaseEntryMatch | null {
  return entry?.matches.find((m) => m.status === "open") ?? null;
}

/** The court's number of a candidate, as the court gives it. */
export function matchNumber(summary: Record<string, unknown>): string {
  const text = str(summary.case_no_text);
  if (text) return text;
  const type = str(summary.type_name);
  if (summary.reg_no && summary.reg_year) return [type, `${str(summary.reg_no)}/${str(summary.reg_year)}`].filter(Boolean).join(" ");
  if (summary.fil_no && summary.fil_year) return [type, `${str(summary.fil_no)}/${str(summary.fil_year)}`].filter(Boolean).join(" ");
  return type || dash;
}

/** The parties of a candidate, "<petitioner> vs <respondent>", or null. */
export function matchParties(summary: Record<string, unknown>): string | null {
  const pet = str(summary.pet_name);
  const res = str(summary.res_name);
  if (!pet && !res) return null;
  return `${pet || dash} ${T.vs} ${res || dash}`;
}

// ------------------------------------------------------------------------------------------------ Update After Hearing

export interface HearingDraft {
  hearingDate: string;
  whatHappened: string;
  outcome: "" | HearingUpdateBody["outcome"];
  nextDate: string;
  nextPurpose: string;
  noDate: boolean;
  noDateReason: string;
  decisionDate: string;
  disposalNature: string;
}

/** The field errors of Update After Hearing (decision 42; the API checks again). */
export function hearingProblems(d: HearingDraft): Record<string, string> {
  const out: Record<string, string> = {};
  const happened = d.whatHappened.trim().length;
  if (happened < 3 || happened > 2000) out.whatHappened = T.entry.happenedHint;
  if (!d.outcome) out.outcome = T.entry.required;
  if (d.outcome && d.outcome !== "disposed") {
    if (d.noDate) {
      if (!d.noDateReason.trim()) out.noDateReason = T.entry.required;
    } else if (!d.nextDate) {
      out.nextDate = T.entry.nextRequired;
    }
  }
  if (d.outcome === "disposed" && !d.decisionDate) out.decisionDate = T.entry.required;
  return out;
}

/** `POST /cases/{ref}/hearing-update`'s body. */
export function hearingBody(d: HearingDraft, office: string | null = null): HearingUpdateBody {
  const disposed = d.outcome === "disposed";
  return {
    hearing_date: d.hearingDate || null,
    what_happened: d.whatHappened.trim(),
    outcome: (d.outcome || "other") as HearingUpdateBody["outcome"],
    next_date: disposed || d.noDate ? null : d.nextDate || null,
    next_purpose: disposed || d.noDate ? null : orNull(d.nextPurpose),
    no_date_reason: !disposed && d.noDate ? orNull(d.noDateReason) : null,
    decision_date: disposed ? d.decisionDate || null : null,
    disposal_nature: disposed ? orNull(d.disposalNature) : null,
    office_code: office ?? undefined,
  };
}

// ------------------------------------------------------------------------------------------------ from Search

/** The High Court seat the court search asks (the principal seat; `docs/napix_integration_notes.md`). */
export const COURT_SEARCH_EST = "GAHC01";

/**
 * The Enter a Case address after a CNR, case-number or filing court search found nothing (decision 55, Search): the
 * court, the kind and the values the officer searched with, never anything else. Null for the other searches.
 */
export function enterFromSearch(body: Record<string, unknown>): string | null {
  const str = (v: unknown) => (v === null || v === undefined ? undefined : String(v));
  if (body.kind === "cnr") return `/case-entries/new${queryString({ cnr: str(body.cnr) })}`;
  if (body.kind === "case_number") {
    return `/case-entries/new${queryString({ est: COURT_SEARCH_EST, type_name: str(body.case_type), number: str(body.reg_no), year: str(body.reg_year) })}`;
  }
  if (body.kind === "filing") {
    return `/case-entries/new${queryString({ est: COURT_SEARCH_EST, type_name: str(body.case_type), number: str(body.fil_no), year: str(body.fil_year), kind: "filing" })}`;
  }
  return null;
}
