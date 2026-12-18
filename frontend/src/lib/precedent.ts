/**
 * Precedent notes in the portal, pure helpers only (design precedent-notes-portal, decisions 6 to 17); nothing here
 * calls the API:
 * - the states in words and which are in progress (decisions 8 and 9), and the poll rules of the list card (15 s) and
 *   the note page (5 s);
 * - the `[k]` markers of an entry's fields, a citation only when the note's `citations` hold that `k` for the entry
 *   (decision 13), with the button's words and accessible name;
 * - the count line's parts from the groups and the orders left out (decision 10);
 * - the server's removal line cut off each field, exact form only (decision 12);
 * - the copy text Copy to Note fills (decision 17);
 * - the stop reason, the failure and the newer version's progress in words (decisions 9 and 10).
 */
import type { PrecedentCitation, PrecedentEntry, PrecedentNoteItem, PrecedentNoteView, PrecedentVersion, PrecedentVersionBrief } from "./api/types";
import { labelFor } from "./displayLabels";
import { formatDateTime } from "./format";
import { PRECEDENT_ERRORS, T, type ErrorTexts } from "./messages";

const P = T.precedent;

/** The states of a version; the first three are in progress. */
export const IN_PROGRESS: readonly string[] = ["queued", "searching", "writing"];
export const ENDED: readonly string[] = ["written", "no_match", "failed"];
/** Decision 8: the list card reads again every 15 s while a note of its first page is in progress. */
export const LIST_POLL_MS = 15_000;
/** Decision 9: the note page reads again every 5 s while the version shown (or a newer one) is in progress. */
export const NOTE_POLL_MS = 5_000;

export function inProgress(state: string | null | undefined): boolean {
  return !!state && IN_PROGRESS.includes(state);
}

export function ended(state: string | null | undefined): boolean {
  return !!state && ENDED.includes(state);
}

/** Decision 8's short words of a state; an unknown state through the Title Case helper, never the raw code. */
export function stateWords(state: string | null | undefined): string {
  return labelFor(P.states, state ?? "");
}

/** Decision 8: 15 s while any item of the first page is in progress, else no polling. */
export function listPollInterval(items: readonly Pick<PrecedentNoteItem, "state">[] | null | undefined): number | false {
  return (items ?? []).some((i) => inProgress(i.state)) ? LIST_POLL_MS : false;
}

/** Decision 9: 5 s while the version shown is in progress, else no polling. */
export function notePollInterval(view: Pick<PrecedentNoteView, "version"> | null | undefined): number | false {
  return view && inProgress(view.version.state) ? NOTE_POLL_MS : false;
}

/** Decision 9: the newest version when it is in progress and is not the one shown (Write Again on a written note). */
export function newerInProgress(view: Pick<PrecedentNoteView, "version" | "versions">): PrecedentVersionBrief | null {
  const newest = view.versions[0];
  if (!newest || !inProgress(newest.state) || newest.version === view.version.version) return null;
  return newest;
}

/** Decision 16: whether any version of the note is in progress. */
export function anyInProgress(view: Pick<PrecedentNoteView, "version" | "versions">): boolean {
  return inProgress(view.version.state) || view.versions.some((v) => inProgress(v.state));
}

/** Decision 9: a newer version's progress in words ("reading 4 of 12 orders"). */
export function progressWords(v: Pick<PrecedentVersion, "state" | "position" | "progress">): string {
  if (v.state === "queued") return P.newerWaiting(v.position);
  if (v.state === "searching" || !v.progress.planned) return P.newerSearching;
  return P.newerReading(v.progress.done, v.progress.planned);
}

/** Decision 9: why a version failed, from `error_family`; an unknown family reads as the general sentence. */
export function failedWords(family: string | null | undefined): string {
  return `${P.failed[family ?? ""] ?? P.failedOther} ${P.failedEnd}`;
}

/** Decision 10: why a version stopped early; an unknown reason reads as the general words. */
export function stopWords(reason: string | null | undefined): string {
  return P.stopReasons[reason ?? ""] ?? P.stopReasonOther;
}

/** Decision 6: the refusals in words, `precedent_limit` naming `resets_at` in the portal's date format. */
export const PRECEDENT_REFUSALS: ErrorTexts = {
  ...PRECEDENT_ERRORS,
  precedent_limit: (x) =>
    typeof x.resets_at === "string" && x.resets_at ? P.limitAgain(formatDateTime(x.resets_at)) : P.limitNotice,
};

// ------------------------------------------------------------------------------------------------ the entries

/** Every entry of the note in the server's order (years, then outcomes, then the entries). */
export function entriesOf(view: Pick<PrecedentNoteView, "groups">): PrecedentEntry[] {
  return view.groups.flatMap((g) => g.outcomes.flatMap((o) => o.entries));
}

/** Decision 11: a year's anchor (`#year-2025`, `#year-unknown`). */
export function yearAnchor(year: number | null | undefined): string {
  return year === null || year === undefined ? "year-unknown" : `year-${year}`;
}

/** Decision 11: the contents line's items, a year (or "Date Not Known") with its entry count. */
export function contents(view: Pick<PrecedentNoteView, "groups">): { anchor: string; label: string; count: number }[] {
  return view.groups.map((g) => ({
    anchor: yearAnchor(g.year),
    label: g.year === null || g.year === undefined ? P.dateNotKnown : String(g.year),
    count: g.outcomes.reduce((n, o) => n + o.entries.length, 0),
  }));
}

