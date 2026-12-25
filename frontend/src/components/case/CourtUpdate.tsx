"use client";

/**
 * Update From the Court on the case (design data-collection-redesign, decisions 50-56, round 4):
 * - `IncompleteNotice`: what the case's court record lacks ("Case details not fetched yet", "3 orders not fetched",
 *   "1 order not available at the court"), from the overview's `dossier_status` and `court_data`. A fact about the
 *   record, so every reader of the case sees it.
 * - `UpdateFromCourt`: the button, for holders of `cases.update_from_court` only, with "Last updated from the court"
 *   under it. A click queues the case's details and every missing order PDF at once (`POST …/update-from-court`); the
 *   button becomes the kit's `CollectProgress` in place, read from `GET …/court-update?request_id=` every 2 s, and
 *   re-attaches to an update already running (`court_data.update_running`, or the 200 `already_running` answer). When
 *   it finishes the case's queries are read again and the toast says "Case updated from the court.". The court's
 *   used-up hourly limit is said with the time the work runs.
 * - `OrderFetch`: beside an order with no stored PDF, "Not fetched yet" or "Not available at the court" for everyone,
 *   and Fetch Order (Try Again for a not-available order) for holders; the row reads "Fetching…" while it runs.
 * Secondary actions only (one primary per page holds). The server decides every call: the function, the case's
 * visibility, merged and no-reference cases; the buttons only follow `/me.functions`.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

import { Button, CollectProgress, ErrorBanner, Notice, useToast, type CollectStepState } from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey, useCase, useMe } from "@/lib/api/hooks";
import type { CaseDetail, CaseUpdate, CaseUpdateState, Order } from "@/lib/api/types";
import { can } from "@/lib/can";
import { formatDateTime, formatTime } from "@/lib/format";
import { COURT_UPDATE_ERRORS, T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { useAction } from "@/lib/useAction";
import { useMediaQuery } from "@/lib/useMediaQuery";

import s from "./case.module.css";

/** The shell's phone layout (below 820 px). */
const PHONE_LAYOUT = "(max-width: 819px)";

/** How often a running update is read again. */
export const COURT_UPDATE_POLL_MS = 2_000;

const W = T.case.courtUpdate;

/** The incomplete parts of the case's court record in words, in a fixed order; empty when nothing is missing. */
export function incompleteParts(
  c: Pick<CaseDetail, "dossier_status" | "court_data" | "manual_entry">,
  details = true,
): string[] {
  const out: string[] = [];
  if (details && c.dossier_status !== "fetched" && !c.manual_entry) out.push(W.detailsMissing);
  const d = c.court_data;
  if (d?.orders_missing) out.push(W.ordersMissing(d.orders_missing));
  if (d?.orders_not_available) out.push(W.ordersNotAvailable(d.orders_not_available));
  return out;
}

/**
 * Decision 51: the notice for every reader of the case; nothing when the record is complete. `details={false}` on the
 * case page, whose not-fetched banner already says the details are missing (Deviations, round 4).
 */
export function IncompleteNotice({
  c,
  details = true,
}: {
  c: Pick<CaseDetail, "dossier_status" | "court_data" | "manual_entry">;
  details?: boolean;
}) {
  const parts = incompleteParts(c, details);
  if (parts.length === 0) return null;
  return (
    <div className={s.incomplete} data-court-incomplete="true">
      <Notice tone="warning">
        <span className="visually-hidden">{W.noticeLabel}: </span>
        {parts.join(" · ")}
      </Notice>
    </div>
  );
}

/** Whether the login may use the case-level buttons (display only; the API decides). */
export function useCanUpdateFromCourt(): boolean {
  const me = useMe();
  return can(me.data, "cases.update_from_court");
}

/** The limit line, from the latest progress read or the request's own answer. */
function limitLine(state: CaseUpdateState | undefined, answer: CaseUpdate | null): string | null {
  const used = state ? state.window.limit_used_up : !!answer?.limit_used_up;
  if (!used) return null;
  const at = state?.window.resumes_at ?? answer?.resumes_at ?? null;
  return W.limitUsedUp(at ? formatTime(at) : null);
}

/**
 * Watches one case-page request until it finishes (decision 52): `GET …/court-update?request_id=` every 2 s, then the
 * case's queries read again and `onFinish` with the last state. Nothing is read without a request.
 */
function useWatch(caseRef: string, requestId: string | null, onFinish: (state: CaseUpdateState) => void) {
  const queryClient = useQueryClient();
  const q = useQuery({
    queryKey: [...caseKey(caseRef), "court-update", requestId],
    queryFn: () => api<CaseUpdateState>(apiCasePath(caseRef, "court-update"), { query: { request_id: requestId ?? undefined } }),
    enabled: !!requestId,
    refetchInterval: (query) => (query.state.data?.finished ? false : COURT_UPDATE_POLL_MS),
  });
  const finished = !!requestId && q.data?.request_id === requestId && q.data.finished;
  const done = useRef<string | null>(null);
  const finish = useRef(onFinish);
  useEffect(() => {
    finish.current = onFinish;
  });
  useEffect(() => {
    if (!finished || !requestId || !q.data || done.current === requestId) return;
    done.current = requestId;
    const last = q.data;
    void queryClient.invalidateQueries({ queryKey: caseKey(caseRef) }).then(() => finish.current(last));
  }, [finished, requestId, q.data, queryClient, caseRef]);
  return q;
}

/** Sends one case-page request; a second click while the first is on its way sends nothing. */
function useSend() {
  const action = useAction();
  const inflight = useRef(false);
  async function send(path: string): Promise<CaseUpdate | null> {
    if (inflight.current) return null;
    inflight.current = true;
    try {
      const out = await action.run(() => api<CaseUpdate>(path, { method: "POST" }));
      return out.ok ? out.value : null;
    } finally {
      inflight.current = false;
    }
  }
  return { action, send };
}

