/**
 * Pure helpers of the System health screen (design api-health-checker, decision 15): the court cards' combined 24 h
 * answered rate, the typical response, the status tones, the seconds until the next test is allowed and the plain
 * reason a "Test now" button is disabled. Every figure comes from the API; nothing here decides a status.
 */
import type { ApiCard, HealthStatus, NapixToken, ServiceCheck, SystemHealth } from "./api/types";
import { labelFor } from "./displayLabels";
import { T } from "./messages";

export type Tone = "success" | "warning" | "danger" | undefined;

export function toneOf(status: HealthStatus | string | null | undefined): Tone {
  if (status === "ok") return "success";
  if (status === "warn") return "warning";
  if (status === "down") return "danger";
  return undefined;
}

/** `98 %`, or `—` without a rate. */
export function percent(rate: number | null | undefined): string {
  return typeof rate === "number" ? `${Math.round(rate * 100)} %` : "—";
}

export function cardsOf(data: SystemHealth | undefined): ApiCard[] {
  return data ? data.groups.flatMap((g) => g.cards) : [];
}

/** The 11 District Court cards (design system-health-tabs, decision 13). */
export function dcCardsOf(data: SystemHealth | undefined): ApiCard[] {
  return data ? (data.dc_groups ?? []).flatMap((g) => g.cards) : [];
}

/** The court cards' 24 h calls and answered, summed. */
export function courtTotals(cards: ApiCard[]): { calls: number; answered: number; rate: number | null } {
  const calls = cards.reduce((n, c) => n + c.h24.calls, 0);
  const answered = cards.reduce((n, c) => n + c.h24.answered, 0);
  return { calls, answered, rate: calls ? answered / calls : null };
}

/** The median of the cards' 24 h medians (cards with calls only); null when no card has one. */
export function typicalMs(cards: ApiCard[]): number | null {
  const values = cards.map((c) => c.h24.p50_ms).filter((v): v is number => typeof v === "number").sort((a, b) => a - b);
  if (values.length === 0) return null;
  const mid = Math.floor(values.length / 2);
  return values.length % 2 ? values[mid]! : Math.round((values[mid - 1]! + values[mid]!) / 2);
}

/** Whole seconds until `at` (0 when past or missing). */
export function secondsUntil(at: string | null | undefined, now: number = Date.now()): number {
  if (!at) return 0;
  const ms = new Date(at).getTime() - now;
  return ms > 0 ? Math.ceil(ms / 1000) : 0;
}

/** Why "Test now" is disabled on a card (null: it may be pressed): the switch, then the wait for the next allowed
 * test (counted down here; once past, the server checks again), then the server's reason (no sample held). */
export function testBlock(card: ApiCard, napixEnabled: boolean, now: number = Date.now()): string | null {
  return sendBlock(card.test, napixEnabled, now);
}

/** The same rule for the console's Send state (design system-health-inspector, decision 8). */
export function sendBlock(state: SendState, napixEnabled: boolean, now: number = Date.now()): string | null {
  if (!napixEnabled) return state.reason ?? T.system.switchedOff;
  if (state.next_allowed_at) {
    const wait = secondsUntil(state.next_allowed_at, now);
    return wait > 0 ? T.system.nextIn(wait) : null;
  }
  return state.available ? null : (state.reason ?? null);
}

export interface SendState {
  available: boolean;
  reason?: string | null;
  next_allowed_at?: string | null;
}

/** The signature check in words: verified, a mismatch (expected for PDFs, and for every District Court answer, design
 * system-health-tabs, decision 14) or not sent. */
export function signatureWord(verified: boolean | null | undefined, family: string = "hc"): string {
  const words = T.system.console.signatureWords;
  if (verified === true) return words.verified!;
  if (verified === false) return family === "dc" ? words.dcMismatch! : words.mismatch!;
  return words.none!;
}

/** The family a console key belongs to: `dc_…` keys are the District Court's. */
export function familyOfKey(key: string): "hc" | "dc" {
  return key.startsWith("dc_") ? "dc" : "hc";
}

/** The line under Send (decision 14d): a District Court key and the Connection Check (`overview`, which the gateway
 * counts in the District Court window) spend the District Court allowance; every other key the High Court's. */
export function allowanceLine(key: string): string {
  return familyOfKey(key) === "dc" || key === "overview" ? T.system.allowance.dc : T.system.allowance.hc;
}

// ------------------------------------------------------------------------------------------------ tab marks and lines
// design system-health-tabs, decisions 4 and 9: drawn from the statuses the server gives; the portal decides none

export interface Mark {
  tone: "warning" | "danger";
  label: string;
}

/** The attention mark of a set of statuses: danger when one is `down`, warning when one is `warn`, else none
 * (`unknown` never marks). */
export function markOf(statuses: Iterable<string | null | undefined>): Mark | null {
  let warn = false;
  for (const status of statuses) {
    if (status === "down") return { tone: "danger", label: T.system.mark.danger };
    if (status === "warn") warn = true;
  }
  return warn ? { tone: "warning", label: T.system.mark.warning } : null;
}

