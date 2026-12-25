"use client";

/**
 * One generic renderer for every report (design portal-reports, decision 7): the header and the sections are drawn
 * from the JSON alone, so a column added on the server appears without a portal change. Cells by `kind`; `null` as
 * "—"; the totals row in `<tfoot>`; the section note; the truncated line; wide tables in a keyboard-scrollable region
 * with a sticky first column (`data-scroll-x`: the browser check of design portal-ui-polish allows it to scroll). Rows that name a case (they carry `ref_no`, only cases the caller may open) link the
 * case number to the case page and are paged by 50 in the browser. Nothing beyond what the API sent is shown.
 * Find in This Report filters every section's rows in the browser on the cell texts as shown, and hides the totals
 * row while set; each column header sorts its section in the browser (design list-search, decision 22). Neither
 * touches the downloads, which stay the whole report.
 */
import Link from "next/link";
import { useState, type ReactNode } from "react";

import {
  EmptyState,
  ListCount,
  ListSearch,
  ListToolbar,
  NoMatches,
  Notice,
  numCell,
  OrderLine,
  Pagination,
  SortHeader,
  type SortOption,
  useOfficeName,
} from "@/components/ui";
import u from "@/components/ui/data.module.css";
import type { Report, ReportDepartment, ReportSection } from "@/lib/api/types";
import { formatDateTime, formatNumber } from "@/lib/format";
import { matchesWords, searchShown } from "@/lib/listSearch";
import { T } from "@/lib/messages";
import { PAGE } from "@/lib/params";
import { sortRows, type SortState, type SortType } from "@/lib/sort";
import { useKeyedOffset } from "@/lib/useKeyedOffset";
import type { ListState } from "@/lib/useListState";
import { casePath } from "@/lib/refs";
import { cellText, departmentLabel, periodText, scopeLabel } from "@/lib/reports";

import s from "./reports.module.css";

const NUMERIC = new Set(["int", "days"]);
const LR = T.list.admin.reports;

type Row = Record<string, unknown>;
type ReportColumn = ReportSection["columns"][number];

/** How a report column sorts: numbers by value, dates by date, the case number by its parts, the rest as text. */
export function columnSortType(c: Pick<ReportColumn, "key" | "kind">): SortType {
  if (NUMERIC.has(c.kind)) return "number";
  if (c.kind === "date") return "date";
  if (c.key === "case_no") return "caseNo";
  return "text";
}

/** The text a cell shows, as Find in This Report reads it (the case number falls back to the reference). */
function shownText(row: Row, c: Pick<ReportColumn, "key" | "kind">): string {
  const value = row[c.key];
  if (c.key === "case_no" && (value === null || value === undefined || value === "") && typeof row.ref_no === "string") {
    return row.ref_no;
  }
  return cellText(value, c.kind);
}

