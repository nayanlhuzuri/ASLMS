/**
 * The AI summaries in the portal, pure helpers only (design similar-and-summaries-portal, decisions 4 to 10); nothing
 * here calls the API:
 * - when a screen asks the server to write a summary (decisions 4 and 10) and when the AI Summary tab reads again
 *   (decision 4);
 * - the words of a citation button and its accessible name (decision 7);
 * - a sentence's position among all the items of a version, the `ref` of the passage route (decision 7; the server's
 *   rule, fixed by the backend unit test `test_summary_passage_ref_is_item_index_in_parts_order`);
 * - the count in the server's removal line, read only from its exact form (decision 5);
 * - the reasons an order was left out, in words (decision 5).
 */
import type { AiSummary, AiSummaryPart, AiSummaryVersion } from "./api/types";
import { labelFor } from "./displayLabels";
import { formatDate } from "./format";
import { T } from "./messages";

const S = T.summaries;

export type SummaryState = AiSummary["state"];
export type Subject = "case" | "order";

/** Decision 4: the states in which the AI Summary tab asks for the summary (the owner's "first open"). */
export const CASE_ASK: readonly SummaryState[] = ["none", "out_of_date", "refreshing", "writing"];
/** Decision 10: the order block asks only when nobody else will write it. */
export const ORDER_ASK: readonly SummaryState[] = ["none", "out_of_date"];
/** Decision 4: the tab reads again every 15 s while a summary is being written. */
export const POLL_MS = 15_000;

/** Whether the server's last request ended `failed` after the version on screen (or with no version yet). */
export function failedSinceVersion(data: Pick<AiSummary, "request" | "summary">): boolean {
  const r = data.request;
  if (!r || r.state !== "failed") return false;
  const written = data.summary?.written_at;
  if (!written) return true;
  return new Date(r.created_at).getTime() > new Date(written).getTime();
}

/**
 * Decisions 4 and 10: whether to send `POST …/summary/request` for this answer. Never with an open request, never
 * after a request that failed since the current version (so a failing subject does not use the person's hourly
 * requests), and only in the subject's own states. The screen sends it once per visit.
 */
export function shouldRequest(data: Pick<AiSummary, "state" | "request" | "summary"> | null | undefined, subject: Subject): boolean {
  if (!data) return false;
  const states = subject === "case" ? CASE_ASK : ORDER_ASK;
  if (!states.includes(data.state)) return false;
  const r = data.request;
  if (r && (r.state === "waiting" || r.state === "running")) return false;
  if (failedSinceVersion(data)) return false;
  return true;
}

/** Decision 4: 15 s while `writing` or `refreshing`, otherwise no polling. */
export function pollInterval(data: Pick<AiSummary, "state"> | null | undefined): number | false {
  return data && (data.state === "writing" || data.state === "refreshing") ? POLL_MS : false;
}

/** A citation of a version as the server stores it (`SummaryVersionOut.citations`; decision 7). */
export interface SummaryCitation {
  label: string;
  kind: "case_details" | "court_order" | string;
  order_id?: string | null;
  reading_id?: string | null;
  document_id?: string | null;
  order_date?: string | null;
  form?: string | null;
  part?: string | null;
  paragraphs?: number[] | null;
  page?: number | null;
  page_to?: number | null;
  src?: number[] | null;
  text_changed?: boolean;
}

/** The version's citations by label. */
export function citationsOf(v: Pick<AiSummaryVersion, "citations">): Map<string, SummaryCitation> {
  const out = new Map<string, SummaryCitation>();
  for (const raw of v.citations ?? []) {
    const c = raw as unknown as SummaryCitation;
    if (c && typeof c.label === "string") out.set(c.label, c);
  }
  return out;
}

/** The page a sentence cites for `label`: its own ref's page, else the citation's page. */
export function citedPage(
  item: { refs?: { label: string; page?: number | null }[] },
  c: Pick<SummaryCitation, "label" | "page">,
): number | null {
  const own = (item.refs ?? []).find((r) => r.label === c.label)?.page;
  return own ?? c.page ?? null;
}

/**
 * Decision 7: the words of a citation button. A court order of the case summary: "{date}, Page {page}"; of an order
 * summary (one order's passages): "Page {page}"; the Case Details: "Case Details".
 */
export function markerWords(
  c: SummaryCitation,
  item: { refs?: { label: string; page?: number | null }[] },
  subject: Subject,
): string {
  if (c.kind === "case_details") return S.caseDetails;
  const page = citedPage(item, c);
  const date = c.order_date ? formatDate(c.order_date) : S.dateNotKnown;
  if (subject === "order") return page ? S.pageOnly(page) : date;
  return page ? S.orderPage(date, page) : S.orderOnly(date);
}

/** Decision 7: "Source S2: 12 Mar 2026, Page 3", ", Text Has Changed" when the order's text changed since. */
export function markerAria(c: SummaryCitation, words: string): string {
  return S.markerAria(c.label, words, !!c.text_changed && c.kind === "court_order");
}

/**
 * Decision 7: the sentence's position among all the items of the version, in the order the API lists `parts` and
 * their `items` (0-based): the `ref` of `…/sources/{label}/passage`.
 */
export function itemIndex(parts: readonly Pick<AiSummaryPart, "items">[], part: number, item: number): number {
  let n = 0;
  for (let i = 0; i < part && i < parts.length; i += 1) n += parts[i]!.items.length;
  return n + item;
}

/** The server's removal line of a summary (`cited_writing.REMOVED_LINE`), exactly. */
const REMOVED =
  /^\[Removed by ASLMS: (\d+) sentences? whose quotes, dates, numbers, case numbers, names or outcomes were not found in the orders they cite\.\]$/;

/** Decision 5: the count in the server's removal line, read only from its exact form; null for anything else. */
export function removedCount(line: string | null | undefined): number | null {
  if (!line) return null;
  const m = REMOVED.exec(line.trim());
  return m ? Number(m[1]) : null;
}

/** Decision 5: an order left out, in words; an unknown reason through the Title Case helper, never as a raw code. */
export function leftOutReason(reason: string | null | undefined): string {
  return labelFor(S.leftOut, reason ?? "");
}

/** The date of an order left out, or "Date Not Known". */
export function leftOutDate(date: string | null | undefined): string {
  return date ? formatDate(date) : S.dateNotKnown;
}

/** Decision 8: the sentences removed from a version, from the history's `checks.removed`; 0 when none is counted. */
export function removedTotal(checks: Record<string, unknown> | null | undefined): number {
  const removed = checks?.removed;
  if (!removed || typeof removed !== "object") return 0;
  return Object.values(removed as Record<string, unknown>).reduce<number>((a, b) => a + (Number(b) || 0), 0);
}

/** Decision 21: the summary writer's badge against the snapshot's time (ok under 2 minutes, warn under 10, else down). */
export function writerTone(heartbeat: string | null | undefined, asOf: string | null | undefined): "success" | "warning" | "danger" | null {
  if (!heartbeat) return null;
  const age = writerAge(heartbeat, asOf);
  if (age < 120) return "success";
  if (age < 600) return "warning";
  return "danger";
}

/** Seconds from the heartbeat to the snapshot's `as_of` (now when it is missing), never below 0. */
export function writerAge(heartbeat: string, asOf: string | null | undefined): number {
  const at = asOf ? new Date(asOf).getTime() : Date.now();
  return Math.max(0, (at - new Date(heartbeat).getTime()) / 1000);
}
