/**
 * The AI summary and similar-cases states of the browser check (design similar-and-summaries-portal, decision 25):
 * the answers a state's `variant` gives, typed against the generated schema. Every case-summary read answers here,
 * with or without a variant (the current summary by default), so no state ever sees a synthetic "none" that would ask
 * for one. The two `POST`s these screens send answer here too, as the API would and without acting: a summary request
 * answers the summary being written (no state sends one: the fixtures' summaries are current, being written or
 * switched off), and Find Cases Like This answers the found cases (the search writes only its own audit row).
 *
 * - `summary-refreshing`, `summary-writing`, `summary-off-none`, `summary-off-held`, `summary-withheld`,
 *   `summary-shortened`: the AI Summary tab's states (the default is the current summary with four parts, a "Text Has
 *   Changed" source, a removal block, two orders left out and three versions; `summary-shortened` adds the note on
 *   two history sentences left out, design summaries-long-cases, decision 6);
 * - `similar-ready` (the default) and `similar-no-vector`: the Similar Cases tab;
 * - `find-results`: All Court Orders with similar cases ready and the search answering by words only;
 * - `chosen-cases`: All Court Orders arriving with two chosen cases;
 * - `summaries-on` and `summaries-off`: the AI Summaries section of Data Collection → Overview.
 */
import type { components } from "@/lib/api/schema";

import type { Answer } from "./index";
import { SAMPLE, STRESS, synthFor } from "./synth";

type S = components["schemas"];

export const SUMMARY_VARIANTS = [
  "summary-refreshing",
  "summary-writing",
  "summary-off-none",
  "summary-off-held",
  "summary-withheld",
  "summary-shortened",
  "similar-no-vector",
  "find-results",
  "chosen-cases",
  "summaries-on",
  "summaries-off",
] as const;

export const CHOSEN = {
  one: "0192a3b4-0000-7000-8000-0000000005c1",
  two: "0192a3b4-0000-7000-8000-0000000005c2",
  three: "0192a3b4-0000-7000-8000-0000000005c3",
};
const ORDERS = ["0192a3b4-0000-7000-8000-0000000005o1", "0192a3b4-0000-7000-8000-0000000005o2", "0192a3b4-0000-7000-8000-0000000005o3"];
const DOC = "0192a3b4-0000-7000-8000-0000000005d1";
const CASE_LABEL = "AI Summary: Check Against the Orders";
const ORDER_LABEL = "AI Summary: Check Against the Order";
const REMOVED =
  "[Removed by ASLMS: 2 sentences whose quotes, dates, numbers, case numbers, names or outcomes were not found in the orders they cite.]";
const WITHHELD = "No summary supported by the orders could be written. Open the orders to read them.";

function item(text: string, label: string, page: number | null = null): S["SummaryItemOut"] {
  return { text: `${text} [${label}].`, labels: [label], refs: page ? [{ label, page, src: [120, 360], exact: true }] : [] };
}