function sortValue(row: Row, c: ReportColumn): string | number | null {
  const v = row[c.key];
  if (v === null || v === undefined || v === "") return null;
  if (NUMERIC.has(c.kind)) {
    const n = typeof v === "number" ? v : Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return String(v);
}

/** A cell's class by kind: numbers right-aligned; text columns with a minimum width, so a name or a pending action
 * wraps between a few words, not one per line (design portal-screen-fixes-oversight, decision 5). */
function kindClass(kind: string): string | undefined {
  if (NUMERIC.has(kind)) return numCell;
  if (kind === "text") return s.textCell;
  return undefined;
}

export function ReportView({
  report,
  departments,
  holderNames,
  actions,
  find,
}: {
  report: Report;
  departments: readonly ReportDepartment[] | undefined;
  /** Names of every active department (the holder department may be any). */
  holderNames?: Record<string, string>;
  /** Shown under the header (the download links). */
  actions?: ReactNode;
  /** Find in This Report (`find` in the address); left out, the report has no find field. */
  find?: ListState;
}) {
  const p = report.params as Record<string, unknown>;
  const nameOf = useOfficeName();
  const by = report.generated_by;
  // design portal-names-and-labels, decision 9: the office by name (the server's office_name, else the names map)
  const who = [by.name, by.designation, by.office_code ? nameOf(by.office_code, by.office_name) : null].filter(Boolean).join(", ");
  const holder = typeof p.holder_department === "string" && p.holder_department ? p.holder_department : null;
  // design court-data-freshness, decision 20: a data-health period that starts before the oldest kept call day
  const meta = (report.meta ?? {}) as Record<string, unknown>;
  const keptFrom = typeof meta.calls_kept_from === "string" ? meta.calls_kept_from : null;
  const callsNote =
    keptFrom && typeof p.from === "string" && p.from < keptFrom
      ? T.reports.callsKept(Number(meta.calls_kept_days ?? 730))
      : null;
  const allRows = report.sections.reduce((n, sec) => n + sec.rows.length, 0);
  return (
    <div className="stack">
      <section className={s.header} aria-label={report.title}>
        <h2>{report.title}</h2>
        <ul className={s.facts}>
          <li>{T.reports.scopeLine(scopeLabel(report, departments))}</li>
          {p.from && p.to ? <li>{T.reports.periodLine(periodText(p.from, p.to))}</li> : null}
          {holder ? (
            <li>
              {T.reports.holderLine(
                holderNames?.[holder] ? `${holderNames[holder]} (${holder})` : departmentLabel(holder, departments),
              )}
            </li>
          ) : null}
          {p.include_cases === true ? <li>{T.reports.withFiles}</li> : null}
          <li>{T.reports.generatedAt(formatDateTime(report.generated_at))}</li>
          {who ? <li>{T.reports.generatedBy(who)}</li> : null}
        </ul>
        <Notice>{report.as_of_note}</Notice>
        {callsNote ? <Notice tone="warning">{callsNote}</Notice> : null}
      </section>
      {actions}
      {find && searchShown(allRows, find.q) ? (
        <ListToolbar
          search={
            <ListSearch label={LR.findLabel} placeholder={LR.placeholder} value={find.q} onChange={find.setQ} onEnter={find.apply} />
          }
        />
      ) : null}
      {find?.applied ? <Notice>{LR.totalsHidden}</Notice> : null}
      {report.sections.map((section) => (
        <SectionTable key={section.key} section={section} find={find?.applied ?? ""} onClear={find?.clear} />
      ))}
    </div>
  );
}

function Cell({ row, column }: { row: Record<string, unknown>; column: { key: string; kind: string } }) {
  const value = row[column.key];
  const ref = typeof row.ref_no === "string" && row.ref_no ? row.ref_no : null;
  if (column.key === "case_no" && ref) {
    return (
      <Link href={casePath(ref)} className="mono" title={typeof row.cnr === "string" ? row.cnr : undefined}>
        {value === null || value === undefined || value === "" ? ref : String(value)}
      </Link>
    );
  }
  return <>{cellText(value, column.kind)}</>;
}

export function SectionTable({ section, find = "", onClear }: { section: ReportSection; find?: string; onClear?: () => void }) {
  const [sort, setSort] = useState<SortState | null>(null);
  const [offset, setOffset] = useKeyedOffset(`${find}|${sort?.key ?? ""}|${sort?.dir ?? ""}`);
  const all = section.rows as Row[];
  // decision 26: the code columns are for Excel only
  const columns = section.columns.filter((c) => c.screen !== false);
  const matched = find ? all.filter((r) => matchesWords(find, ...columns.map((c) => shownText(r, c)))) : all;
  const sortColumn = sort ? columns.find((c) => c.key === sort.key) : undefined;
  const rows = sort && sortColumn ? sortRows(matched, (r) => sortValue(r, sortColumn), columnSortType(sortColumn), sort.dir) : matched;
  const paged = all.some((r) => typeof r.ref_no === "string");
  const shown = paged ? rows.slice(offset, offset + PAGE) : rows;
  // decision 22: totals of every row under filtered rows would mislead, so they wait for the search to clear
  const totals = find ? null : (section.totals as Row | null);
  const options: SortOption[] = columns.map((c) => ({ key: c.key, label: c.label, type: columnSortType(c) }));
  return (
    <div className="stack">
      {all.length === 0 ? (
        <>
          <h3>{section.title}</h3>
          <EmptyState compact>{T.reports.sectionEmpty}</EmptyState>
        </>
      ) : find && rows.length === 0 ? (
        <>
          <h3>{section.title}</h3>
          <NoMatches q={find} onClear={onClear ?? (() => undefined)} />
        </>
      ) : (
        <>
          {find || sort ? (
            <ListToolbar
              label={section.title}
              order={<OrderLine options={options} sort={sort} defaultLabel={LR.defaultOrder} onReset={() => setSort(null)} />}
              count={find ? <ListCount shown={rows.length} total={all.length} noun={LR.noun} nounOne={LR.nounOne} searching /> : null}
            />
          ) : null}
          {/* the wide report table scrolls sideways in its own region: one of the three places the browser check allows
              (`data-scroll-x`, design portal-ui-polish, decision 21), because a report's columns are the server's and
              its totals row only reads as a table */}
          <div className={s.scroll} role="region" aria-label={section.title} tabIndex={0} data-scroll-x="">
            <table className={u.table}>
              <caption>{section.title}</caption>
              <thead>
                <tr>
                  {columns.map((c) => (
                    <SortHeader
                      key={c.key}
                      sortKey={c.key}
                      type={columnSortType(c)}
                      sort={sort}
                      onSort={setSort}
                      label={c.label}
                      className={kindClass(c.kind)}
                    >
                      {c.label}
                    </SortHeader>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map((row, i) => (
                  <tr key={offset + i}>
                    {columns.map((c) => (
                      <td key={c.key} className={kindClass(c.kind)}>
                        <Cell row={row} column={c} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
              {totals ? (
                <tfoot>
                  <tr className={s.totals}>
                    {columns.map((c) => {
                      const v = totals[c.key];
                      return (
                        <td key={c.key} className={kindClass(c.kind)}>
                          {v === null || v === undefined || v === "" ? "" : cellText(v, c.kind)}
                        </td>
                      );
                    })}
                  </tr>
                </tfoot>
              ) : null}
            </table>
          </div>
          {paged ? <Pagination offset={offset} limit={PAGE} total={rows.length} onChange={setOffset} /> : null}
        </>
      )}
      {section.note ? <p className="muted">{section.note}</p> : null}
      {section.truncated ? (
        <p>{T.reports.truncated(formatNumber(all.length), formatNumber(section.total_rows))}</p>
      ) : null}
    </div>
  );
}
