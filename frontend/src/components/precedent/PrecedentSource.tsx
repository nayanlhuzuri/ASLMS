"use client";

/**
 * The source dialog of a precedent note's citation (design precedent-notes-portal, decisions 13 and 14): the title
 * "Source {k}: {case_no}", the facts (Kind, Order Dated, Pages), the passage the sentence cites on its page (`GET
 * /assistant/precedent-notes/{id}/versions/{n}/citations/{k}/passage`, read once per note, version and citation), the
 * "Text Has Changed" note in place of the page, the line for a passage that cannot be shown, and the way to the order:
 * the case's own order file at the page with "Open the Case" when the reader may open the case and holds
 * `documents.view`, else "View the Court Record" with the version's id as the court-record view's anchor. Court-public
 * text; the passage is not audited, opening the order or the court record is (by the server).
 */
import Link from "next/link";

import { PassageFrom, TextChangedNote } from "@/components/assistant/PassageView";
import { fileUrl } from "@/components/case/Orders";
import { buttonClass, Button, Dialog, KvList } from "@/components/ui";
import { useMe } from "@/lib/api/hooks";
import type { PrecedentCitation, PrecedentEntry, PrecedentVersion } from "@/lib/api/types";
import { can } from "@/lib/can";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { casePath } from "@/lib/refs";

import s from "./precedent.module.css";

const P = T.precedent;

export interface OrderLinks {
  /** the case's own order file in a new tab, with "Open the Case" beside it */
  own: { file: string; caseHref: string } | null;
  /** the court-record view of the order, anchored on the version */
  record: string | null;
}

/** Decision 14: the Assistant's own `sourceLink` rule for a precedent entry's order at `page`. */
export function orderLinks(
  entry: Pick<PrecedentEntry, "case" | "order">,
  version: Pick<PrecedentVersion, "id">,
  documents: boolean,
  page: number | null | undefined,
): OrderLinks {
  if (entry.case.ref_no && documents) {
    return {
      own: { file: `${fileUrl(entry.case.ref_no, entry.order.id, "inline")}#page=${page && page > 0 ? page : 1}`, caseHref: casePath(entry.case.ref_no) },
      record: null,
    };
  }
  return {
    own: null,
    record: `/assistant/orders/${encodeURIComponent(entry.order.id)}?precedent_version=${encodeURIComponent(version.id)}`,
  };
}

/** The open links of an order, the primary one last (`primary`: the dialog's; the entry's are secondary). */
export function OrderActions({ links, primary }: { links: OrderLinks; primary: boolean }) {
  const main = primary ? "primary" : "secondary";
  if (links.own) {
    return (
      <>
        <Link className={buttonClass("secondary")} href={links.own.caseHref}>
          {P.openCase}
        </Link>
        <a className={buttonClass(main)} href={links.own.file} target="_blank" rel="noopener noreferrer">
          {P.openOrder}
        </a>
      </>
    );
  }
  if (links.record) {
    return (
      <Link className={buttonClass(main)} href={links.record}>
        {P.viewCourtRecord}
      </Link>
    );
  }
  return null;
}

export function passageUrl(noteId: string, version: number, k: number): string {
  return `/assistant/precedent-notes/${encodeURIComponent(noteId)}/versions/${version}/citations/${k}/passage`;
}

export function PrecedentSource({
  open,
  onClose,
  noteId,
  version,
  source,
}: {
  open: boolean;
  onClose: () => void;
  noteId: string;
  version: PrecedentVersion;
  source: { citation: PrecedentCitation; entry: PrecedentEntry } | null;
}) {
  const me = useMe();
  if (!source) return null;
  const { citation: c, entry } = source;
  const caseNo = c.case_no ?? P.caseNotKnown;
  const items: [string, string][] = [
    [P.kind, labelFor(T.assistant.filters.forms, c.form)],
    [P.orderDated, c.order_date ? formatDate(c.order_date) : P.dateNotKnown],
  ];
  if (c.page) items.push([P.pages, P.pagesValue(c.page, c.page_to ?? c.page)]);
  const links = orderLinks(entry, version, can(me.data, "documents.view"), c.page);
  return (
    <Dialog
      open={open}
      title={P.sourceTitle(c.k, caseNo)}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {P.close}
          </Button>
          {/* the two ways to the order wrap together, so three buttons never pass a phone's edge */}
          <div className={s.footActions}>
            <OrderActions links={links} primary />
          </div>
        </>
      }
    >
      <div className={s.sourceBody} data-ui="precedent-source">
        <KvList items={items} />
        {c.text_changed ? (
          <section aria-label={P.passageHeading}>
            <h3>{P.passageHeading}</h3>
            <TextChangedNote line={P.passageChangedLine} />
          </section>
        ) : open ? (
          <PassageFrom
            url={passageUrl(noteId, version.version, c.k)}
            queryKey={["assistant", "precedent-passage", noteId, version.version, c.k]}
            heading={P.passageHeading}
            changedLine={P.passageChangedLine}
          />
        ) : null}
      </div>
    </Dialog>
  );
}