export const MAIL_LATE_MS = 30 * 60 * 1000;

/** Whether the oldest queued e-mail has waited over 30 minutes (the MailFailing alert's number). */
export function mailLate(oldestQueuedAt: string | null | undefined, now: number = Date.now()): boolean {
  return !!oldestQueuedAt && now - new Date(oldestQueuedAt).getTime() > MAIL_LATE_MS;
}

const STATUS_ORDER = ["down", "warn", "ok", "unknown"] as const;

/** A court tab's line: "All 17 Working", or the counts by status worst first ("1 Failing, 2 Unsteady, 14 Working"). */
export function courtCountsLine(cards: Pick<ApiCard, "status">[]): string {
  if (cards.length > 0 && cards.every((c) => c.status === "ok")) return T.system.lines.allWorking(cards.length);
  return STATUS_ORDER.map((st) => [st, cards.filter((c) => c.status === st).length] as const)
    .filter(([, n]) => n > 0)
    .map(([st, n]) => T.system.lines.count(n, labelFor(T.system.status, st)))
    .join(", ");
}

export interface TabLine {
  key: "high-court" | "district-court" | "services" | "calls";
  text: string;
  mark: Mark | null;
}

/** What Needs Attention (decision 9): one line per other tab, each with that tab's mark. The services' line is left out
 * while they load; `calls` is given only when the Court Calls tab is shown. */
export function tabLines({
  data,
  services,
  token,
  calls,
}: {
  data: SystemHealth;
  services?: Pick<ServiceCheck, "key" | "label" | "status">[] | null;
  token?: Pick<NapixToken, "status"> | null;
  calls?: { mailLate: boolean } | null;
}): TabLine[] {
  const hc = cardsOf(data);
  const dc = dcCardsOf(data);
  const tokenBad = token?.status === "warn" || token?.status === "down";
  const lines: TabLine[] = [
    {
      key: "high-court",
      text: [courtCountsLine(hc), tokenBad ? T.system.lines.token : ""].filter(Boolean).join(" · "),
      mark: markOf([...hc.map((c) => c.status), token?.status]),
    },
    dc.some((c) => c.d7.calls > 0)
      ? { key: "district-court", text: courtCountsLine(dc), mark: markOf(dc.map((c) => c.status)) }
      : { key: "district-court", text: T.system.lines.dcNone, mark: null },
  ];
  if (services) lines.push({ key: "services", text: servicesLine(services), mark: markOf(services.map((x) => x.status)) });
  if (calls) {
    lines.push({
      key: "calls",
      text: calls.mailLate ? T.system.lines.mailLate : T.system.lines.callsOk,
      mark: calls.mailLate ? { tone: "warning", label: T.system.mark.warning } : null,
    });
  }
  return lines;
}

/** The services' line: "All 13 Working", or the checks not working then unsteady, up to three, then "and n More";
 * with only unknown checks left, "n of m Working". */
export function servicesLine(checks: Pick<ServiceCheck, "key" | "label" | "status">[]): string {
  if (checks.length > 0 && checks.every((c) => c.status === "ok")) return T.system.lines.allWorking(checks.length);
  const bad = [...checks.filter((c) => c.status === "down"), ...checks.filter((c) => c.status === "warn")];
  if (bad.length === 0) return T.system.lines.someWorking(checks.filter((c) => c.status === "ok").length, checks.length);
  const names = bad.slice(0, 3).map((c) => T.system.labels[c.key] ?? c.label);
  return bad.length > 3 ? `${names.join(", ")} ${T.system.lines.andMore(bad.length - 3)}` : names.join(", ");
}

/** The services' open group (decision 17): the address's when it names a group, else the first marked danger, else
 * the first marked warning, else the first. */
export function groupDefault(groups: { key: string; status: string }[], fromAddress?: string | null): string | null {
  if (fromAddress && groups.some((g) => g.key === fromAddress)) return fromAddress;
  return (groups.find((g) => g.status === "down") ?? groups.find((g) => g.status === "warn") ?? groups[0])?.key ?? null;
}

/** The Access token card's one line (decision 10): held with its minutes left, renewing, none held, no store. */
export function tokenLine(token: NapixToken): string {
  if (!token.napix_enabled && !token.held) return T.system.token.off;
  if (!token.shared_store && !token.held) return T.system.token.noStore;
  if (token.held && token.renewing_soon) return T.system.token.renewing;
  if (token.held) return T.system.token.heldShort(Math.max(0, Math.round((token.ttl_seconds ?? 0) / 60)));
  return T.system.token.none;
}

/** The worst of the court cards in the overall ring's tone: a court card counts at most as `warn`. */
export function ringTone(rate: number | null): "ok" | "warn" | "down" | "unknown" {
  if (rate === null) return "unknown";
  if (rate >= 0.9) return "ok";
  return rate >= 0.5 ? "warn" : "down";
}
