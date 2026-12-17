/**
 * The case numbers of chosen cases, kept in the browser tab only (design similar-and-summaries-portal, decision 20):
 * `sessionStorage["aslms:chosen-cases"]` maps a case id to its court-public `{case_no, year}`, at most 200 entries,
 * the oldest dropped. Written when an officer asks about Similar Cases or about the cases Find Cases Like This found,
 * read by the "{n} Chosen Cases" chips. Nothing else is stored and nothing leaves the browser; a missing or broken
 * store reads as empty, and the chips then say "{n} Chosen Cases" without a list.
 */
export const CHOSEN_KEY = "aslms:chosen-cases";
export const CHOSEN_MAX = 200;
/** The server's cap on the `cases` filter (`AssistantFiltersIn.cases`). */
export const CASES_MAX = 10;

export interface ChosenCase {
  case_no: string | null;
  year: number | null;
}

type Store = Record<string, ChosenCase>;

function storage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
}

/** The store as kept, oldest first; empty when missing, unreadable or not the expected shape. */
export function readChosen(): Store {
  const s = storage();
  if (!s) return {};
  try {
    const raw = s.getItem(CHOSEN_KEY);
    if (!raw) return {};
    const parsed: unknown = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return {};
    const out: Store = {};
    for (const [id, v] of Object.entries(parsed as Record<string, unknown>)) {
      if (!v || typeof v !== "object") continue;
      const o = v as Record<string, unknown>;
      out[id] = {
        case_no: typeof o.case_no === "string" ? o.case_no : null,
        year: typeof o.year === "number" ? o.year : null,
      };
    }
    return out;
  } catch {
    return {};
  }
}

/** Adds cases (court-public numbers only), newest last; the oldest are dropped beyond 200 entries. */
export function rememberChosen(cases: readonly { case_id: string; case_no?: string | null; year?: number | null }[]): void {
  const s = storage();
  if (!s) return;
  const store = readChosen();
  for (const c of cases) {
    delete store[c.case_id];
    store[c.case_id] = { case_no: c.case_no ?? null, year: c.year ?? null };
  }
  const ids = Object.keys(store);
  const keep = ids.slice(Math.max(0, ids.length - CHOSEN_MAX));
  const out: Store = {};
  for (const id of keep) out[id] = store[id]!;
  try {
    s.setItem(CHOSEN_KEY, JSON.stringify(out));
  } catch {
    // a full or blocked store: the chips show the count alone
  }
}

/** The numbers the store holds for these ids, in their order ("WP(C)/12/2025"); null when it holds none of them. */
export function chosenNumbers(ids: readonly string[]): string[] | null {
  const store = readChosen();
  const out: string[] = [];
  for (const id of ids) {
    const c = store[id];
    if (c?.case_no) out.push(c.case_no);
    else if (c?.year) out.push(String(c.year));
  }
  return out.length ? out : null;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Decision 19: the `cases` of the address: UUIDs only, each once, the first 10. */
export function readCaseIds(raw: string | null | undefined): string[] {
  const out: string[] = [];
  for (const part of (raw ?? "").split(",")) {
    const id = part.trim().toLowerCase();
    if (!UUID.test(id) || out.includes(id)) continue;
    out.push(id);
    if (out.length >= CASES_MAX) break;
  }
  return out;
}

/** The address of All Court Orders asking about these cases (decision 14): the first 10, in order. */
export function chosenCasesHref(ids: readonly string[]): string {
  const q = new URLSearchParams({ tab: "court-orders", cases: ids.slice(0, CASES_MAX).join(",") });
  return `/assistant?${q.toString()}`;
}
