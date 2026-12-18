/**
 * The precedent note states of the browser check (design precedent-notes-portal, decision 22): the answers a state's
 * `variant` gives, typed against the generated schema. Every read of a precedent note and of a cited passage answers
 * here, with or without a variant (the written note by default), so no state sees a synthetic note in an unknown
 * state. The two `POST`s these screens send are never sent by a state (the dialogs are opened, not submitted), so they
 * stay findings like any other write.
 *
 * - `precedent-list`: All Court Orders with the Precedent Notes card (five notes in five states, one stopped early,
 *   Show More) and the research tools row;
 * - `precedent-write`, `precedent-busy`, `precedent-unavailable`: the Write a Precedent Note dialog with the limits,
 *   with a note of the reader's in progress, and the model not ready;
 * - `precedent-queued`, `precedent-writing`, `precedent-cut-short`, `precedent-no-match`, `precedent-failed`,
 *   `precedent-older` and `precedent-not-yours`: the note page's states (the default is the written note);
 * - `precedent-copy` and `precedent-copy-brief`: Copy to Note with the cases found, and the note dialog with the brief
 *   copy;
 * - `precedent-on` and `precedent-off`: the Precedent Notes section of Data Collection → Overview.
 */
import type { components } from "@/lib/api/schema";

import type { Answer } from "./index";
import { SAMPLE, STRESS, synthFor } from "./synth";

type S = components["schemas"];

export const PRECEDENT_VARIANTS = [
  "precedent-list",
  "precedent-write",
  "precedent-busy",
  "precedent-unavailable",
  "precedent-queued",
  "precedent-writing",
  "precedent-cut-short",
  "precedent-no-match",
  "precedent-failed",
  "precedent-older",
  "precedent-not-yours",
  "precedent-copy",
  "precedent-copy-brief",
  "precedent-on",
  "precedent-off",
] as const;

export const PRECEDENT = {
  note: "0192a3b4-0000-7000-8000-000000000p01",
  version: "0192a3b4-0000-7000-8000-000000000pv2",
  olderVersion: "0192a3b4-0000-7000-8000-000000000pv1",
};

const ISSUE =
  "Regularisation of contractual teachers engaged under a State scheme after ten years of continuous service, and whether the State may refuse it for want of sanctioned posts";
const LABEL = "AI Precedent Note: Check Against the Orders";
const REMOVED =
  "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the records they cite.]";
const DOC = "0192a3b4-0000-7000-8000-0000000005d1";
const FILTERS = { forms: ["judgment", "final"], outcomes: ["allowed", "dismissed"], from: "2024-01-01" };

function status(variant: string): S["AssistantStatusOut"] {
  const precedent: S["AssistantPrecedentStateOut"] = {
    state: variant === "precedent-unavailable" ? "unavailable" : "ready",
    cases_max: 12,
    queue: variant === "precedent-write" ? 3 : 0,
    mine: { in_progress: variant === "precedent-busy", left_today: 4 },
  };
  return {
    ...(synthFor("/assistant/status")!.body as S["AssistantStatusOut"]),
    mode: "ollama",
    state: "ready",
    banner: null,
    internal_records: "switch",
    engine: { kind: "ollama", model: "qwen3.5:4b", readiness: variant === "precedent-unavailable" ? "unavailable" : "ready", reason: null },
    scopes: ["case", "my_cases", "research", "my_work"],
    work_questions: [],
    limits: { questions_per_hour: 30, used_last_hour: 4, question_max_chars: 2000, messages_per_conversation: 200 },
    research: { state: "ready", coverage: 0.9998 },
    similar: { state: "ready" },
    precedent,
  };
}

function listItem(n: number, extra: Partial<S["PrecedentNoteItemOut"]>): S["PrecedentNoteItemOut"] {
  return {
    id: `0192a3b4-0000-7000-8000-000000000p0${n}`,
    issue: n === 1 ? ISSUE : `Seniority of teachers regularised under the scheme, note ${n}`,
    filters: FILTERS,
    cases: 12,
    last_version: 1,
    state: "written",
    cut_short: false,
    entries_written: 9,
    written_at: "2026-12-15T10:00:00Z",
    last_activity_at: "2026-12-15T10:00:00Z",
    ...extra,
  };
}