export interface CountParts {
  read: number;
  written: number;
  not_relevant: number;
  withheld: number;
  failed: number;
  stale: number;
}

/** Decision 10: the entries by state, from the groups (written, withheld) and the orders left out (the rest). */
export function countParts(view: Pick<PrecedentNoteView, "groups" | "left_out">): CountParts {
  const out: CountParts = { read: 0, written: 0, not_relevant: 0, withheld: 0, failed: 0, stale: 0 };
  for (const e of entriesOf(view)) {
    if (e.state === "written" || e.state === "withheld") out[e.state] += 1;
  }
  for (const x of view.left_out) {
    if (x.state === "not_relevant" || x.state === "failed" || x.state === "stale") out[x.state] += 1;
  }
  out.read = out.written + out.not_relevant + out.withheld + out.failed + out.stale;
  return out;
}

/** Decision 10: "{n} Orders Read: {w} written up, …, {s} changed since the search." with only the parts above 0; null
 * when nothing was read. */
export function countLine(parts: CountParts): string | null {
  if (parts.read === 0) return null;
  const keys = ["written", "not_relevant", "withheld", "failed", "stale"] as const;
  const words = keys.filter((k) => parts[k] > 0).map((k) => P.countParts[k](parts[k]));
  return `${P.countRead(parts.read)}: ${words.join(", ")}.`;
}

// ------------------------------------------------------------------------------------------------ the markers

export interface MarkerSegment {
  text: string;
  citation?: PrecedentCitation;
}

const MARKER = /\[(\d+)\]/g;

/**
 * Decision 13: an entry's field cut at `[k]`; a match is a citation only when the note's `citations` hold that `k` with
 * this entry's `seq`, so a bracketed number quoted from the order (a footnote "[12]") stays plain text.
 */
export function noteMarkers(text: string, seq: number, citations: readonly PrecedentCitation[]): MarkerSegment[] {
  const byK = new Map(citations.filter((c) => c.seq === seq).map((c) => [c.k, c]));
  const out: MarkerSegment[] = [];
  let last = 0;
  for (const m of text.matchAll(MARKER)) {
    const c = byK.get(Number(m[1]));
    if (!c) continue;
    if (m.index! > last) out.push({ text: text.slice(last, m.index) });
    out.push({ text: m[0], citation: c });
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push({ text: text.slice(last) });
  return out;
}

/** Decision 13: a citation button's words, "Page n" or "Pages n to m". */
export function markerWords(c: Pick<PrecedentCitation, "page" | "page_to">): string {
  if (!c.page) return P.markerSource;
  if (c.page_to && c.page_to !== c.page) return P.markerPages(c.page, c.page_to);
  return P.markerPage(c.page);
}

/** Decision 13: "Source {k}: {case_no}, Page {page}", with ", Text Has Changed" when the order's text has changed. */
export function markerAria(c: Pick<PrecedentCitation, "k" | "case_no" | "page" | "page_to" | "text_changed">): string {
  return P.markerAria(c.k, c.case_no ?? P.caseNotKnown, markerWords(c), !!c.text_changed);
}

// ------------------------------------------------------------------------------------------------ the removal line

/** Row 251's removal line (`answer_check_rules.REMOVED_NOTE`), the field's last line exactly. */
const REMOVED_LINE =
  /\n?(\[Removed by ASLMS: (\d+) sentences? whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records they cite\.\])$/;

export type EntryField = "holding" | "reasoning" | "directions";
export const ENTRY_FIELDS: readonly EntryField[] = ["holding", "reasoning", "directions"];

export interface EntryText {
  /** each kept field's text without the removal line */
  fields: Record<EntryField, string | null>;
  /** each field's removal line as the server wrote it */
  removed: { field: EntryField; line: string; count: number }[];
  /** the sentences removed across the entry */
  total: number;
}

/** Decision 12: the server's removal line cut off each field's text (exact form only; look-alike text stays). */
export function entryText(e: Pick<PrecedentEntry, EntryField>): EntryText {
  const fields = { holding: null, reasoning: null, directions: null } as Record<EntryField, string | null>;
  const removed: EntryText["removed"] = [];
  for (const f of ENTRY_FIELDS) {
    const text = e[f] ?? null;
    if (!text) {
      fields[f] = text;
      continue;
    }
    const m = REMOVED_LINE.exec(text);
    if (!m) {
      fields[f] = text;
      continue;
    }
    fields[f] = text.slice(0, m.index);
    removed.push({ field: f, line: m[1]!, count: Number(m[2]) });
  }
  return { fields, removed, total: removed.reduce((n, r) => n + r.count, 0) };
}

// ------------------------------------------------------------------------------------------------ Copy to Note

export interface CopyChoice {
  text: string;
  /** null for the full copy; the brief copy's warning otherwise */
  warning: string | null;
}

/**
 * Decision 17: `copy_text` within the note limit; otherwise `copy_text_brief` with its warning, and the second warning
 * when the brief copy is longer too. The no-break spaces become ordinary spaces, as the Assistant's `noteText` does.
 */
export function copyChoice(view: Pick<PrecedentNoteView, "copy_text" | "copy_text_brief">, max: number): CopyChoice {
  const plain = (t: string) => t.replace(/ /g, " ");
  const full = plain(view.copy_text);
  if (full.trim().length <= max) return { text: full, warning: null };
  const brief = plain(view.copy_text_brief);
  if (brief.trim().length <= max) return { text: brief, warning: P.briefWarning };
  return { text: brief, warning: P.briefTooLongWarning };
}
