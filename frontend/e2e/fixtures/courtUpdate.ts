/**
 * The Update From the Court states of the browser check (design data-collection-redesign, decisions 51-56, round 4):
 * the answers a state's `variant` gives for the sample case, typed against the generated schema. The check never acts,
 * so no state sends Update From the Court or Fetch Order; a running update is drawn from the case's own
 * `court_data.update_running` and its progress read.
 *
 * - `case-complete`: a holder (the checker's login holds every function) on a case with every order PDF stored;
 * - `case-incomplete`: three orders without a PDF (two not fetched, one not available at the court), the notice and
 *   Fetch Order on the three rows;
 * - `case-update-running`: an update running, the progress panel in the rail ("case details done · order PDFs 12 of
 *   40");
 * - `claim-incomplete`: the claim modal on the incomplete case, with the notice and the button.
 */
import type { components } from "@/lib/api/schema";

import type { Answer } from "./index";

type S = components["schemas"];

export const COURT_VARIANTS = ["case-complete", "case-incomplete", "case-update-running", "claim-incomplete"] as const;

const RUNNING = "0192a3b4-0000-7000-8000-0000000007e1";

function courtData(variant: string): S["CourtDataOut"] {
  if (variant === "case-complete") return { orders_total: 3, orders_missing: 0, orders_not_available: 0, update_running: null };
  if (variant === "case-update-running") return { orders_total: 40, orders_missing: 27, orders_not_available: 1, update_running: RUNNING };
  return { orders_total: 3, orders_missing: 2, orders_not_available: 1, update_running: null };
}

/** The case's progress read while an update runs (decision 56). */
function running(): S["CaseUpdateStateOut"] {
  return {
    request_id: RUNNING,
    kind: "case",
    asked_at: "2026-10-26T09:00:00+05:30",
    states: { waiting: 26, waiting_retry: 0, fetching: 1, done: 13, not_found: 0, failed: 0 },
    finished: false,
    steps: { details: "done", orders: { stored: 12, total: 40, not_available: 1, waiting: 27, failed: 0 } },
    details_fetched_at: "2026-10-26T09:00:20+05:30",
    window: { remaining: 0, next_reset_at: "2026-10-26T10:05:00+05:30", limit_used_up: true, resumes_at: "2026-10-26T10:05:00+05:30", family: "hc" },
  };
}

/** The three orders of the incomplete case without a PDF: two not fetched, one not available at the court. */
function incompleteOrders(base: S["OrderListOut"]): S["OrderListOut"] {
  const states: [string, string][] = [
    ["pending", "0192a3b4-0000-7000-8000-0000000007f1"],
    ["failed", "0192a3b4-0000-7000-8000-0000000007f2"],
    ["not_available", "0192a3b4-0000-7000-8000-0000000007f3"],
  ];
  const items = base.items.map((o, i) => {
    const s = states[i];
    if (!s) return o;
    return { ...o, id: s[1], source: "napix" as const, download_status: s[0], document_id: null, reading: null, reading_state: null };
  });
  return { ...base, items };
}

export function courtUpdateAnswer(
  method: string,
  apiPath: string,
  variant: string | undefined,
  detail: () => S["CaseDetailOut"],
  orders: () => S["OrderListOut"],
): Answer | undefined {
  if (method !== "GET" || !variant || !(COURT_VARIANTS as readonly string[]).includes(variant)) return undefined;
  if (/^\/cases\/[^/]+$/.test(apiPath)) {
    const c = detail();
    return {
      status: 200,
      body: {
        ...c,
        dossier_status: "fetched",
        portal: { ...c.portal, last_full_refresh_at: "2026-10-21T14:05:00+05:30" },
        court_data: courtData(variant),
      },
    };
  }
  if (/^\/cases\/[^/]+\/court-update$/.test(apiPath) && variant === "case-update-running") return { status: 200, body: running() };
  if (/^\/cases\/[^/]+\/orders$/.test(apiPath) && (variant === "case-incomplete" || variant === "claim-incomplete")) {
    return { status: 200, body: incompleteOrders(orders()) };
  }
  return undefined;
}