function list(): S["PrecedentNoteListOut"] {
  return {
    items: [
      listItem(1, { state: "queued", written_at: null, entries_written: 0, last_activity_at: "2026-12-15T10:02:00Z" }),
      listItem(2, { state: "writing", written_at: null, entries_written: 4, last_activity_at: "2026-12-15T10:01:00Z" }),
      listItem(3, { last_version: 2 }),
      listItem(4, { cut_short: true, entries_written: 6 }),
      listItem(5, { state: "no_match", entries_written: 0 }),
      listItem(6, { state: "failed", written_at: null, entries_written: 0 }),
    ],
    next_cursor: "cursor-2",
  };
}

// --- the written note: two years, four outcome groups, ten entries ---

interface Spec {
  year: number;
  outcome: string;
  label: string;
  form: "judgment" | "final";
}

const SPECS: Spec[] = [
  ...Array.from({ length: 4 }, () => ({ year: 2025, outcome: "allowed", label: "Allowed", form: "judgment" as const })),
  ...Array.from({ length: 2 }, () => ({ year: 2025, outcome: "dismissed", label: "Dismissed", form: "final" as const })),
  ...Array.from({ length: 2 }, () => ({ year: 2024, outcome: "allowed", label: "Allowed", form: "final" as const })),
  ...Array.from({ length: 2 }, () => ({ year: 2024, outcome: "disposed", label: "Disposed Of", form: "judgment" as const })),
];

function orderId(seq: number): string {
  return seq === 1 ? SAMPLE.orderId : `0192a3b4-0000-7000-8000-0000000p0o${String(seq).padStart(2, "0")}`;
}

function caseNo(seq: number): string {
  return seq === 1 ? STRESS.caseNo : `WP(C)/${4200 + seq}/${SPECS[seq - 1]?.year ?? 2025}`;
}

function entry(seq: number, spec: Spec): S["PrecedentEntryOut"] {
  const date = `${spec.year}-${String((seq % 9) + 1).padStart(2, "0")}-1${seq % 9}`;
  const base: S["PrecedentEntryOut"] = {
    seq,
    state: "written",
    heading: caseNo(seq),
    case: {
      id: `0192a3b4-0000-7000-8000-0000000p0c${String(seq).padStart(2, "0")}`,
      // the first case is the reader's own (Open the Case); the others are court record only
      ref_no: seq === 1 ? SAMPLE.caseRef : null,
      case_no: caseNo(seq),
      case_type: "WP(C)",
    },
    order: {
      id: orderId(seq),
      date,
      form: spec.form,
      judge: seq % 2 ? "Hon'ble Mr. Justice Kalyan Rai Surana" : null,
      outcome: spec.outcome,
      outcome_label: spec.label,
      against_state: spec.outcome === "allowed",
    },
    same_order: seq === 1 ? { count: 14, case_nos: ["WP(C)/12346/2025", "WP(C)/12347/2025", "WP(C)/12348/2025"] } : { count: 0, case_nos: [] },
    holding: `The petitioners engaged on contract under the scheme are entitled to be considered for regularisation against the posts that fall vacant [1].`,
    reasoning: `They served without a break for more than ten years and the State did not show that their engagement was irregular. ${STRESS.sentence} [2].`,
    directions: "The State is to consider their cases within three months [3].",
    fields_withheld: [],
    withheld_line: null,
    left_out_line: null,
    directions_line: null,
    text_changed: false,
    rule_facts: {
      outcome_text: `The writ petition is ${spec.label.toLowerCase()}.`,
      outcome_page: 7,
      directions: spec.outcome === "allowed" ? [{ text: "The respondents shall consider the case of the petitioners within three months.", page: 7 }] : [],
    },
  };
  if (seq === 1) return { ...base, holding: `${base.holding}\n${REMOVED}` };
  if (seq === 2) {
    // a field left out, and the directions read by rule only
    return {
      ...base,
      directions: null,
      fields_withheld: ["directions"],
      left_out_line: "Left out by ASLMS: not supported by the order's text.",
      directions_line: "The model wrote no directions; the directions read by rule are listed below.",
    };
  }
  if (seq === 3) return { ...base, text_changed: true };
  if (seq === 5) {
    return {
      ...base,
      state: "withheld",
      holding: null,
      reasoning: null,
      directions: null,
      withheld_line: "No statement supported by the order was written. Open the order to read it.",
    };
  }
  return base;
}