function caseVersion(n: number, extra: Partial<S["SummaryVersionOut"]> = {}): S["SummaryVersionOut"] {
  return {
    id: `0192a3b4-0000-7000-8000-00000000050${n}`,
    version: n,
    written_at: `2026-12-${String(n * 4).padStart(2, "0")}T09:30:00Z`,
    model: "qwen3.5:4b",
    outcome: "written",
    trigger: n === 1 ? "claimed" : "new_order",
    parts: [
      {
        key: "about",
        heading: "What the Case Is About",
        items: [
          item(`The petitioners, ${STRESS.party.toLowerCase()}, seek regularisation of their services as contractual teachers`, "S1"),
          item("They were engaged under the scheme in 2012 and have served without a break since", "S2", 3),
        ],
      },
      {
        key: "history",
        heading: "What the Court Has Ordered",
        items: [
          item("On the first listing the court called for the State's reply within four weeks", "S2", 2),
          item("The court later recorded that the reply had not been filed and granted a last chance", "S3", 1),
        ],
      },
      { key: "position", heading: "Where the Case Stands", items: [item("The case is listed for final hearing after the reply", "S4", 2)] },
      {
        key: "directions",
        heading: "Directions to the State",
        items: [item("The State is to file its reply with the records of the petitioners' engagement", "S3", 1)],
      },
    ],
    removed_note: REMOVED,
    shortened: 0,
    withheld_text: null,
    citations: [
      { label: "S1", kind: "case_details", cited: true },
      ...ORDERS.map((order_id, i) => ({
        label: `S${i + 2}`,
        kind: "court_order",
        order_id,
        document_id: DOC,
        order_date: ["2026-01-12", "2026-03-04", "2026-06-18"][i],
        form: "interim",
        part: "body",
        paragraphs: [2, 3],
        page: i + 1,
        page_to: i + 2,
        src: [120, 360],
        text_changed: i === 1,
      })),
      { label: "S4", kind: "court_order", order_id: ORDERS[2], document_id: DOC, order_date: "2026-06-18", form: "interim", part: "conclusion", paragraphs: [5, 5], page: 2, page_to: null, src: [10, 40], text_changed: false },
    ],
    orders_given: 3,
    orders_total: 5,
    left_out: [
      { order_id: "0192a3b4-0000-7000-8000-0000000005o4", order_date: "2025-02-03", reason: "procedural_left_out" },
      { order_id: "0192a3b4-0000-7000-8000-0000000005o5", order_date: null, reason: "did_not_fit" },
    ],
    ...extra,
  };
}

function orderVersion(): S["SummaryVersionOut"] {
  return {
    ...caseVersion(1),
    trigger: "claimed",
    parts: [
      { key: "decided", heading: "What the Court Decided", items: [item("The writ petition was allowed", "S1", 2)] },
      { key: "reasons", heading: "Why", items: [item("The petitioners had served continuously under a sanctioned scheme", "S1", 3)] },
      { key: "directions", heading: "Directions to the State", items: [item("The State is to regularise them within three months", "S1", 4)] },
    ],
    removed_note: null,
    citations: [{ label: "S1", kind: "court_order", order_id: ORDERS[2], document_id: DOC, order_date: "2026-06-18", form: "judgment", part: "body", paragraphs: [2, 9], page: 2, page_to: 4, src: [10, 400], text_changed: false }],
    orders_given: 1,
    orders_total: 1,
    left_out: [],
  };
}

function caseSummary(variant: string | undefined): S["SummaryOut"] {
  const held = { label: CASE_LABEL, summary: caseVersion(3), versions: 3, request: null };
  switch (variant) {
    case "summary-refreshing":
      return { ...held, state: "refreshing", request: { state: "running", created_at: "2026-12-15T09:58:00Z" } };
    case "summary-writing":
      return { label: CASE_LABEL, state: "writing", summary: null, versions: 0, request: { state: "running", created_at: "2026-12-15T09:58:00Z" } };
    case "summary-off-none":
      return { label: CASE_LABEL, state: "paused", summary: null, versions: 0, request: null };
    case "summary-off-held":
      return { ...held, state: "paused" };
    case "summary-shortened":
      return { ...held, state: "current", summary: caseVersion(3, { shortened: 2 }) };
    case "summary-withheld":
      return {
        label: CASE_LABEL,
        state: "withheld",
        summary: caseVersion(2, { outcome: "withheld", parts: [], removed_note: null, withheld_text: WITHHELD }),
        versions: 2,
        request: { state: "failed", created_at: "2026-12-14T09:58:00Z", message: "The summary could not be written. ASLMS will try again." },
      };
    default:
      return { ...held, state: "current" };
  }
}

