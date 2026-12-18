"use client";

/**
 * One entry of a precedent note (design precedent-notes-portal, decision 12), an `article` headed by an `h4`:
 * - the heading from held data only, never from the model: the case number (a link to the case when the reader may open
 *   it, else "Court Record Only"), the case type, the order's kind and date and the judge, and "Against the State (Read
 *   by Rule)"; the outcome is the group's heading; the server's `heading` string is the copy text's, not drawn;
 * - the same order in other orders, with their case numbers;
 * - Holding, Reasoning in Brief and Directions to the State, each `[k]` a citation button (decision 13); a field left
 *   out by the checks shows the server's line; a withheld entry shows its line only;
 * - the removal block with each field's line, the rule facts with their pages, the text-changed note;
 * - "Open the Order" (or "View the Court Record"), secondary, at the end.
 */
import Link from "next/link";
import { Fragment } from "react";

import { TextChangedNote } from "@/components/assistant/PassageView";
import { SummaryRemoved } from "@/components/summaries/SummaryBlock";
import { Badge, Notice } from "@/components/ui";
import type { PrecedentCitation, PrecedentEntry as Entry } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { ENTRY_FIELDS, entryText, markerAria, markerWords, noteMarkers, type EntryField } from "@/lib/precedent";
import { casePath } from "@/lib/refs";

import s from "./precedent.module.css";
import { OrderActions, type OrderLinks } from "./PrecedentSource";

const P = T.precedent;

/** A field's text with its `[k]` markers as citation buttons (decision 13). */
function Marked({
  text,
  seq,
  citations,
  onOpen,
}: {
  text: string;
  seq: number;
  citations: readonly PrecedentCitation[];
  onOpen: (c: PrecedentCitation) => void;
}) {
  return (
    <>
      {noteMarkers(text, seq, citations).map((seg, i) =>
        seg.citation ? (
          <button
            key={i}
            type="button"
            className={s.cite}
            aria-label={markerAria(seg.citation)}
            data-changed={seg.citation.text_changed ? "" : undefined}
            onClick={() => onOpen(seg.citation!)}
          >
            {markerWords(seg.citation)}
            {seg.citation.text_changed ? <span className={s.changedDot} aria-hidden="true" /> : null}
          </button>
        ) : (
          <Fragment key={i}>{seg.text}</Fragment>
        ),
      )}
    </>
  );
}

/** The heading's muted line: case type · "{Form} of {date}" · judge. */
export function entryMeta(e: Pick<Entry, "case" | "order">): string {
  const form = labelFor(P.forms, e.order.form);
  const when = e.order.date ? P.formOf(form, formatDate(e.order.date)) : `${form} · ${P.dateNotKnown}`;
  return [e.case.case_type, when, e.order.judge].filter(Boolean).join(" · ");
}

export function PrecedentEntry({
  entry: e,
  citations,
  links,
  onOpen,
}: {
  entry: Entry;
  citations: readonly PrecedentCitation[];
  /** the ways to the order (decision 14) */
  links: OrderLinks;
  onOpen: (c: PrecedentCitation, e: Entry) => void;
}) {
  const caseNo = e.case.case_no ?? P.caseNotKnown;
  const written = e.state === "written";
  const text = entryText(e);
  const withheld = new Set(e.fields_withheld ?? []);
  const shown: { field: EntryField; value: React.ReactNode }[] = [];
  if (written) {
    for (const f of ENTRY_FIELDS) {
      const value = text.fields[f];
      if (withheld.has(f)) {
        shown.push({ field: f, value: <span className={s.leftOutLine}>{e.left_out_line}</span> });
      } else if (value) {
        shown.push({ field: f, value: <Marked text={value} seq={e.seq} citations={citations} onOpen={(c) => onOpen(c, e)} /> });
      } else if (f === "directions" && e.directions_line) {
        shown.push({ field: f, value: <span className={s.leftOutLine}>{e.directions_line}</span> });
      }
    }
  }
  const facts = e.rule_facts;
  const hasFacts = !!facts.outcome_text || facts.directions.length > 0;
  return (
    <article className={s.entry} aria-label={P.entryAria(caseNo)} data-ui="precedent-entry">
      <div className={s.entryHead}>
        <h4>
          {e.case.ref_no ? (
            <Link className="cno" href={casePath(e.case.ref_no)}>
              {caseNo}
            </Link>
          ) : (
            <>
              <span className="cno">{caseNo}</span>
              <Badge>{P.courtRecordOnly}</Badge>
            </>
          )}
          {e.order.against_state ? <Badge tone="warning">{P.againstStateBadge}</Badge> : null}
        </h4>
        <p className={s.meta}>{entryMeta(e)}</p>
        {e.same_order.count > 0 ? (
          <p className={s.meta}>
            {P.sameOrder(e.same_order.count)}
            {e.same_order.case_nos.length > 0 ? (
              <>
                : <span className="cno">{e.same_order.case_nos.join(", ")}</span>
              </>
            ) : null}
          </p>
        ) : null}
      </div>
      {e.text_changed ? <TextChangedNote line={P.entryChangedLine} /> : null}
      {written ? (
        shown.length > 0 ? (
          <dl className={s.fields}>
            {shown.map(({ field, value }) => (
              <div key={field}>
                <dt>{P.fields[field]}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
        ) : null
      ) : (
        <Notice>{e.withheld_line}</Notice>
      )}
      {text.removed.length > 0 ? (
        <SummaryRemoved title={P.removedTitle(text.total)} lines={text.removed.map((r) => P.removedLine(P.fields[r.field]!, r.line))} />
      ) : null}
      {hasFacts ? (
        <div className={s.ruleFacts}>
          <h5>{P.ruleFactsHeading}</h5>
          {facts.outcome_text ? (
            <p>
              {P.outcomeFact(facts.outcome_text)}
              {facts.outcome_page ? <span className={s.page}> · {P.pageN(facts.outcome_page)}</span> : null}
            </p>
          ) : null}
          {facts.directions.length > 0 ? (
            <ul>
              {facts.directions.map((d, i) => (
                <li key={i}>
                  {d.text}
                  {d.page ? <span className={s.page}> · {P.pageN(d.page)}</span> : null}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
      <div className={s.actions}>
        <OrderActions links={links} primary={false} />
      </div>
    </article>
  );
}
