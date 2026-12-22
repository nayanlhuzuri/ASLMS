"use client";

/**
 * An AI summary as the portal draws it (design similar-and-summaries-portal, decisions 4 to 10), shared by the AI
 * Summary tab and the block under "What the Order Says":
 * - the AI label strip, always first: the "AI" badge, the server's `label` in bold, the state's badge, the fixed line,
 *   and "Versions (n)" when there is more than one;
 * - the facts line (written, orders read, model in mono) with "Orders Not Read for This Summary (n)";
 * - the parts under the server's headings, each sentence a list item whose `[S#]` markers are citation buttons;
 * - the shortened note when ASLMS left out history sentences to keep a case summary to its length (design
 *   summaries-long-cases, decision 6), then the removal block with the server's line as written;
 * - every state in words (`T.summaries.states`), never its code; a failed request's notice above whatever the state
 *   draws; the request's refusals in words (`SUMMARY_ERRORS`).
 *
 * `useSummary` reads the summary and asks for it once per visit when the subject's rule says so (decisions 4 and 10);
 * only the AI Summary tab polls, every 15 s while it is being written, and never in the background.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";

import { Badge, Button, EmptyState, ErrorBanner, Loading, Notice } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import type { AiSummary, AiSummaryItem, AiSummaryVersion } from "@/lib/api/types";
import { markers } from "@/lib/assistant";
import { formatDateTime } from "@/lib/format";
import { SUMMARY_ERRORS, T } from "@/lib/messages";
import { casePath } from "@/lib/refs";
import {
  citationsOf,
  citedPage,
  failedSinceVersion,
  itemIndex,
  leftOutDate,
  leftOutReason,
  markerAria,
  markerWords,
  pollInterval,
  removedCount,
  shouldRequest,
  type Subject,
  type SummaryCitation,
} from "@/lib/summaries";

import s from "./summaries.module.css";
import { SummarySource, type OpenSource } from "./SummarySource";

const S = T.summaries;

export function summaryKey(base: string) {
  return ["summaries", base] as const;
}

/**
 * The summary of a case or an order, and the one request of the visit (decisions 4 and 10). The POST's answer replaces
 * the GET's data (the same body); 409 `summaries_off` reads the GET again, which then shows `paused`; any other refusal
 * is kept to be shown in words while the version on screen stays.
 */
export function useSummary(base: string, subject: Subject, { enabled = true, poll = false } = {}) {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: summaryKey(base),
    queryFn: () => api<AiSummary>(base),
    enabled,
    retry: false,
    refetchInterval: poll ? (q) => pollInterval(q.state.data) : false,
    refetchIntervalInBackground: false,
  });
  const request = useMutation({
    mutationFn: () => api<AiSummary>(`${base}/request`, { method: "POST" }),
    onSuccess: (out) => queryClient.setQueryData(summaryKey(base), out),
    onError: (err) => {
      if (err instanceof ApiError && err.code === "summaries_off") void queryClient.invalidateQueries({ queryKey: summaryKey(base) });
    },
  });
  const asked = useRef(false);
  const { mutate } = request;
  useEffect(() => {
    // `enabled` too: an older version shares the cached summary but asks for nothing (decision 8)
    if (!enabled || asked.current || !shouldRequest(query.data, subject)) return;
    asked.current = true;
    mutate();
  }, [enabled, query.data, subject, mutate]);
  const refused = request.error instanceof ApiError && request.error.code === "summaries_off" ? null : request.error;
  return { query, sending: request.isPending, requestError: refused };
}

/** The "AI" badge, the server's label, the state's badge, the fixed line; `extra` on the head line (Versions).
 * Design precedent-notes-portal, decision 10: `line` replaces the summaries' fixed line (a precedent note's own). */
export function LabelStrip({ label, badge, extra, line }: { label: string; badge?: ReactNode; extra?: ReactNode; line?: string }) {
  return (
    <div className={s.strip} data-ui="ai-label-strip">
      <div className={s.stripHead}>
        <Badge tone="info">{S.aiBadge}</Badge>
        <strong>{label}</strong>
        {badge}
        {extra}
      </div>
      <p className={s.stripLine}>{line ?? S.fixedLine}</p>
    </div>
  );
}