function versionList(): S["SummaryVersionListOut"] {
  return {
    items: [3, 2, 1].map((n) => {
      const v = caseVersion(n);
      return {
        id: v.id,
        version: n,
        written_at: v.written_at,
        outcome: n === 2 ? "withheld" : "written",
        trigger: v.trigger,
        model: v.model,
        prompt_version: 1,
        orders_given: n,
        orders_total: n + 2,
        checks: n === 3 ? { removed: { date: 1, quote: 1 } } : {},
        current: n === 3,
      };
    }),
  };
}

function passage(): S["AssistantPassageOut"] {
  const lines = Array.from({ length: 6 }, (_, i) => `${i + 1}. ${STRESS.sentence}`);
  const cited = "7. The petitioners were engaged under the scheme in 2012 and have continued without any break in service.";
  const text = `IN THE GAUHATI HIGH COURT\n\n${lines.join("\n")}\n${cited}\n8. List after four weeks.\n`;
  const start = text.indexOf(cited);
  return {
    order_id: ORDERS[0]!,
    document_id: DOC,
    page: 3,
    page_count: 4,
    page_text: text,
    highlights: [{ start, end: start + cited.length, kind: "passage", exact: true }],
    text_changed: false,
  };
}

function similarCase(i: number, extra: Partial<S["SimilarCaseOut"]> = {}): S["SimilarCaseOut"] {
  const ids = [CHOSEN.one, CHOSEN.two, CHOSEN.three];
  return {
    case_id: ids[i] ?? CHOSEN.three,
    case_no: i === 0 ? STRESS.caseNo : `WP(C)/${4100 + i}/2024`,
    case_type: "WP(C)",
    category: "Service Matters: Regularisation",
    year: 2024,
    ref_no: i === 0 ? SAMPLE.caseRef : null,
    can_open: i === 0,
    status: i === 1 ? "pending" : "disposed",
    disposal_date: i === 1 ? null : "2025-06-02",
    disposal_nature: i === 1 ? null : "Allowed",
    outcome: i === 1 ? null : "allowed",
    outcome_against_state: i !== 1,
    similarity: 0.83 - i * 0.07,
    matched_on: i === 2 ? "case_details" : "passage",
    passage:
      i === 2
        ? null
        : {
            order_id: ORDERS[i]!,
            order_date: "2025-06-02",
            form: "final",
            part: "conclusion",
            page: 4,
            excerpt: `The petitioners engaged on contract under the scheme are entitled to be considered for regularisation. ${STRESS.sentence}`,
            citation: {},
          },
    ...extra,
  };
}

function similarCases(variant: string | undefined): S["SimilarCasesOut"] {
  if (variant === "similar-no-vector") return { state: "no_vector", items: [] };
  return { state: "ready", items: [0, 1, 2].map((i) => similarCase(i)) };
}

function search(): S["SimilarSearchOut"] {
  return {
    search_id: "0192a3b4-0000-7000-8000-0000000005s1",
    retrieval: { kind: "words_only", fused: 3, lists: { words: 3 }, reason: "meaning_timeout" },
    items: [0, 1].map((i) => similarCase(i)),
  };
}

function status(): S["AssistantStatusOut"] {
  return {
    ...(synthFor("/assistant/status")!.body as S["AssistantStatusOut"]),
    mode: "ollama",
    state: "ready",
    banner: null,
    internal_records: "switch",
    engine: { kind: "ollama", model: "qwen3.5:4b", readiness: "ready", reason: null },
    scopes: ["case", "my_cases", "research", "my_work"],
    work_questions: [],
    limits: { questions_per_hour: 30, used_last_hour: 4, question_max_chars: 2000, messages_per_conversation: 200 },
    research: { state: "ready", coverage: 0.9998 },
    similar: { state: "ready" },
  };
}

