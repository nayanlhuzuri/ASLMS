"use client";

/**
 * The cited passage on its page (design research-index-portal, decisions 12 to 15): the heading "The Cited Passage",
 * "Page n of m, as ASLMS stored the order's text", the page text in the kit's vertical `ScrollBox` (wrapped, never a
 * sideways scroll) with the passage shaded and the quoted words shaded more strongly and underlined (colour is never
 * the only sign), a legend naming only the parts present, the line for a quote not found exactly, and the box scrolled
 * to the first mark on opening (instantly under reduced motion, without moving the dialog or the page). A citation
 * whose order's text has changed shows only the "Text Has Changed" notice: no page text and no marks.
 *
 * `CitedPassage` reads `GET /assistant/messages/{id}/sources/{label}/passage` once per message and label (cached): a
 * 404 says the passage cannot be shown, a failure shows Try Again. Court-public text; nothing here is sent anywhere.
 *
 * Design similar-and-summaries-portal, decision 22: `PassageFrom` is the same view over any passage route (a summary
 * sentence's source, a similar case's matching passage) with its own heading; `CitedPassage` is the Assistant's
 * wrapper over it, unchanged for row 275's screens.
 */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";

import { Badge, Card, ErrorBanner, Loading, ScrollBox, usePrefersReducedMotion } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import type { AssistantPassage } from "@/lib/api/types";
import { T } from "@/lib/messages";
import { passageRuns, type Highlight } from "@/lib/research";

import s from "./assistant.module.css";

const P = T.assistant.passage;

export function passageKey(messageId: string, label: string) {
  return ["assistant", "passage", messageId, label] as const;
}

/** The "Text Has Changed" badge and its line (decision 15); `line` for a screen whose words differ (a summary). */
export function TextChangedNote({ line = T.assistant.textChangedLine }: { line?: string } = {}) {
  return (
    <div className={s.changed} data-ui="text-changed">
      <Badge tone="warning">{T.assistant.textChanged}</Badge>
      <p className={s.hint}>{line}</p>
    </div>
  );
}

export function PassageView({
  passage,
  showHeading = true,
  title = P.title,
  changedLine,
}: {
  passage: Pick<AssistantPassage, "page" | "page_count" | "page_text" | "highlights" | "text_changed">;
  /** off inside a card whose title already says "The Cited Passage" */
  showHeading?: boolean;
  /** the heading and the region's name (default "The Cited Passage") */
  title?: string;
  /** the "Text Has Changed" line, when the screen's words differ */
  changedLine?: string;
}) {
  const box = useRef<HTMLDivElement | null>(null);
  const reduced = usePrefersReducedMotion();
  const highlights = (passage.highlights ?? []) as Highlight[];
  const runs = passage.text_changed ? [] : passageRuns(passage.page_text ?? "", highlights);
  const hasPassage = runs.some((r) => r.passage);
  const hasQuote = runs.some((r) => r.quote);
  const inexact = highlights.some((h) => h.kind === "quote" && !h.exact) || (!hasQuote && highlights.some((h) => !h.exact));

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const mark = el.querySelector<HTMLElement>("mark");
    if (!mark) return;
    const top = Math.max(0, el.scrollTop + mark.getBoundingClientRect().top - el.getBoundingClientRect().top - 16);
    if (reduced || typeof el.scrollTo !== "function") el.scrollTop = top;
    else el.scrollTo({ top, behavior: "smooth" });
    // once per page drawn
  }, [passage.page_text, passage.text_changed, reduced]);

  return (
    <section className={s.passageView} aria-label={title} data-ui="passage-view">
      {showHeading ? <h3 className={s.passageHeading}>{title}</h3> : null}
      {passage.text_changed ? (
        <TextChangedNote line={changedLine} />
      ) : (
        <>
          <p className={s.hint}>{P.where(passage.page, passage.page_count)}</p>
          <div className={s.passageBox}>
            <ScrollBox label={P.box} ref={box}>
              <p className={s.pageText}>
                {runs.map((r, i) =>
                  r.passage || r.quote ? (
                    <mark key={i} className={r.quote ? s.quoteMark : s.passageMark} data-kind={r.quote ? "quote" : "passage"}>
                      {r.text}
                    </mark>
                  ) : (
                    <span key={i}>{r.text}</span>
                  ),
                )}
              </p>
            </ScrollBox>
          </div>
          {hasPassage || hasQuote ? (
            <p className={s.legend}>
              {hasPassage ? <span>{P.legendPassage}</span> : null}
              {hasPassage && hasQuote ? " " : null}
              {hasQuote ? <span>{P.legendQuote}</span> : null}
            </p>
          ) : null}
          {inexact ? <p className={s.hint}>{P.notExact}</p> : null}
        </>
      )}
    </section>
  );
}

/** The passage of one source of the reader's own answer, fetched once (decision 12); a 404 says it cannot be shown.
 * `card` (the court-record view, decision 13): drawn as a card titled "The Cited Passage", and no card at all on a
 * 404 or when the passage belongs to another order than the one on the page (`orderId`: an edited `s` in the address
 * must never show one order's passage under another order's record). */
export function CitedPassage({
  messageId,
  label,
  card = false,
  orderId,
}: {
  messageId: string;
  label: string;
  card?: boolean;
  /** the order the page shows; a passage of any other order is not drawn */
  orderId?: string;
}) {
  return (
    <PassageFrom
      url={`/assistant/messages/${encodeURIComponent(messageId)}/sources/${encodeURIComponent(label)}/passage`}
      queryKey={passageKey(messageId, label)}
      card={card}
      orderId={orderId}
    />
  );
}

/**
 * One passage route drawn by the passage view (design similar-and-summaries-portal, decision 22): read once per key
 * (cached), a 404 says the passage cannot be shown (no card at all with `card`), a failure shows Try Again.
 */
export function PassageFrom({
  url,
  queryKey,
  heading = P.title,
  card = false,
  orderId,
  query: params,
  changedLine,
}: {
  url: string;
  queryKey: readonly unknown[];
  /** the heading over the page (the card's title with `card`) */
  heading?: string;
  card?: boolean;
  orderId?: string;
  /** the route's query (a summary sentence's `ref`) */
  query?: Record<string, string | number | undefined>;
  changedLine?: string;
}) {
  const query = useQuery({
    queryKey,
    queryFn: () => api<AssistantPassage>(url, params ? { query: params } : {}),
    staleTime: Infinity,
    retry: false,
  });
  const missing = query.error instanceof ApiError && query.error.status === 404;
  if (card && missing) return null;
  if (orderId !== undefined && query.data && query.data.order_id !== orderId) return null;
  const body = query.isPending ? (
    <Loading lines={3} />
  ) : missing ? (
    <p className={s.muted}>{P.cannotShow}</p>
  ) : query.error || !query.data ? (
    <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />
  ) : (
    <PassageView passage={query.data} showHeading={!card} title={heading} changedLine={changedLine} />
  );
  return card ? <Card title={heading}>{body}</Card> : body;
}