/** One sentence: its text with each `[S#]` marker a citation button (decision 7). */
function Sentence({
  item,
  n,
  citations,
  subject,
  caseRef,
  onOpen,
}: {
  item: AiSummaryItem;
  n: number;
  citations: Map<string, SummaryCitation>;
  subject: Subject;
  caseRef: string;
  onOpen: (open: OpenSource) => void;
}) {
  return (
    <li>
      {markers(item.text).map((seg, i) => {
        if (!seg.label) return <Fragment key={i}>{seg.text}</Fragment>;
        const c = citations.get(seg.label);
        // the server removes a marker without a citation; this is a guard, not a path
        if (!c) {
          return (
            <span key={i} className={s.unknownMarker}>
              {seg.text}
            </span>
          );
        }
        const words = markerWords(c, item, subject);
        if (c.kind === "case_details") {
          return (
            <Link key={i} className={s.cite} href={casePath(caseRef, "details")} aria-label={markerAria(c, words)}>
              {words}
            </Link>
          );
        }
        return (
          <button
            key={i}
            type="button"
            className={s.cite}
            aria-label={markerAria(c, words)}
            data-changed={c.text_changed ? "" : undefined}
            onClick={() => onOpen({ citation: c, n, page: citedPage(item, c) })}
          >
            {words}
            {c.text_changed ? <span className={s.changedDot} aria-hidden="true" /> : null}
          </button>
        );
      })}
    </li>
  );
}

/** The removal block (decision 5): the title from the server's exact line, the line as written, the fixed line.
 * Design precedent-notes-portal, decision 12: with `title` and `lines` (a precedent entry's fields, each "{Field}: {the
 * server's line}") the block shows them in place of the one line, then the fixed line. */
export function SummaryRemoved({ line = "", title, lines }: { line?: string; title?: string; lines?: string[] }) {
  const n = title ? null : removedCount(line);
  return (
    <div className={s.removed} role="note" data-ui="removed-sentences">
      <svg className={s.removedIcon} aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6">
        <circle cx="8" cy="8" r="6.5" />
        <path d="M8 7.2v4M8 4.6v.2" strokeLinecap="round" />
      </svg>
      <div>
        {title ? <b>{title}</b> : n !== null ? <b>{T.assistant.removedTitle(n)}</b> : null}
        {lines ? lines.map((l) => <p key={l}>{l}</p>) : <p>{line}</p>}
        {title || n !== null ? <p>{S.removedFixed}</p> : null}
      </div>
    </div>
  );
}

/** Design summaries-long-cases, decision 6: the history sentences ASLMS left out to keep the summary to its length, in
 * the removal block's look; on the case, the link to the Orders tab. */
export function SummaryShortened({ n, caseRef, subject }: { n: number; caseRef: string; subject: Subject }) {
  return (
    <div className={s.removed} role="note" data-ui="summary-shortened">
      <svg className={s.removedIcon} aria-hidden="true" width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6">
        <circle cx="8" cy="8" r="6.5" />
        <path d="M8 7.2v4M8 4.6v.2" strokeLinecap="round" />
      </svg>
      <div>
        <b>{T.assistant.shortenedTitle(n)}</b>
        <p>{T.assistant.shortenedText}</p>
        {subject === "case" ? (
          <p>
            <Link href={casePath(caseRef, "orders")}>{S.states.openOrders}</Link>
          </p>
        ) : null}
      </div>
    </div>
  );
}

/**
 * One version: the facts line, the orders left out, the parts with their citations, the shortened note and the
 * removal block; for a
 * withheld version the server's words and, on the case, the link to the Orders tab. `base` is the summary's API path.
 */
