"use client";

/**
 * The Hearings tab (design portal-cases, decision 10): the hearings (business date, purpose, bench, next date,
 * business text, short order) and, below, the cause-list appearances (date, list type, bench, court, item, section,
 * connected, counsel codes, remarks), each linking to that day's cause list for its bench (design portal-causelist,
 * decision 12). Between them, "Next dates": every next date of the case with the one used for the calendar (design
 * portal-next-dates, decision 10). A row of a list the court replaced by a corrected list is greyed out and says so
 * (design court-data-freshness, decision 17).
 *
 * Design show-business-new-hearings, decision 11: with no business text, the Business column says where ASLMS's
 * asking stands: "Not Recorded by the Court Yet" with the next ask date while waiting, "Not Recorded by the Court" once
 * the court recorded nothing by day 14, "—" for a hearing never asked.
 *
 * Design list-search, round 4: each list has its server search (`q` over the columns it shows and its dates) and its
 * direction (Newest First, the default, or Oldest First) on the date column's header or, on cards, the Sort By select.
 */
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { NextDatesSection } from "@/components/nextdates/CaseNextDate";
import {
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  keepPreviousWithin,
  Loading,
  NoMatches,
  Pagination,
  type SortOption,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey } from "@/lib/api/hooks";
import { causelistHref } from "@/lib/causelist";
import type { Hearing, HearingList, ListingList } from "@/lib/api/types";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { PAGE } from "@/lib/params";
import { useKeyedOffset } from "@/lib/useKeyedOffset";
import { useListState } from "@/lib/useListState";

import { TabToolbar, tabQuery } from "./TabSearch";

const LH = T.list.casePage.hearings;
/** Both lists are trails read in time: the date's direction only (decision 30). */
export const DATE_SORTS: SortOption[] = [{ key: "date", label: LH.date, type: "date", firstDir: "asc", labels: LH.dateLabels }];
const DATE_SORT = { key: "date", type: "date" as const, firstDir: "asc" as const, labels: LH.dateLabels };
const DATE_DEFAULT = { key: "date", dir: "desc" as const };

/** The Business column of one hearing (decision 11): the court's text and short order, else the asking state. */
export function BusinessCell({ h }: { h: Hearing }) {
  const order = h.short_order_text ? (
    <div className="muted">
      {T.case.shortOrder}: {h.short_order_text}
    </div>
  ) : null;
  if (h.business_text) {
    return (
      <>
        {h.business_text}
        {order}
      </>
    );
  }
  if (order) {
    return (
      <>
        —{order}
      </>
    );
  }
  if (h.business_state === "waiting") {
    return (
      <>
        {T.case.businessWaiting}
        {h.business_next_ask_on ? (
          <div className="muted">{T.case.businessAsksAgain(formatDate(h.business_next_ask_on))}</div>
        ) : null}
      </>
    );
  }
  if (h.business_state === "not_given") return <>{T.case.businessNotGiven}</>;
  return <>—</>;
}