function summariesHealth(on: boolean): S["SummariesHealthOut"] {
  return {
    enabled: on,
    last_heartbeat: on ? "2026-12-15T09:59:00Z" : null,
    claimed_current: on ? 1240 : 0,
    claimed_out_of_date: on ? 86 : 0,
    claimed_none: on ? 3120 : null,
    requests_waiting: on ? 4 : null,
    written_24h: on ? 310 : null,
    withheld_24h: on ? 9 : null,
    median_seconds: on ? 41.6 : null,
    failures_open: on ? 3 : 0,
    last_run: on
      ? { started_at: "2026-12-15T09:00:00Z", finished_at: "2026-12-15T09:55:00Z", status: "succeeded", counters: { written: 61, withheld: 2, yielded: 5, failed: 1 } }
      : null,
    table_size: on ? 48 * 1024 * 1024 : null,
    timed_out: on ? [] : ["queue", "recent"],
  };
}

function health(variant: string): unknown {
  const base = synthFor("/admin/data-health")!.body as Record<string, unknown>;
  const research = (base.research_index ?? {}) as Record<string, unknown>;
  const off = variant === "summaries-off";
  return {
    ...base,
    as_of: "2026-12-15T10:00:00Z",
    summaries: summariesHealth(!off),
    research_index: {
      ...research,
      enabled: true,
      readiness: "ready",
      timed_out: off ? ["case_vectors"] : [],
      case_vectors: off ? null : { current: 84112, coverage: 0.9931, live_key: "embeddinggemma:300m@85462619ee72" },
    },
  };
}

const CASE_SUMMARY = /^\/cases\/[^/]+\/summary$/;
const ORDER_SUMMARY = /^\/cases\/[^/]+\/orders\/[^/]+\/summary$/;
const VERSIONS = /^\/cases\/[^/]+(\/orders\/[^/]+)?\/summary\/versions$/;
const VERSION = /^\/cases\/[^/]+(\/orders\/[^/]+)?\/summary\/versions\/([^/]+)$/;
const SOURCE = /^\/cases\/[^/]+(\/orders\/[^/]+)?\/summary\/versions\/[^/]+\/sources\/[^/]+\/passage$/;
const REQUEST = /^\/cases\/[^/]+(\/orders\/[^/]+)?\/summary\/request$/;
const SIMILAR = /^\/cases\/[^/]+\/similar$/;
const SIMILAR_PASSAGE = /^\/cases\/[^/]+\/similar\/[^/]+\/passage$/;

/** The answer of a summary or similar-cases request, or undefined for any other. */
export function summariesAnswer(method: string, apiPath: string, variant: string | undefined): Answer | undefined {
  if (method === "POST" && REQUEST.test(apiPath)) {
    return { status: 200, body: { label: CASE_LABEL, state: "writing", summary: null, versions: 0, request: { state: "waiting", created_at: "2026-12-15T10:00:00Z" } } };
  }
  if (method === "POST" && apiPath === "/assistant/similar-cases") return { status: 200, body: search() };
  if (method !== "GET") return undefined;
  if (ORDER_SUMMARY.test(apiPath)) return { status: 200, body: { label: ORDER_LABEL, state: "current", summary: orderVersion(), versions: 2, request: null } };
  if (CASE_SUMMARY.test(apiPath)) return { status: 200, body: caseSummary(variant) };
  if (VERSIONS.test(apiPath)) return { status: 200, body: versionList() };
  const v = VERSION.exec(apiPath);
  if (v) {
    if (v[1]) return { status: 200, body: { ...orderVersion(), id: v[2] } };
    const n = Number(v[2]!.slice(-1)) || 1;
    return { status: 200, body: caseVersion(n) };
  }
  if (SOURCE.test(apiPath)) return { status: 200, body: passage() };
  if (SIMILAR.test(apiPath)) return { status: 200, body: similarCases(variant) };
  if (SIMILAR_PASSAGE.test(apiPath)) return { status: 200, body: { ...passage(), page: 4 } };
  if (apiPath === "/assistant/status" && (variant === "find-results" || variant === "chosen-cases")) return { status: 200, body: status() };
  if (apiPath === "/admin/data-health" && (variant === "summaries-on" || variant === "summaries-off")) return { status: 200, body: health(variant) };
  return undefined;
}
