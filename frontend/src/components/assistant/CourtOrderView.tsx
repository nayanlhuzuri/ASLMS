"use client";

/**
 * The court-record view of a cited court order (design assistant, decision 11): `/assistant/orders/[orderId]?m=`,
 * opened from a source of the reader's own answer when the order belongs to a case they cannot open. It shows the
 * order (number, date, kind, judge) and the case's court-public facts, never the owner, custody, stage, notes,
 * documents or `ref_no`, and says "This is the court's public record. You cannot open this case in ASLMS." The order
 * opens from the assistant's file route (the API checks the citation again and records each opening). Without a
 * citation of the order in the reader's own answer the API answers 404 and the page says so.
 * Design research-index-portal, decision 13: with `s` (the cited source's label) the card "The Cited Passage" follows
 * the Order card, the same passage view as the Source dialog; without `s`, or on a 404, there is no card.
 * Design similar-and-summaries-portal, decision 18: the view also takes the anchors `search` (the reader's own Find
 * Cases Like This) and `similar_of` (a case whose Similar Cases list the order's case), passed to the view and to the
 * file links, exactly one at a time in the order `m`, `search`, `similar_of`; "The Cited Passage" shows only with `m`
 * and `s`.
 * Design precedent-notes-portal, decision 14: `precedent_version` (the version id of the reader's own precedent note
 * that cites the order) is the fourth anchor, after `similar_of`; it shows no "Cited Passage" card (the passage was just
 * read in the source dialog).
 */
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Card, DefinitionList, EmptyState, ErrorBanner, HearingDate, Loading, Notice, PageHeader, buttonClass } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import type { AssistantCourtOrderView } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { casePath } from "@/lib/refs";
import { labelFor } from "@/lib/displayLabels";

import s from "./assistant.module.css";
import { CitedPassage } from "./PassageView";

const A = T.assistant;
const F = A.facts;

function list(values: string[]): string {
  return values.length ? values.join("; ") : "—";
}

/** The one anchor of the view (decision 18): `message`, else `search`, else `similar_of`, else `precedent_version`
 * (design precedent-notes-portal, decision 14); null without any. */
export function courtOrderAnchor(a: {
  messageId?: string | null;
  search?: string | null;
  similarOf?: string | null;
  precedentVersion?: string | null;
}): Record<string, string> | null {
  if (a.messageId) return { message: a.messageId };
  if (a.search) return { search: a.search };
  if (a.similarOf) return { similar_of: a.similarOf };
  if (a.precedentVersion) return { precedent_version: a.precedentVersion };
  return null;
}

export function CourtOrderView({
  orderId,
  messageId,
  sourceLabel = null,
  search = null,
  similarOf = null,
  precedentVersion = null,
}: {
  orderId: string;
  messageId: string | null;
  sourceLabel?: string | null;
  search?: string | null;
  similarOf?: string | null;
  precedentVersion?: string | null;
}) {
  const anchor = courtOrderAnchor({ messageId, search, similarOf, precedentVersion });
  const anchorQuery = anchor ? new URLSearchParams(anchor).toString() : "";
  const query = useQuery({
    queryKey: ["assistant", "court-order", orderId, anchorQuery],
    queryFn: () =>
      api<AssistantCourtOrderView>(`/assistant/court-orders/${encodeURIComponent(orderId)}`, {
        query: anchor ?? undefined,
      }),
    enabled: !!anchor,
  });
  if (!anchor || (query.error instanceof ApiError && query.error.status === 404)) {
    return (
      <div className="stack">
        <PageHeader title={A.courtRecord} />
        <EmptyState>{A.notCited}</EmptyState>
      </div>
    );
  }
  if (query.isPending) return <Loading />;
  if (query.error || !query.data) return <ErrorBanner error={query.error} onRetry={() => query.refetch()} />;
  const { order, case: c, case_visible } = query.data;
  const file = (disposition: "inline" | "attachment") =>
    `/api/backend/assistant/court-orders/${encodeURIComponent(order.id)}/file?${anchorQuery}&disposition=${disposition}`;
  return (
    <div className="stack">
      <PageHeader
        title={A.courtRecordTitle(c.case_no_text ?? c.cnr ?? A.courtRecord)}
        titleClassName={c.case_no_text ? "cno" : "mono"}
        subtitle={`${labelFor(A.orderKinds, order.kind)} · ${formatDate(order.order_date)}`}
        actions={
          <>
            {case_visible && c.cnr ? (
              <Link className={buttonClass("secondary")} href={casePath(c.cnr)}>
                {A.openCase}
              </Link>
            ) : null}
            <a className={buttonClass("secondary")} href={file("attachment")}>
              {A.downloadOrder}
            </a>
          </>
        }
        primary={
          <a className={buttonClass("primary")} href={file("inline")} target="_blank" rel="noopener noreferrer">
            {A.openOrder}
          </a>
        }
      />
      {!case_visible ? <Notice>{A.courtRecordNotice}</Notice> : null}
      <div className={s.facts}>
        <Card title={A.order}>
          <DefinitionList
            items={[
              [F.orderNo, order.order_no],
              [F.orderDate, formatDate(order.order_date)],
              [F.kind, labelFor(A.orderKinds, order.kind)],
              [F.judge, order.judge],
            ]}
          />
        </Card>
        <Card title={A.courtRecord}>
          <DefinitionList
            items={[
              [F.caseNo, c.case_no_text ? <span className="cno">{c.case_no_text}</span> : null],
              [F.cnr, c.cnr ? <span className="mono">{c.cnr}</span> : null],
              [F.filingNo, c.filing_no_text],
              [F.court, c.court],
              [F.bench, c.bench],
              [F.caseType, c.case_type],
              [F.year, c.year],
              [F.status, c.status ? (labelFor(T.inbox.statuses, c.status)) : null],
              [F.parties, list(c.parties)],
              [F.advocates, list(c.advocates)],
              [F.acts, list(c.acts)],
              [F.lastHearing, formatDate(c.last_hearing_date)],
              [F.nextHearing, c.next_hearing ? <HearingDate key="n" next={c.next_hearing} status={c.status} /> : formatDate(c.next_hearing_date)],
            ]}
          />
        </Card>
      </div>
      {sourceLabel && messageId ? <CitedPassage messageId={messageId} label={sourceLabel} card orderId={orderId} /> : null}
    </div>
  );
}