/** The markers in an entry's fields are the note-wide `k` of its citations: `[n]` of the entry becomes `[k]`. */
function numbered(): S["PrecedentEntryOut"][] {
  let k = 0;
  return SPECS.map((spec, i) => {
    const e = entry(i + 1, spec);
    if (e.state !== "written") return e;
    const first = k;
    k += e.directions ? 3 : 2;
    const renumber = (t: string | null | undefined) => (t ? t.replace(/\[(\d)\]/g, (_m, n: string) => `[${first + Number(n)}]`) : t);
    return { ...e, holding: renumber(e.holding), reasoning: renumber(e.reasoning), directions: renumber(e.directions) };
  });
}

const ENTRIES = numbered();

function groups(): S["PrecedentYearGroupOut"][] {
  const years = [2025, 2024];
  return years.map((year) => {
    const outcomes: S["PrecedentYearGroupOut"]["outcomes"] = [];
    for (const e of ENTRIES) {
      const spec = SPECS[e.seq - 1]!;
      if (spec.year !== year) continue;
      let group = outcomes.find((o) => o.outcome === spec.outcome);
      if (!group) {
        group = { outcome: spec.outcome, label: spec.label, entries: [] };
        outcomes.push(group);
      }
      group.entries.push(e);
    }
    return { year, outcomes };
  });
}

function citations(): S["PrecedentCitationOut"][] {
  const out: S["PrecedentCitationOut"][] = [];
  let k = 0;
  for (const e of ENTRIES) {
    if (e.state !== "written") continue;
    const ns = e.directions ? [1, 2, 3] : [1, 2];
    for (const n of ns) {
      k += 1;
      out.push({
        k,
        seq: e.seq,
        n,
        order_id: e.order.id,
        document_id: DOC,
        case_no: e.case.case_no,
        order_date: e.order.date,
        form: e.order.form,
        page: n + 2,
        page_to: n === 2 ? n + 3 : null,
        src: [120, 360],
        quotes: [],
        text_changed: e.text_changed,
      });
    }
  }
  return out;
}

function leftOut(): S["PrecedentLeftOutOut"][] {
  return [
    {
      seq: 11,
      state: "not_relevant",
      case_no: "WP(C)/4311/2024",
      order_id: "0192a3b4-0000-7000-8000-0000000p0o11",
      order_date: "2024-11-04",
      form: "judgment",
      reason: "The order was read and found not to decide this issue (the model's reading).",
    },
    {
      seq: 12,
      state: "failed",
      case_no: null,
      order_id: "0192a3b4-0000-7000-8000-0000000p0o12",
      order_date: null,
      form: "final",
      reason: "The order could not be written up.",
    },
    {
      seq: 13,
      state: "stale",
      case_no: "WA/88/2025",
      order_id: "0192a3b4-0000-7000-8000-0000000p0o13",
      order_date: "2025-08-21",
      form: "final",
      reason: "The order's text changed after the search.",
    },
  ];
}

function version(n: number, extra: Partial<S["PrecedentVersionOut"]> = {}): S["PrecedentVersionOut"] {
  return {
    id: n === 1 ? PRECEDENT.olderVersion : PRECEDENT.version,
    version: n,
    state: "written",
    position: null,
    progress: { done: 13, planned: 13 },
    cut_short: false,
    stop_reason: null,
    error_family: null,
    model: "qwen3.5:4b",
    prompt_version: 1,
    checks_version: 1,
    retrieval: { kind: "hybrid" },
    checks: {},
    queued_at: "2026-12-15T09:52:00Z",
    started_at: "2026-12-15T09:52:05Z",
    finished_at: "2026-12-15T10:00:00Z",
    ...extra,
  };
}

