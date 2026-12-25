"use client";

/**
 * Case claim → Unclaimed pool (design portal-ui-redesign, decision 6; portal-cases decision 6): cases that have never
 * had a primary owner. Columns: Case, Parties, Next hearing, the best score with the department it was for (the kit's
 * `ScoreLine`: the department's name, then the score badge of the server's `best_band`, design portal-screen-fixes-work,
 * decision 20), and the departments that dismissed it. The pool's portal-filters fields (the shared case filters, "Matched to department",
 * minimum score, "State is a party", "Found by our court search"); an old `status=` link is read as `case_status`. A
 * row opens the details modal, where Claim and Suggest elsewhere are.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { ListOrder } from "@/components/filters/ListOrder";
import { FilterBar } from "@/components/filters/FilterBar";
import { useFilters } from "@/components/inbox/common";
import { CaseCell } from "@/components/inbox/rows";
import {
  type Column,
  DataTable,
  EmptyState,
  ErrorBanner,
  HearingDate,
  isUpdating,
  Loading,
  Pagination,
  ScoreLine,
  Updating,
  useOfficeName,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { INBOX_KEY } from "@/lib/api/hooks";
import type { PoolCase, PoolList } from "@/lib/api/types";
import { toApiQuery } from "@/lib/filters";
import { T } from "@/lib/messages";
import { offsetOf, PAGE, type Params } from "@/lib/params";
import type { SortState } from "@/lib/sort";
import { useUrlSort } from "@/lib/useListState";

import type { RowContext } from "./CaseModal";
import { partiesText } from "./Recommended";
import { caseFiltersSet, NoCaseMatches } from "@/components/filters/NoCaseMatches";

/** The server's sorts of `/inbox/pool` shown as columns (design list-search, round 2); the next hearing first by default. */
const POOL_SORTS = ["case_no", "next_hearing", "best_score"] as const;
const POOL_DEFAULT: SortState = { key: "next_hearing", dir: "asc" };

export function Pool({ params, department, onOpen }: { params: Params; department: string | null; onOpen: (row: RowContext) => void }) {
  const setFilters = useFilters(params);
  const nameOf = useOfficeName();
  const offset = offsetOf(params);
  const sorting = useUrlSort(params, POOL_SORTS);
  const query = {
    ...toApiQuery(params, "pool"),
    min_score: params.min_score || undefined,
    state_party: params.state_party || undefined,
    found_for: params.found_for || undefined,
    ...sorting.query,
    limit: PAGE,
    offset,
  };
  const list = useQuery({
    queryKey: [...INBOX_KEY, "pool", query],
    queryFn: () => api<PoolList>("/inbox/pool", { query }),
    placeholderData: keepPreviousData,
  });
  const columns: Column<PoolCase>[] = [
    {
      key: "case",
      header: T.inbox.case,
      primary: true,
      sort: { key: "case_no", type: "caseNo", label: T.list.sortNames.caseNo },
      cell: (p) => <CaseCell c={{ ...p.case, petitioner_summary: null, respondent_summary: null }} />,
    },
    { key: "parties", header: T.claim.parties, cell: (p) => partiesText(p.case) },
    {
      key: "next",
      header: T.claim.nextHearing,
      sort: { key: "next_hearing", type: "date", firstDir: "asc" },
      cell: (p) => <HearingDate next={p.case.next_hearing} status={p.case.status} />,
    },
    {
      key: "best",
      header: T.claim.best,
      sort: { key: "best_score", type: "number" },
      cell: (p) =>
        p.best_score !== null ? (
          <ScoreLine office={{ code: p.best_office_code }} score={p.best_score} band={p.best_band} />
        ) : (
          <span className="muted">{T.inbox.noScore}</span>
        ),
    },
    {
      key: "dismissed",
      header: T.claim.dismissedBy,
      cell: (p) => (p.dismissed_by.length > 0 ? p.dismissed_by.map((code) => nameOf(code)).join(", ") : <span className="muted">—</span>),
    },
  ];
  return (
    <section className="stack" aria-label={T.tabs.claim.pool}>
      <FilterBar
        list="pool"
        params={params}
        own={[
          { key: "min_score", kind: "number", label: T.inbox.minScore, step: "0.05" },
          {
            key: "state_party",
            kind: "select",
            label: T.inbox.stateParty,
            options: Object.entries(T.inbox.stateParties)
              .filter(([value]) => value)
              .map(([value, label]) => ({ value, label })),
            placeholder: T.inbox.stateParties[""],
            more: true,
          },
          // design department-discovery, decision 13 (c): the department's court-search finds
          ...(department
            ? [
                {
                  key: "found_for",
                  kind: "select" as const,
                  label: T.filters.foundFor,
                  options: [{ value: department, label: department }],
                  placeholder: T.filters.foundForAny,
                },
              ]
            : []),
        ]}
        total={list.data?.total}
      />
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.isPending ? <Loading /> : null}
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          {list.data.items.length > 0 ? <ListOrder columns={columns} sorting={sorting} defaultLabel={T.list.defaults.nextHearing} /> : null}
          <DataTable
            caption={T.tabs.claim.pool}
            columns={columns}
            sort={sorting.sort}
            onSort={sorting.setSort}
            defaultSort={POOL_DEFAULT}
            onStackedChange={sorting.setStacked}
            rows={list.data.items}
            rowKey={(p) => p.case.id}
            onRowClick={(item) => onOpen({ kind: "pool", item })}
            rowLabel={(p) => T.claim.openRow(p.case.case_no_text || p.case.ref_no)}
            empty={
              caseFiltersSet(params, "pool", ["min_score", "state_party", "found_for"]) ? (
                <NoCaseMatches params={params} list="pool" />
              ) : (
                <EmptyState title={T.inbox.nothingWaiting}>{T.inbox.empty}</EmptyState>
              )
            }
          />
          <Pagination offset={offset} limit={PAGE} total={list.data.total} onChange={(o) => setFilters({ offset: String(o) })} />
        </Updating>
      ) : null}
    </section>
  );
}