/**
 * Decisions 51-53: Update From the Court with "Last updated from the court" under it, or its progress panel while it
 * runs. Holders only; nothing for a merged case or a case entered by hand with no court record.
 */
export function UpdateFromCourt({ caseRef, c, block = false }: { caseRef: string; c: CaseDetail; block?: boolean }) {
  const holder = useCanUpdateFromCourt();
  const toast = useToast();
  const { action, send } = useSend();
  const running = c.court_data?.update_running ?? null;
  const [started, setStarted] = useState<string | null>(null);
  const [ended, setEnded] = useState<string | null>(null);
  const [answer, setAnswer] = useState<CaseUpdate | null>(null);
  // the request this button started, else an update already running on the case (another tab, the modal), until it ends
  const candidate = started ?? running;
  const watching = candidate && candidate !== ended ? candidate : null;
  const state = useWatch(caseRef, watching, (last) => {
    setEnded(last.request_id ?? null);
    setStarted(null);
    setAnswer(null);
    toast(W.done);
  });
  if (!holder || c.merged_into_ref_no || c.manual_entry) return null;

  async function start() {
    const out = await send(`${apiCasePath(caseRef)}/update-from-court`);
    if (out) {
      setAnswer(out);
      setEnded(null);
      setStarted(out.request_id);
    }
  }

  const when = c.portal.last_full_refresh_at;
  const last = <p className="muted">{when ? W.lastUpdated(formatDateTime(when)) : W.neverUpdated}</p>;
  if (watching) {
    const d = state.data && state.data.request_id === watching ? state.data : undefined;
    const orders = d?.steps.orders ?? null;
    const limit = limitLine(d, answer);
    return (
      <div className={s.courtUpdate} data-court-update="running" data-block={block || undefined}>
        <CollectProgress
          label={W.progressLabel}
          details={(d?.steps.details as CollectStepState | null | undefined) ?? (d ? null : "waiting")}
          orders={orders ? { ...orders, waiting: orders.waiting ?? 0, failed: orders.failed ?? 0 } : null}
        />
        {limit ? <p className={s.hint}>{limit}</p> : null}
        <ErrorBanner error={state.error} onRetry={() => state.refetch()} messages={COURT_UPDATE_ERRORS} />
        {last}
      </div>
    );
  }
  return (
    <div className={s.courtUpdate} data-court-update="idle" data-block={block || undefined}>
      <Button variant="secondary" busy={action.busy} title={W.tooltip} onClick={() => void start()}>
        {W.button}
      </Button>
      {last}
      <ErrorBanner error={action.error} messages={COURT_UPDATE_ERRORS} />
    </div>
  );
}

/**
 * Decision 51, beside an order with no stored PDF: the state in words for everyone, and Fetch Order (Try Again for
 * an order the court marked not available) for holders. Nothing for a stored order or an order uploaded by hand.
 */
export function OrderFetch({ caseRef, order }: { caseRef: string; order: Order }) {
  const holder = useCanUpdateFromCourt();
  const toast = useToast();
  const { action, send } = useSend();
  const [watching, setWatching] = useState<string | null>(null);
  // the kit's rule: an `sm` button only inside a row on a phone (the order row is not a list row)
  const phone = useMediaQuery(PHONE_LAYOUT);
  useWatch(caseRef, watching, (last) => {
    setWatching(null);
    if (last.states.done) toast(W.orderDone);
  });
  if (order.document_id || order.download_status === "stored" || order.source === "upload") return null;
  const notAvailable = order.download_status === "not_available";

  async function fetchIt() {
    const out = await send(`${apiCasePath(caseRef)}/orders/${encodeURIComponent(order.id)}/fetch`);
    if (out) setWatching(out.request_id);
  }

  return (
    <div className={s.orderFetch} data-order-fetch={watching ? "fetching" : order.download_status}>
      {watching ? (
        <span className={s.fetching} aria-live="polite">
          {W.fetching}
        </span>
      ) : (
        <>
          <span className="muted">{notAvailable ? W.notAvailable : W.notFetchedYet}</span>
          {holder ? (
            <Button variant="secondary" size={phone ? "md" : "sm"} busy={action.busy} title={W.fetchOrderTooltip} onClick={() => void fetchIt()}>
              {notAvailable ? W.tryAgain : W.fetchOrder}
            </Button>
          ) : null}
        </>
      )}
      <ErrorBanner error={action.error} messages={COURT_UPDATE_ERRORS} />
    </div>
  );
}

/**
 * Decision 51, in the claim modal and the inbox side panel: the notice for every reader and Update From the Court for
 * holders, under a "Court Record" heading when either shows.
 */
export function CourtRecord({ caseRef, c }: { caseRef: string; c: CaseDetail }) {
  const holder = useCanUpdateFromCourt();
  const parts = incompleteParts(c);
  const button = holder && !c.merged_into_ref_no && !c.manual_entry;
  if (parts.length === 0 && !button) return null;
  return (
    <section className={s.courtRecord} aria-label={W.railTitle} data-court-record="true">
      <IncompleteNotice c={c} />
      {button ? <UpdateFromCourt caseRef={caseRef} c={c} /> : null}
    </section>
  );
}

/** The side panel's Court Record: the case's overview read for it (the same query as the case page). */
export function CourtRecordLoader({ caseRef }: { caseRef: string }) {
  const overview = useCase(caseRef);
  return overview.data ? <CourtRecord caseRef={caseRef} c={overview.data} /> : null;
}