function written(extra: Partial<S["PrecedentNoteViewOut"]> = {}, v: S["PrecedentVersionOut"] = version(2)): S["PrecedentNoteViewOut"] {
  const copy = `${LABEL}\nIssue: ${ISSUE}\n\n${ENTRIES.filter((e) => e.state === "written")
    .map((e) => `${e.case.case_no} (${e.order.outcome_label}, ${e.order.date})\nHolding: ${e.holding}\nReasoning in Brief: ${e.reasoning}`)
    .join("\n\n")}`;
  return {
    note: {
      id: PRECEDENT.note,
      issue: ISSUE,
      filters: FILTERS,
      cases: 12,
      last_version: 2,
      created_at: "2026-12-14T09:52:00Z",
      last_activity_at: "2026-12-15T10:00:00Z",
    },
    version: v,
    label: LABEL,
    heading_lines: [LABEL, `Issue: ${ISSUE}`, "Substantive Judgments and Final Orders, outcome Allowed or Dismissed, from 1 Jan 2024."],
    groups: groups(),
    left_out: leftOut(),
    citations: citations(),
    text_changed: true,
    versions: [
      { version: 2, state: v.version === 2 ? v.state : "written", finished_at: "2026-12-15T10:00:00Z" },
      { version: 1, state: "written", finished_at: "2026-12-14T10:00:00Z" },
    ],
    copy_text: copy,
    copy_text_brief: `${LABEL}\nIssue: ${ISSUE}\n\n${ENTRIES.filter((e) => e.state === "written")
      .map((e) => `${e.case.case_no}: ${e.order.outcome_label}`)
      .join("\n")}`,
    ...extra,
  };
}

function inProgress(v: S["PrecedentVersionOut"]): S["PrecedentNoteViewOut"] {
  return written({ groups: [], left_out: [], citations: [], text_changed: false }, v);
}

function note(variant: string | undefined, url: URL): Answer {
  const asked = url.searchParams.get("version");
  switch (variant) {
    case "precedent-not-yours":
      return { status: 404, body: { detail: { code: "not_found", message: "no such precedent note" } } };
    case "precedent-queued":
      return { status: 200, body: inProgress(version(2, { state: "queued", position: 2, progress: { done: 0, planned: null }, started_at: null, finished_at: null, model: null })) };
    case "precedent-writing":
      return { status: 200, body: inProgress(version(2, { state: "writing", progress: { done: 4, planned: 12 }, finished_at: null })) };
    case "precedent-cut-short":
      return {
        status: 200,
        body: written(
          {},
          version(2, {
            cut_short: true,
            stop_reason: "time_limit",
            progress: { done: 10, planned: 13 },
            retrieval: { kind: "words_only", reason: "meaning_timeout" },
          }),
        ),
      };
    case "precedent-no-match":
      return { status: 200, body: written({ groups: [], citations: [], text_changed: false }, version(2, { state: "no_match", progress: { done: 3, planned: 3 } })) };
    case "precedent-failed":
      return {
        status: 200,
        body: inProgress(version(2, { state: "failed", error_family: "model_unavailable", progress: { done: 0, planned: 13 } })),
      };
    case "precedent-older": {
      const newer = version(2, { state: "writing", progress: { done: 4, planned: 12 }, finished_at: null });
      if (asked === "1") {
        return { status: 200, body: written({ versions: [{ version: 2, state: "writing", finished_at: null }, { version: 1, state: "written", finished_at: "2026-12-14T10:00:00Z" }] }, version(1)) };
      }
      return { status: 200, body: { ...inProgress(newer), versions: [{ version: 2, state: "writing", finished_at: null }, { version: 1, state: "written", finished_at: "2026-12-14T10:00:00Z" }] } };
    }
    default:
      return { status: 200, body: written() };
  }
}

function passage(): S["AssistantPassageOut"] {
  const lines = Array.from({ length: 6 }, (_, i) => `${i + 1}. ${STRESS.sentence}`);
  const cited =
    "7. The petitioners engaged on contract under the scheme are entitled to be considered for regularisation against the posts that fall vacant.";
  const text = `IN THE GAUHATI HIGH COURT\n\n${lines.join("\n")}\n${cited}\n8. List after four weeks.\n`;
  const start = text.indexOf(cited);
  return {
    order_id: SAMPLE.orderId,
    document_id: DOC,
    page: 3,
    page_count: 9,
    page_text: text,
    highlights: [{ start, end: start + cited.length, kind: "passage", exact: true }],
    text_changed: false,
  };
}

