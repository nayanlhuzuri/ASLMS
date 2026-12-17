"use client";

/**
 * The Source dialog of an AI summary's citation (design similar-and-summaries-portal, decision 7): the title "Source
 * {label}: Order Dated {date}", the facts (Kind, Part, Paragraphs, Pages), the passage the sentence cites on its page
 * (`GET …/summary/versions/{id}/sources/{label}/passage?ref={n}`, read once per version, label and sentence), "Text Has
 * Changed" in place of the page, the line for a passage that cannot be shown, and the primary "Open the Order" at the
 * page with `documents.view` (the Orders tab's own rule; the file route checks again). Court-derived text, not audited.
 */
import { buttonClass, Button, Dialog, KvList } from "@/components/ui";
import { PassageFrom, TextChangedNote } from "@/components/assistant/PassageView";
import { fileUrl } from "@/components/case/Orders";
import { useMe } from "@/lib/api/hooks";
import { can } from "@/lib/can";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import type { SummaryCitation } from "@/lib/summaries";

import s from "./summaries.module.css";

const S = T.summaries;

export interface OpenSource {
  citation: SummaryCitation;
  /** the sentence's position among the version's items (the route's `ref`) */
  n: number;
  /** the page the sentence cites */
  page: number | null;
}

/** The API path of a summary: the case's, or one order's. */
export function summaryBase(apiCase: string, orderId?: string | null): string {
  return orderId ? `${apiCase}/orders/${encodeURIComponent(orderId)}/summary` : `${apiCase}/summary`;
}

export function SummarySource({
  open,
  onClose,
  caseRef,
  base,
  versionId,
  source,
}: {
  open: boolean;
  onClose: () => void;
  caseRef: string;
  /** the summary's API path (`summaryBase`) */
  base: string;
  versionId: string;
  source: OpenSource | null;
}) {
  const me = useMe();
  if (!source) return null;
  const c = source.citation;
  const date = c.order_date ? formatDate(c.order_date) : S.dateNotKnown;
  const page = source.page ?? c.page ?? null;
  const items: [string, string][] = [];
  if (c.form) items.push([S.kind, labelFor(T.assistant.filters.forms, c.form)]);
  if (c.part) items.push([S.part, labelFor(T.os.parts, c.part)]);
  if (c.paragraphs?.length) items.push([S.paragraphs, S.range(c.paragraphs[0]!, c.paragraphs[c.paragraphs.length - 1]!)]);
  if (c.page) items.push([S.pages, S.range(c.page, c.page_to ?? c.page)]);
  const openable = can(me.data, "documents.view") && !!c.order_id;
  const url = `${base}/versions/${encodeURIComponent(versionId)}/sources/${encodeURIComponent(c.label)}/passage`;
  return (
    <Dialog
      open={open}
      title={S.sourceTitle(c.label, date)}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {S.close}
          </Button>
          {openable ? (
            <a
              className={buttonClass("primary")}
              href={`${fileUrl(caseRef, c.order_id!, "inline")}${page ? `#page=${page}` : ""}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {S.openOrder}
            </a>
          ) : null}
        </>
      }
    >
      <div className={s.sourceBody} data-ui="summary-source">
        {items.length ? <KvList items={items} /> : null}
        {c.text_changed ? (
          <section aria-label={S.passageHeading}>
            <h3>{S.passageHeading}</h3>
            <TextChangedNote line={S.textChangedLine} />
          </section>
        ) : open ? (
          <PassageFrom
            url={url}
            query={{ ref: source.n }}
            queryKey={["summaries", "passage", base, versionId, c.label, source.n]}
            heading={S.passageHeading}
            changedLine={S.textChangedLine}
          />
        ) : null}
      </div>
    </Dialog>
  );
}
