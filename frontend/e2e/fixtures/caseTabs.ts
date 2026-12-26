/**
 * The case page's search states of the browser check (design list-search, round 4): with the `case-tab-search`
 * variant, Parties holds twelve parties (the stress row first) so Search Parties and Advocates shows, and the Notes tab
 * holds twelve notes so Search Notes shows; a notes search answers nothing found, with the count before it, as the
 * API does. Reads only; every value is made up here.
 */
import type { components } from "@/lib/api/schema";

import { STRESS, synthFor } from "./synth";

type S = components["schemas"];

export const CASE_TAB_VARIANT = "case-tab-search";

function parties(): S["PartiesOut"] {
  const base = synthFor("/cases/x/parties")!.body as S["PartiesOut"];
  const first = base.parties[0]!;
  const list = Array.from({ length: 12 }, (_, i) => ({
    ...first,
    role: i < 6 ? "petitioner" : "respondent",
    party_no: (i % 6) + 1,
    name: i === 0 ? STRESS.party : `PARTY NUMBER ${i + 1}`,
    is_current: true,
  }));
  return { ...base, parties: list };
}

function notes(url: URL): S["NoteListOut"] {
  const base = synthFor("/cases/x/notes")!.body as S["NoteListOut"];
  if (url.searchParams.get("q")) return { ...base, items: [], total: 0, total_all: 12 };
  const first = base.items[0]!;
  const items = Array.from({ length: 12 }, (_, i) => ({
    ...first,
    id: `0192a3b4-0000-7000-8000-0000000007${String(i).padStart(2, "0")}`,
    seq_no: i + 1,
    ref_no: `ASLMS/EDU/NOTE/2026/0000${String(i + 1).padStart(2, "0")}`,
    body: i === 0 ? STRESS.sentence : "Seen; put up with the counsel's opinion.",
    supersedes: null,
    superseded_by: null,
  }));
  return { ...base, items, total: items.length, total_all: null };
}

/** The variant's own answers, or undefined for every other read. */
export function caseTabsAnswer(variant: string | undefined, apiPath: string, url: URL): unknown {
  if (variant !== CASE_TAB_VARIANT) return undefined;
  if (/^\/cases\/[^/]+\/parties$/.test(apiPath)) return parties();
  if (/^\/cases\/[^/]+\/notes$/.test(apiPath)) return notes(url);
  return undefined;
}
