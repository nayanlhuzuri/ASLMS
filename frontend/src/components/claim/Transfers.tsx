"use client";

/**
 * Case claim → Transfers to us (design portal-ui-redesign, decision 6; portal-cases decision 6): by default the
 * transfers to the department still requested. The two-way switch "To us | From us" keeps the outgoing transfers
 * (and Withdraw, in the modal) reachable, and the status filter stays ("Any" shows every status). Columns: Case, the
 * other department by name (From Department on In, To Department on Out: the switch says the direction), the reason,
 * "who, when" with "Will Stay as Watcher" on a muted second line, and the status (design portal-screen-fixes-work,
 * decision 21). A row opens the details modal, whose
 * footer holds Accept / Decline (or Withdraw for an outgoing transfer) by the server's `actions`.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { ListOrder } from "@/components/filters/ListOrder";
import { FilterBar } from "@/components/filters/FilterBar";
import { useFilters } from "@/components/inbox/common";
import { CaseCell } from "@/components/inbox/rows";
import {
  Badge,
  type Column,
  DataTable,
  EmptyState,
  ErrorBanner,
  isUpdating,
  Loading,
  OfficeName,
  Pagination,
  SegmentedSwitch,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { INBOX_KEY } from "@/lib/api/hooks";
import type { Transfer, TransferList } from "@/lib/api/types";
import { toApiQuery } from "@/lib/filters";
import { formatDate } from "@/lib/format";
import { T } from "@/lib/messages";
import { offsetOf, PAGE, type Params } from "@/lib/params";
import type { SortState } from "@/lib/sort";
import { useUrlSort } from "@/lib/useListState";
import { labelFor } from "@/lib/displayLabels";

import type { RowContext } from "./CaseModal";
import s from "./claim.module.css";
import { caseFiltersSet, NoCaseMatches } from "@/components/filters/NoCaseMatches";

/** `status=all` in the URL is "Any"; without a status, In shows the requested ones. */
export const ANY_STATUS = "all";

function statusTone(status: string) {
  return status === "accepted" ? "success" : status === "declined" ? "danger" : status === "requested" ? "info" : undefined;
}

export function transferStatusOf(params: Params): string {
  const direction = params.direction === "out" ? "out" : "in";
  return params.status || (direction === "in" ? "requested" : ANY_STATUS);
}

/** The server's sorts of `/inbox/transfers` shown as columns (design list-search, round 2); newest first by default. */
const TRANSFER_SORTS = ["case_no", "requested"] as const;
const TRANSFER_DEFAULT: SortState = { key: "requested", dir: "desc" };

export function Transfers({ params, department, onOpen }: { params: Params; department: string; onOpen: (row: RowContext) => void }) {
  const setFilters = useFilters(params);
  const direction = params.direction === "out" ? "out" : "in";
  const status = transferStatusOf(params);
  const offset = offsetOf(params);
  const sorting = useUrlSort(params, TRANSFER_SORTS);
  const query = {
    office: department,
    direction,
    status: status === ANY_STATUS ? undefined : status,
    ...toApiQuery(params, "transfers"),
    ...sorting.query,
    limit: PAGE,
    offset,
  };
  const list = useQuery({
    queryKey: [...INBOX_KEY, "transfers", query],
    queryFn: () => api<TransferList>("/inbox/transfers", { query }),
    placeholderData: keepPreviousData,
  });
  const columns: Column<Transfer>[] = [
    { key: "case", header: T.inbox.case, primary: true, sort: { key: "case_no", type: "caseNo", label: T.list.sortNames.caseNo }, cell: (t) => <CaseCell c={t.case} /> },
    {
      key: "other",
      header: direction === "in" ? T.inbox.fromDepartmentCol : T.inbox.toDepartmentCol,
      cell: (t) => <OfficeName code={direction === "in" ? t.from_office_code : t.to_office_code} />,
    },
    { key: "reason", header: T.claim.reason, cell: (t) => t.reason ?? <span className="muted">—</span> },
    {
      key: "requested",
      header: T.claim.requested,
      sort: { key: "requested", type: "date" },
      cell: (t) => (
        <span className={s.requested}>
          <span>{T.inbox.requestedCell(t.requested_by?.full_name ?? "—", formatDate(t.requested_at))}</span>
          {t.stay_as_watcher ? <span className="muted">{T.inbox.willStayWatcherNote}</span> : null}
        </span>
      ),
    },
    {
      key: "status",
      header: T.claim.status,
      width: "var(--lead-w)",
      cell: (t) => <Badge tone={statusTone(t.status)}>{labelFor(T.inbox.transferStatuses, t.status)}</Badge>,
    },
  ];
  return (
    <section className="stack" aria-label={T.tabs.claim.transfers}>
      <SegmentedSwitch
        label={T.claim.direction}
        options={(["in", "out"] as const).map((d) => ({ value: d, label: T.claim.directions[d]! }))}
        value={direction}
        onChange={(d) => setFilters({ direction: d === "in" ? undefined : d, status: undefined })}
      />
      <FilterBar
        list="transfers"
        params={{ ...params, status }}
        own={[
          {
            key: "status",
            kind: "select",
            label: T.inbox.transferStatus,
            options: [
              { value: ANY_STATUS, label: T.inbox.transferStatuses[""]! },
              ...Object.entries(T.inbox.transferStatuses)
                .filter(([value]) => value)
                .map(([value, label]) => ({ value, label })),
            ],
          },
        ]}
        total={list.data?.total}
        noun="transfers"
      />
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.isPending ? <Loading /> : null}
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          {list.data.items.length > 0 ? <ListOrder columns={columns} sorting={sorting} defaultLabel={T.list.defaults.newest} /> : null}
          <DataTable
            caption={T.claim.directions[direction]}
            showCaption
            columns={columns}
            sort={sorting.sort}
            onSort={sorting.setSort}
            defaultSort={TRANSFER_DEFAULT}
            onStackedChange={sorting.setStacked}
            rows={list.data.items}
            rowKey={(t) => t.id}
            onRowClick={(transfer) => onOpen({ kind: "transfer", transfer })}
            rowLabel={(t) => T.claim.openRow(t.case.case_no_text || t.case.ref_no)}
            empty={
              caseFiltersSet(params, "transfers", ["status"]) ? (
                <NoCaseMatches params={params} list="transfers" />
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