function casesFound(): S["CaseSearchListOut"] {
  const base = synthFor("/cases/search")!.body as S["CaseSearchListOut"];
  const first = base.items[0]!;
  const items = [0, 1, 2].map((i) => ({
    ...first,
    visible: true,
    case: {
      ...first.case,
      ref_no: i === 0 ? SAMPLE.caseRef : `ASLMS/GHC/CASE/2025/00420${i}`,
      case_no_text: i === 0 ? STRESS.caseNo : `WP(C)/${4200 + i}/2025`,
      petitioner_summary: i === 0 ? STRESS.party : "RAM KUMAR DAS",
      respondent_summary: "THE STATE OF ASSAM AND 6 ORS",
    },
  }));
  return { items, total: items.length, total_capped: false };
}

function caseDetail(): unknown {
  const base = synthFor(`/cases/${SAMPLE.caseRefPath}`)!.body as S["CaseDetailOut"];
  return { ...base, workflow: { ...base.workflow, note_mode: "permanent" } };
}

function workflowCodes(): unknown {
  const base = synthFor("/workflow/codes")!.body as S["WorkflowCodesOut"];
  // the brief copy fits and the full one does not: the note dialog opens with the brief-copy warning above it
  return { ...base, limits: { ...base.limits, note_max_chars: 1500 } };
}

function health(variant: string): unknown {
  const base = synthFor("/admin/data-health")!.body as Record<string, unknown>;
  const on = variant === "precedent-on";
  const precedent: S["PrecedentNotesHealthOut"] = on
    ? {
        enabled: true,
        queued: 2,
        writing: 1,
        versions_7d: { written: 41, no_match: 3, failed: 2 },
        cut_short_7d: { time_limit: 3, model_unavailable: 1, interrupted: 1 },
        median_seconds: 212.4,
        median_entries: 9,
        entries_7d: { written: 318, withheld: 12, not_relevant: 64, failed: 5, stale: 2 },
        timed_out: [],
      }
    : {
        enabled: false,
        queued: null,
        writing: null,
        versions_7d: null,
        cut_short_7d: null,
        median_seconds: null,
        median_entries: null,
        entries_7d: null,
        timed_out: ["recent", "medians", "entries"],
      };
  return { ...base, as_of: "2026-12-15T10:00:00Z", precedent_notes: precedent };
}

const NOTE = /^\/assistant\/precedent-notes\/[^/]+$/;
const PASSAGE = /^\/assistant\/precedent-notes\/[^/]+\/versions\/\d+\/citations\/\d+\/passage$/;
const CASE = /^\/cases\/[^/]+$/;

/** The answer of a precedent note request, or undefined for any other. */
export function precedentAnswer(method: string, apiPath: string, url: URL, variant: string | undefined): Answer | undefined {
  if (method !== "GET") return undefined;
  if (NOTE.test(apiPath)) return note(variant, url);
  if (PASSAGE.test(apiPath)) return { status: 200, body: passage() };
  if (!variant || !(PRECEDENT_VARIANTS as readonly string[]).includes(variant)) return undefined;
  if (apiPath === "/assistant/status") return { status: 200, body: status(variant) };
  if (apiPath === "/assistant/precedent-notes") return { status: 200, body: list() };
  if (apiPath === "/admin/data-health" && (variant === "precedent-on" || variant === "precedent-off")) return { status: 200, body: health(variant) };
  if (variant === "precedent-copy" || variant === "precedent-copy-brief") {
    if (apiPath === "/cases/search") return { status: 200, body: casesFound() };
    if (apiPath === "/workflow/codes" && variant === "precedent-copy-brief") return { status: 200, body: workflowCodes() };
    if (CASE.test(apiPath)) return { status: 200, body: caseDetail() };
  }
  return undefined;
}
