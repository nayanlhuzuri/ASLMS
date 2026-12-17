"use client";

/**
 * The AI summary of a judgment or a final order, under the rule-read facts of "What the Order Says" (design
 * similar-and-summaries-portal, decisions 9 and 10). It is read when the disclosure is opened (the disclosure already
 * loads lazily), only for a reader for whom `showsAssistant` holds; "What the Order Says" itself is only served to a
 * reader who may open the PDF, so the block inherits that rule. It asks for a summary once per opening, only when
 * nobody else will write it (`none` or `out_of_date`), never while it is being written, and does not poll. An order
 * read again as interim (404 `not_summarised`) and a summary switched off with no version draw nothing. "Versions (n)"
 * opens the history, whose Read shows the version inside the modal.
 */
import { useState } from "react";

import { ErrorBanner, Loading } from "@/components/ui";
import { ApiError } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import { T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { showsAssistant } from "@/lib/routes";

import { SummaryView, useSummary, VersionsButton } from "./SummaryBlock";
import { summaryBase } from "./SummarySource";
import { SummaryVersions } from "./SummaryVersions";
import s from "./summaries.module.css";

function Block({ caseRef, orderId }: { caseRef: string; orderId: string }) {
  const base = summaryBase(apiCasePath(caseRef), orderId);
  const { query, sending, requestError } = useSummary(base, "order");
  const [versionsOpen, setVersionsOpen] = useState(false);
  if (query.isPending) return <Loading lines={1} />;
  if (query.error instanceof ApiError && query.error.status === 404) return null;
  if (query.error || !query.data) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />;
  const view = (
    <SummaryView
      data={query.data}
      subject="order"
      caseRef={caseRef}
      base={base}
      sending={sending}
      requestError={requestError}
      extra={<VersionsButton count={query.data.versions} onOpen={() => setVersionsOpen(true)} />}
    />
  );
  if (query.data.state === "paused" && !query.data.summary) return null;
  return (
    <section className={s.orderBlock} aria-label={T.summaries.orderRegion} data-ui="order-summary">
      {view}
      <SummaryVersions open={versionsOpen} onClose={() => setVersionsOpen(false)} base={base} caseRef={caseRef} subject="order" />
    </section>
  );
}

export function OrderSummary({ caseRef, orderId, form }: { caseRef: string; orderId: string; form: string | null | undefined }) {
  const me = useMe();
  if (form !== "judgment" && form !== "final") return null;
  if (!showsAssistant(me.data)) return null;
  return <Block caseRef={caseRef} orderId={orderId} />;
}