export function VersionBody({
  version,
  subject,
  caseRef,
  base,
  level = 3,
}: {
  version: AiSummaryVersion;
  subject: Subject;
  caseRef: string;
  base: string;
  /** the parts' heading level: h3 on the tab, h4 under "What the Order Says" */
  level?: 3 | 4;
}) {
  const [open, setOpen] = useState<OpenSource | null>(null);
  const [shown, setShown] = useState(false);
  if (version.outcome === "withheld") {
    return (
      <div className={s.summary}>
        <p className={s.line}>{version.withheld_text}</p>
        {subject === "case" ? <Link href={casePath(caseRef, "orders")}>{S.states.openOrders}</Link> : null}
      </div>
    );
  }
  const citations = citationsOf(version);
  const H = level === 3 ? "h3" : "h4";
  return (
    <div className={s.summary}>
      <p className={s.facts}>
        <span>{S.written(formatDateTime(version.written_at))}</span>
        {subject === "case" ? (
          <>
            <span aria-hidden="true">·</span>
            <span>{S.fromOrders(version.orders_given, version.orders_total)}</span>
          </>
        ) : null}
        <span aria-hidden="true">·</span>
        <span>
          {S.modelWord} <code className="mono">{version.model}</code>
        </span>
      </p>
      {subject === "case" && version.orders_given < version.orders_total && version.left_out.length > 0 ? (
        <details className={s.leftOut}>
          <summary>{S.leftOutButton(version.left_out.length)}</summary>
          <ul>
            {version.left_out.map((o, i) => (
              <li key={`${o.order_id ?? ""}-${i}`}>
                {leftOutDate(o.order_date)}: {leftOutReason(o.reason)}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {version.parts.map((p, pi) => (
        <section key={p.key} className={s.part} aria-label={p.heading}>
          <H>{p.heading}</H>
          <ul className={s.items}>
            {p.items.map((item, ii) => (
              <Sentence
                key={ii}
                item={item}
                n={itemIndex(version.parts, pi, ii)}
                citations={citations}
                subject={subject}
                caseRef={caseRef}
                onOpen={(o) => {
                  setOpen(o);
                  setShown(true);
                }}
              />
            ))}
          </ul>
        </section>
      ))}
      {version.shortened > 0 ? <SummaryShortened n={version.shortened} caseRef={caseRef} subject={subject} /> : null}
      {version.removed_note ? <SummaryRemoved line={version.removed_note} /> : null}
      <SummarySource open={shown} onClose={() => setShown(false)} caseRef={caseRef} base={base} versionId={version.id} source={open} />
    </div>
  );
}

/** The state's badge in the label strip (decision 6). */
function stateBadge(state: AiSummary["state"], held: boolean): ReactNode {
  if (state === "refreshing") return <Badge tone="warning">{S.states.refreshingBadge}</Badge>;
  if (state === "out_of_date") return <Badge tone="warning">{S.states.outOfDateBadge}</Badge>;
  if (state === "paused" && held) return <Badge>{S.states.switchedOffBadge}</Badge>;
  return null;
}

/**
 * The summary in its state (decision 6; the order's words, decision 9). `sending` while the visit's request is on its
 * way; `requestError` its refusal; `extra` beside the label (Versions). Returns null where nothing is drawn (an order
 * summary that is switched off with no version).
 */
export function SummaryView({
  data,
  subject,
  caseRef,
  base,
  sending = false,
  requestError = null,
  extra,
}: {
  data: AiSummary;
  subject: Subject;
  caseRef: string;
  base: string;
  sending?: boolean;
  requestError?: unknown;
  extra?: ReactNode;
}) {
  const words = subject === "case" ? S.states : { ...S.states, ...S.orderStates };
  const v = data.summary ?? null;
  const failed = data.request?.state === "failed" && failedSinceVersion(data);
  if (data.state === "paused" && !v) {
    if (subject === "order") return null;
    return <EmptyState title={S.states.pausedEmptyTitle}>{S.states.pausedEmptyText}</EmptyState>;
  }
  const failedNotice = failed && data.request?.message ? <Notice tone="warning">{data.request.message}</Notice> : null;
  const error = <ErrorBanner error={requestError} messages={SUMMARY_ERRORS} />;
  const strip = <LabelStrip label={data.label} badge={stateBadge(data.state, !!v)} extra={extra} />;
  const writing = data.state === "writing" || (data.state === "none" && !requestError && !failed);
  if (writing || (data.state === "none" && sending)) {
    return (
      <div className={s.summary} data-state={data.state}>
        <LabelStrip label={data.label} />
        {failedNotice}
        {error}
        <Notice>{words.writingNotice}</Notice>
        <Loading lines={subject === "case" ? 3 : 1} />
      </div>
    );
  }
  if (data.state === "none" || !v) {
    return (
      <div className={s.summary} data-state={data.state}>
        <LabelStrip label={data.label} />
        {failedNotice}
        {error}
        <p className={s.line}>{words.noneLine}</p>
      </div>
    );
  }
  const line =
    data.state === "refreshing" ? words.refreshingLine : data.state === "out_of_date" ? words.outOfDateLine : data.state === "paused" ? S.states.pausedLine : null;
  return (
    <div className={s.summary} data-state={data.state}>
      {strip}
      {failedNotice}
      {error}
      {line ? <p className={s.line}>{line}</p> : null}
      <VersionBody version={v} subject={subject} caseRef={caseRef} base={base} level={subject === "case" ? 3 : 4} />
    </div>
  );
}

/** "Versions (n)", only when there is more than one (decision 5). The default size: it stands on the label strip's
 * head line, not in a row, and a phone wants 36 px there (the screen check's size rule, portal-ui-polish decision 14). */
export function VersionsButton({ count, onOpen }: { count: number; onOpen: () => void }) {
  if (count <= 1) return null;
  return (
    <Button variant="secondary" onClick={onOpen}>
      {S.versionsButton(count)}
    </Button>
  );
}
