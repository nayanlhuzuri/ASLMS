"use client";

/**
 * "Read and Left Out" (design precedent-notes-portal, decision 15): a `Collapsible` after the groups, closed by default
 * and open on a `no_match` page, holding a `DataTable` of the orders read and left out in `seq` order: the case, the
 * order's kind and date, and the server's reason as written. No open link: the court-record view refuses the order of a
 * left-out entry today (row 318, advisory 2).
 */
import { Collapsible, DataTable, type Column } from "@/components/ui";
import type { PrecedentLeftOut } from "@/lib/api/types";
import { labelFor } from "@/lib/displayLabels";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";

const P = T.precedent;

export function leftOutColumns(): Column<PrecedentLeftOut>[] {
  return [
    {
      key: "case",
      header: P.leftOutCols.case,
      primary: true,
      rowHeader: true,
      cell: (r) => <span className="cno">{r.case_no ?? P.caseNotKnown}</span>,
    },
    {
      key: "order",
      header: P.leftOutCols.order,
      cell: (r) => {
        const form = labelFor(P.forms, r.form);
        return r.order_date ? P.formOf(form, formatDate(r.order_date)) : `${form} · ${P.dateNotKnown}`;
      },
    },
    { key: "why", header: P.leftOutCols.why, cell: (r) => r.reason },
  ];
}

export function LeftOut({ items, open = false }: { items: PrecedentLeftOut[]; open?: boolean }) {
  if (items.length === 0) return null;
  const rows = [...items].sort((a, b) => a.seq - b.seq);
  return (
    <div data-ui="precedent-left-out">
      <Collapsible summary={P.leftOutButton(rows.length)} defaultOpen={open}>
        <DataTable caption={P.leftOutCaption} rows={rows} rowKey={(r) => `${r.seq}`} columns={leftOutColumns()} />
      </Collapsible>
    </div>
  );
}
