"use client";

/**
 * "Next Dates to Enter" (design portal-next-dates, decisions 1, 2, 4 and 16; next-date-direct, decision 9; plan §5.3,
 * §5.7): the second tab of Alerts. `GET /next-dates/review` (enter items only) paged by 50 in the API's order (the date
 * to answer by, then the case), with the one filter bar of the shared case fields with the owning department. Every row
 * the API returns may be acted on; the API decides every call. The notice of an action and a stale answer show above
 * the list, because the row they came from leaves it.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { ListOrder } from "@/components/filters/ListOrder";
import { FilterBar } from "@/components/filters/FilterBar";
import { useFilters } from "@/components/inbox/common";
import { DataTable, EmptyState, ErrorBanner, isUpdating, Loading, Pagination, Updating, useToast } from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { NextDateReviewItem, NextDateReviewList } from "@/lib/api/types";
import { can, departmentsOf } from "@/lib/can";
import { hasCaseFilter, toApiQuery } from "@/lib/filters";
import { NEXT_DATE_ERRORS, T } from "@/lib/messages";
import { offsetOf, PAGE, type Params } from "@/lib/params";
import type { SortState } from "@/lib/sort";
import { type UrlSortState, useUrlSort } from "@/lib/useListState";

import { NEXT_DATES_KEY } from "./common";
import type { DialogOutcome } from "./Dialogs";
import { reviewColumns } from "./ReviewItem";
import { NoCaseMatches } from "@/components/filters/NoCaseMatches";

/** The server's sorts of `/next-dates/review` (design list-search, round 2); the date to answer by first by default. */
const REVIEW_SORTS = ["case_no", "order_date", "act_by"] as const;
const REVIEW_DEFAULT: SortState = { key: "act_by", dir: "asc" };

/** The rows of review items as one table with headers (the list and the case page's panel). */
export function ReviewTable({
  items,
  caption,
  showCase,
  sorting,
  ...outcome
}: {
  items: NextDateReviewItem[];
  caption: string;
  showCase: boolean;
  /** The list's server sort (design list-search, round 2); the case page's panel has none. */
  sorting?: UrlSortState;
} & DialogOutcome) {
  const me = useMe();
  const showDepartment = departmentsOf(me.data).length > 1;
  const canViewOrder = can(me.data, "documents.view");
  return (
    <DataTable
      caption={caption}
      rows={items}
      rowKey={(item) => `${item.kind}-${item.id}`}
      columns={reviewColumns({ showCase, showDepartment, canViewOrder, sortable: !!sorting, ...outcome }, items)}
      sort={sorting?.sort}
      onSort={sorting?.setSort}
      defaultSort={sorting ? REVIEW_DEFAULT : undefined}
      onStackedChange={sorting?.setStacked}
    />
  );
}

export function ReviewList({ params }: { params: Params }) {
  const setFilters = useFilters(params);
  const offset = offsetOf(params);
  const sorting = useUrlSort(params, REVIEW_SORTS);
  const filters = { ...toApiQuery(params, "next_dates"), ...sorting.query };
  const toast = useToast();
  const [stale, setStale] = useState<unknown>(null);
  const list = useQuery({
    queryKey: [...NEXT_DATES_KEY, "review", filters, offset],
    queryFn: () => api<NextDateReviewList>("/next-dates/review", { query: { ...filters, limit: PAGE, offset } }),
    placeholderData: keepPreviousData,
  });
  const defaults = offset === 0 && !hasCaseFilter(params, "next_dates");
  const outcome: DialogOutcome = {
    onDone: (text) => {
      setStale(null);
      toast(text);
    },
    onStale: (err) => {
      setStale(err);
    },
  };
  return (
    <div className="stack">
      <FilterBar list="next_dates" params={params} total={list.data?.total} noun={T.nd.noun} />
      <ErrorBanner error={stale} messages={NEXT_DATE_ERRORS} />
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} messages={NEXT_DATE_ERRORS} />
      {list.isPending ? <Loading /> : null}
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          {list.data.items.length === 0 ? (
            defaults ? (
              <EmptyState title={T.nd.emptyTitle}>{T.nd.emptyDefault}</EmptyState>
            ) : (
              <NoCaseMatches params={params} list="next_dates">
                {T.nd.empty}
              </NoCaseMatches>
            )
          ) : (
            <>
              <ListOrder
                columns={reviewColumns({ showCase: true, showDepartment: false, canViewOrder: false, sortable: true, ...outcome })}
                sorting={sorting}
                defaultLabel={T.list.defaults.answerBy}
              />
              <ReviewTable items={list.data.items} caption={T.nd.list} showCase sorting={sorting} {...outcome} />
              <Pagination offset={offset} limit={PAGE} total={list.data.total} onChange={(o) => setFilters({ offset: String(o) })} />
            </>
          )}
        </Updating>
      ) : null}
      <p className="muted">{T.nd.onlyYours}</p>
    </div>
  );
}