export function Hearings({ caseRef }: { caseRef: string }) {
  const hs = useListState({ mode: "local", sortKeys: ["date"] });
  const ls = useListState({ mode: "local", sortKeys: ["date"] });
  const hQuery = tabQuery(hs, { dirOnly: true });
  const lQuery = tabQuery(ls, { dirOnly: true });
  const [hOffset, setHOffset] = useKeyedOffset(`${hQuery.q ?? ""}|${hQuery.dir ?? ""}`);
  const [lOffset, setLOffset] = useKeyedOffset(`${lQuery.q ?? ""}|${lQuery.dir ?? ""}`);
  const base = apiCasePath(caseRef);
  const hearings = useQuery({
    queryKey: [...caseKey(caseRef), "hearings", "page", hOffset, hQuery],
    placeholderData: keepPreviousWithin(caseKey(caseRef), 2),
    queryFn: () => api<HearingList>(`${base}/hearings`, { query: { limit: PAGE, offset: hOffset, ...hQuery } }),
  });
  const listings = useQuery({
    queryKey: [...caseKey(caseRef), "listings", "page", lOffset, lQuery],
    placeholderData: keepPreviousWithin(caseKey(caseRef), 2),
    queryFn: () => api<ListingList>(`${base}/listings`, { query: { limit: PAGE, offset: lOffset, ...lQuery } }),
  });
  return (
    <div className="stack">
      <section className="stack" aria-label={T.case.hearings}>
        <h2>{T.case.hearings}</h2>
        {hearings.data ? (
          <TabToolbar
            state={hs}
            words={LH}
            options={DATE_SORTS}
            total={hearings.data.total}
            totalAll={hearings.data.total_all}
            busy={hearings.isFetching}
            label={T.case.hearings}
          />
        ) : null}
        {hearings.isPending ? <Loading /> : null}
        <ErrorBanner error={hearings.error} onRetry={() => hearings.refetch()} />
        {hearings.data ? (
          <Updating active={isUpdating(hearings)} className="stack">
            {hQuery.q && hearings.data.items.length === 0 ? (
              <NoMatches q={hQuery.q} onClear={hs.clear} />
            ) : hearings.data.items.length === 0 ? (
              <EmptyState title={T.case.noHearingsTitle}>{T.case.noHearings}</EmptyState>
            ) : (
              <>
                <DataTable
                  caption={T.case.hearings}
                  sort={hs.sort}
                  onSort={hs.setSort}
                  defaultSort={DATE_DEFAULT}
                  onStackedChange={hs.setStacked}
                  rows={hearings.data.items.map((h, i) => ({ h, i }))}
                  rowKey={(row) => String(row.i)}
                  columns={[
                    {
                      key: "date",
                      header: T.case.businessDate,
                      primary: true,
                      sort: DATE_SORT,
                      cell: ({ h }) => formatDate(h.business_date ?? h.hearing_date),
                    },
                    { key: "purpose", header: T.case.purposeCol, cell: ({ h }) => h.purpose ?? "—" },
                    {
                      key: "bench",
                      header: T.case.bench,
                      cell: ({ h }) => (
                        <>
                          {h.bench_text ?? "—"}
                          {h.judge_designation ? <div className="muted">{h.judge_designation}</div> : null}
                        </>
                      ),
                    },
                    { key: "next", header: T.case.nextDate, cell: ({ h }) => formatDate(h.next_date) },
                    {
                      key: "business",
                      header: T.case.business,
                      cell: ({ h }) => <BusinessCell h={h} />,
                    },
                  ]}
                />
                <Pagination offset={hOffset} limit={PAGE} total={hearings.data.total} onChange={setHOffset} />
              </>
            )}
          </Updating>
        ) : null}
      </section>
      <NextDatesSection caseRef={caseRef} />
      <section className="stack" aria-label={T.case.listings}>
        <h2>{T.case.listings}</h2>
        {listings.data ? (
          <TabToolbar
            state={ls}
            words={T.list.casePage.listings}
            options={DATE_SORTS}
            total={listings.data.total}
            totalAll={listings.data.total_all}
            busy={listings.isFetching}
            label={T.case.listings}
          />
        ) : null}
        {listings.isPending ? <Loading /> : null}
        <ErrorBanner error={listings.error} onRetry={() => listings.refetch()} />
        {listings.data ? (
          <Updating active={isUpdating(listings)} className="stack">
            {lQuery.q && listings.data.items.length === 0 ? (
              <NoMatches q={lQuery.q} onClear={ls.clear} />
            ) : listings.data.items.length === 0 ? (
              <EmptyState>{T.inbox.empty}</EmptyState>
            ) : (
              <>
                <DataTable
                  caption={T.case.listings}
                  sort={ls.sort}
                  onSort={ls.setSort}
                  defaultSort={DATE_DEFAULT}
                  onStackedChange={ls.setStacked}
                  rows={listings.data.items.map((l, i) => ({ l, i }))}
                  rowKey={(row) => String(row.i)}
                  rowClassName={({ l }) => (l.superseded ? "muted" : undefined)}
                  columns={[
                    {
                      key: "date",
                      header: T.case.listDate,
                      primary: true,
                      sort: DATE_SORT,
                      cell: ({ l }) => (
                        <>
                          {formatDate(l.list_date)}
                          {l.superseded ? <div className="muted">{T.case.listingReplaced}</div> : null}
                          <div>
                            <Link href={causelistHref(l.list_date, l.bench_id)}>{T.causelist.openCauselist}</Link>
                          </div>
                        </>
                      ),
                    },
                    { key: "type", header: T.case.listType, cell: ({ l }) => l.list_type },
                    { key: "bench", header: T.case.bench, cell: ({ l }) => l.bench_label ?? "—" },
                    { key: "court", header: T.case.court, cell: ({ l }) => l.court_no ?? "—" },
                    {
                      key: "item",
                      header: T.case.item,
                      cell: ({ l }) => (
                        <>
                          {l.printed_sr ?? l.sr_no}
                          {l.is_connected ? <span className="muted"> ({T.case.connected})</span> : null}
                        </>
                      ),
                    },
                    { key: "section", header: T.case.section, cell: ({ l }) => l.section ?? "—" },
                    { key: "codes", header: T.case.counselCodes, cell: ({ l }) => <span className="mono">{l.counsel_codes.join("; ") || "—"}</span> },
                    { key: "remarks", header: T.case.remarks, cell: ({ l }) => l.remarks ?? "—" },
                  ]}
                />
                <Pagination offset={lOffset} limit={PAGE} total={listings.data.total} onChange={setLOffset} />
              </>
            )}
          </Updating>
        ) : null}
      </section>
    </div>
  );
}
