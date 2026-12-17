"use client";

/**
 * "Show the Passage" of a similar case (design similar-and-summaries-portal, decision 13): the kit `Dialog` "Matching
 * Passage: {case number}" with the passage's facts (Kind, Part, Page) and the whole page from `GET
 * /cases/{ref}/similar/{case_id}/passage`, headed "The Matching Passage", with the 404 and "Text Has Changed" handling
 * of the passage view. Its primary opens the order: for a case the reader may open, with `documents.view`, "Open the
 * Order" at the page in a new tab with "Open the Case" beside it; otherwise "View the Court Record", the court-record
 * view anchored on the focus case (`?similar_of=`), in the same tab. The Assistant's own `sourceLink` rule.
 */
import Link from "next/link";

import { PassageFrom } from "@/components/assistant/PassageView";
import { fileUrl } from "@/components/case/Orders";
import { Button, buttonClass, Dialog, KvList } from "@/components/ui";
import type { SimilarCase } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatNumber } from "@/lib/format";
import { T } from "@/lib/messages";
import { apiCasePath, casePath, refPath } from "@/lib/refs";

import { courtRecordHref, similarName } from "./SimilarTable";
import s from "./similar.module.css";

const M = T.similar;
const S = T.summaries;

export function SimilarPassage({
  open,
  onClose,
  caseRef,
  row,
  documents,
}: {
  open: boolean;
  onClose: () => void;
  /** the focus case */
  caseRef: string;
  row: SimilarCase | null;
  documents: boolean;
}) {
  if (!row || !row.passage) return null;
  const p = row.passage;
  const name = similarName(row);
  const items: [string, string][] = [];
  if (p.form) items.push([S.kind, labelFor(T.assistant.filters.forms, p.form)]);
  if (p.part) items.push([S.part, labelFor(T.os.parts, p.part)]);
  if (p.page) items.push([M.page, formatNumber(p.page)]);
  const openable = row.can_open && !!row.ref_no && documents;
  return (
    <Dialog
      open={open}
      title={M.passageTitle(name)}
      onClose={onClose}
      footer={
        <>
          <Button variant="secondary" onClick={onClose}>
            {M.close}
          </Button>
          {openable ? (
            // one group on the right, wrapping on a phone: the kit Dialog's footer holds Close and one right-hand item
            <div className={s.footActions}>
              <Link className={buttonClass("secondary")} href={casePath(row.ref_no!)}>
                {M.openCase}
              </Link>
              <a
                className={buttonClass("primary")}
                href={`${fileUrl(row.ref_no!, p.order_id, "inline")}${p.page ? `#page=${p.page}` : ""}`}
                target="_blank"
                rel="noopener noreferrer"
              >
                {M.openOrder}
              </a>
            </div>
          ) : (
            <Link className={buttonClass("primary")} href={courtRecordHref(p.order_id, { similarOf: refPath(caseRef) })}>
              {M.viewCourtRecord}
            </Link>
          )}
        </>
      }
    >
      <div className={s.dialogBody} data-ui="similar-passage">
        {items.length ? <KvList items={items} /> : null}
        {open ? (
          <PassageFrom
            url={`${apiCasePath(caseRef)}/similar/${encodeURIComponent(row.case_id)}/passage`}
            queryKey={["similar", "passage", refPath(caseRef), row.case_id]}
            heading={M.passageHeading}
          />
        ) : null}
      </div>
    </Dialog>
  );
}
