"use client";

/**
 * The list of similar cases (design similar-and-summaries-portal, decisions 12 and 16), used by the Similar Cases tab
 * and Find Cases Like This: a `DataTable` in the server's order (closest first), with no sort and no search box. Case
 * (a link only when the reader may open it, else "Court Record Only"), Status, Outcome read by rule (with "Against the
 * State (Read by Rule)"), Closeness on the tab only, and the Matching Passage (the excerpt clamped to three lines on the
 * tab with "Show the Passage"; whole in Find Cases Like This, with its links opening in new tabs). No office, owner,
 * custody, stage, recommendation or next hearing of another case appears: the API carries none, and nothing here adds
 * any from another query.
 */
import Link from "next/link";

import { Badge, Button, buttonClass, DataTable, type Column } from "@/components/ui";
import { fileUrl } from "@/components/case/Orders";
import type { SimilarCase } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { casePath } from "@/lib/refs";

import s from "./similar.module.css";

const M = T.similar;

/** A similar case's name: its number, else "{case type} of {year}", else "—". */
export function similarName(r: Pick<SimilarCase, "case_no" | "case_type" | "year">): string {
  if (r.case_no) return r.case_no;
  if (r.case_type && r.year) return M.typeOfYear(r.case_type, String(r.year));
  return r.case_type ?? (r.year ? String(r.year) : "—");
}

/** The passage's place: "Order Dated {date} · {part} · Page {page}". */
export function passageWhere(p: NonNullable<SimilarCase["passage"]>): string {
  const parts = [M.orderDated(p.order_date ? formatDate(p.order_date) : T.summaries.dateNotKnown)];
  if (p.part) parts.push(labelFor(T.os.parts, p.part));
  if (p.page) parts.push(M.pageN(p.page));
  return parts.join(" · ");
}

/** The court-record view of a similar case's order (decision 13 and 16): anchored on the focus case or the search. */
export function courtRecordHref(orderId: string, anchor: { similarOf?: string; search?: string }): string {
  const q = anchor.search ? `search=${encodeURIComponent(anchor.search)}` : `similar_of=${encodeURIComponent(anchor.similarOf ?? "")}`;
  return `/assistant/orders/${encodeURIComponent(orderId)}?${q}`;
}

function CaseCell({ r, newTab }: { r: SimilarCase; newTab: boolean }) {
  const name = similarName(r);
  const sub = [r.case_type, r.category].filter(Boolean).join(" · ");
  return (
    <div className={s.cell}>
      <span className={s.caseLine}>
        {r.can_open && r.ref_no ? (
          <Link className="cno" href={casePath(r.ref_no)} {...(newTab ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
            {name}
          </Link>
        ) : (
          <>
            <span className="cno">{name}</span>
            <Badge>{M.courtRecordOnly}</Badge>
          </>
        )}
      </span>
      {sub ? <span className={s.muted}>{sub}</span> : null}
    </div>
  );
}

function StatusCell({ r }: { r: SimilarCase }) {
  if (!r.status) return <span>—</span>;
  if (r.status === "disposed") {
    return (
      <div className={s.cell}>
        <span>{r.disposal_date ? M.disposedOn(formatDate(r.disposal_date)) : labelFor(T.inbox.statuses, r.status)}</span>
        {r.disposal_nature ? <span className={s.muted}>{r.disposal_nature}</span> : null}
      </div>
    );
  }
  return <span>{labelFor(T.inbox.statuses, r.status)}</span>;
}

function OutcomeCell({ r }: { r: SimilarCase }) {
  if (!r.outcome) return <span>—</span>;
  return (
    <div className={s.cell}>
      <span>
        {labelFor(T.os.outcomes, r.outcome)} <span className={s.muted}>{M.readByRule}</span>
      </span>
      {r.outcome_against_state ? <Badge tone="warning">{M.againstState}</Badge> : null}
    </div>
  );
}

function PassageCell({
  r,
  mode,
  onShow,
  searchId,
  documents,
}: {
  r: SimilarCase;
  mode: "tab" | "search";
  onShow?: (r: SimilarCase) => void;
  searchId?: string;
  documents: boolean;
}) {
  const p = r.passage;
  if (r.matched_on === "case_details" || !p) return <span className={s.muted}>{M.matchedOnDetails}</span>;
  return (
    <div className={s.cell}>
      <span className={s.where}>{passageWhere(p)}</span>
      <p className={mode === "tab" ? `${s.excerpt} ${s.clamp}` : s.excerpt}>{p.excerpt}</p>
      {mode === "tab" && onShow ? (
        <Button variant="ghost" size="sm" aria-label={M.showPassageAria(similarName(r))} onClick={() => onShow(r)}>
          {M.showPassage}
        </Button>
      ) : null}
      {mode === "search" ? (
        <span className={s.actions}>
          {r.can_open && r.ref_no && documents ? (
            <a
              className={buttonClass("ghost", "sm")}
              href={`${fileUrl(r.ref_no, p.order_id, "inline")}${p.page ? `#page=${p.page}` : ""}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              {M.openOrder}
            </a>
          ) : !r.can_open && searchId ? (
            <a className={buttonClass("ghost", "sm")} href={courtRecordHref(p.order_id, { search: searchId })} target="_blank" rel="noopener noreferrer">
              {M.viewCourtRecord}
            </a>
          ) : null}
        </span>
      ) : null}
    </div>
  );
}

export function similarColumns({
  mode,
  onShow,
  searchId,
  documents,
}: {
  mode: "tab" | "search";
  onShow?: (r: SimilarCase) => void;
  searchId?: string;
  documents: boolean;
}): Column<SimilarCase>[] {
  const cols: Column<SimilarCase>[] = [
    { key: "case", header: M.cols.case, primary: true, rowHeader: true, cell: (r) => <CaseCell r={r} newTab={mode === "search"} /> },
    { key: "status", header: M.cols.status, cell: (r) => <StatusCell r={r} /> },
    { key: "outcome", header: M.cols.outcome, cell: (r) => <OutcomeCell r={r} /> },
  ];
  if (mode === "tab") {
    cols.push({
      key: "closeness",
      header: <span title={M.closenessHint}>{M.cols.closeness}</span>,
      label: M.cols.closeness,
      align: "right",
      cell: (r) => (typeof r.similarity === "number" ? r.similarity.toFixed(2) : "—"),
    });
  }
  cols.push({
    key: "passage",
    header: M.cols.passage,
    cell: (r) => <PassageCell r={r} mode={mode} onShow={onShow} searchId={searchId} documents={documents} />,
  });
  return cols;
}

export function SimilarTable({
  rows,
  mode,
  onShow,
  searchId,
  documents,
  caption = M.caption,
}: {
  rows: SimilarCase[];
  mode: "tab" | "search";
  onShow?: (r: SimilarCase) => void;
  /** Find Cases Like This: the search's id, the court-record view's anchor */
  searchId?: string;
  /** the reader holds `documents.view` (the Orders tab's rule for "Open the Order") */
  documents: boolean;
  caption?: string;
}) {
  return (
    <DataTable
      caption={caption}
      rows={rows}
      rowKey={(r) => r.case_id}
      columns={similarColumns({ mode, onShow, searchId, documents })}
    />
  );
}
