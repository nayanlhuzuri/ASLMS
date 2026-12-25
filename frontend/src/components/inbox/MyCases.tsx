"use client";

/**
 * My Cases (design case-inbox-simplify, decision 4; API A1): every case I am connected to, read from
 * `GET /inbox/mine?view=all` with its filters in the query string, active and court-disposed together, disposed after
 * active (the API's order), with no status switch; a disposed row reads "Disposed" in the Next Hearing column
 * (`HearingDate`). Rows (Work list template): the case number with the parties under it, the Reason badges from the
 * row's `reasons` (Assigned to Me, Claimed by Me, With Me, in that order), the stage, the next hearing, "Action Needed"
 * (the pending action of a case with me over its Due line) and a chevron; a row opens the case page by click or Enter.
 * The filter card (Layout B, design portal-screen-fixes-work, decision 1): Words the hero, Stage and Case Type on the
 * right, Year, Court and Next Date Differs under More Filters, the quick chip Hearing This Week above it; "n cases", or
 * "n of m cases" when filtered, at the head of the strip, m being the `all` figure of `/inbox/mine/counts`.
 * Open / Closed (design close-case, decision 16): the switch's Open (the default, no URL key) sends `closure=open` and
 * Closed (`closure=closed`, a fixed key Clear All keeps) lists the closed cases, newest closure first; m is `all_open`
 * or `all_closed`. A disposed open row carries "Ready to Close", a closed row "Closed", as marks under the number.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { FilterBar, type OwnControl } from "@/components/filters/FilterBar";
import { ListOrder } from "@/components/filters/ListOrder";
import {
  Badge,
  Chip,
  ChipGroup,
  type Column,
  DataTable,
  EmptyState,
  ErrorBanner,
  HearingDate,
  isUpdating,
  Loading,
  Pagination,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { INBOX_KEY, useWorkflowCodes } from "@/lib/api/hooks";
import type { MyCase, MyCaseCounts, MyCaseList } from "@/lib/api/types";
import { FIELD_KEYS, LIST_FILTERS, toApiQuery, type SharedField } from "@/lib/filters";
import { T } from "@/lib/messages";
import { offsetOf, PAGE, type Params } from "@/lib/params";
import { casePath } from "@/lib/refs";
import { useUrlSort } from "@/lib/useListState";

import { useFilters } from "./common";
import s from "./inbox.module.css";
import { ActionDueCell, briefDue, CaseCell, Chevron, closureMark, ClosureSwitch, CountLine, custodyAction, StageCell } from "./rows";
import { NoCaseMatches } from "@/components/filters/NoCaseMatches";

/** The stage choices: any, "No stage set" (`none`) and the catalogue's stages. */
export function useStageOptions() {
  const codes = useWorkflowCodes();
  return [
    { value: "none", label: T.inbox.noStage },
    ...(codes.data?.stages ?? []).map((st) => ({ value: st.code, label: st.label })),
  ];
}

/** Whether any filter of the list (shared or own) is set: the count line then reads "n of m". */
export function isFiltered(params: Params, keys: string[]): boolean {
  return keys.some((k) => !!params[k]);
}

const MINE_KEYS = [...LIST_FILTERS.mine.fields.flatMap((f) => FIELD_KEYS[f]), "stage"];

/** My Cases' More Filters in Layout B (design portal-screen-fixes-work, decision 1): Case Type stays on the right. */
const MINE_MORE: readonly SharedField[] = ["year", "court_no", "next_differs"];

/** The server's sorts of `/inbox/mine` shown as columns (design list-search, round 2): `due` is the caller's own. */
const MINE_SORTS = ["case_no", "next_hearing", "due"] as const;

/** The order of the Reason badges (design case-inbox-simplify, decision 4). */
export const REASON_ORDER = ["allotted", "claimed", "file"] as const;

/** Why the case is in My Cases: one badge per reason, in the fixed order. */
export function ReasonBadges({ reasons }: { reasons: readonly string[] }) {
  const shown = REASON_ORDER.filter((r) => reasons.includes(r));
  if (shown.length === 0) return <span className="muted">—</span>;
  return (
    <span className={s.reasons}>
      {shown.map((r) => (
        <Badge key={r} tone={r === "file" ? "info" : undefined}>
          {T.inbox.reasons[r]}
        </Badge>
      ))}
    </span>
  );
}

export function MyCases({ params, counts }: { params: Params; counts: MyCaseCounts | undefined }) {
  const router = useRouter();
  const setFilters = useFilters(params);
  const stages = useStageOptions();
  const offset = offsetOf(params);
  const closure = params.closure === "closed" ? "closed" : "open";
  const sorting = useUrlSort(params, MINE_SORTS);
  // no `case_state` and no `action`: there is no status switch, and overdue work is With Me's
  const query = {
    view: "all",
    closure,
    stage: params.stage || undefined,
    ...toApiQuery(params, "mine"),
    ...sorting.query,
    limit: PAGE,
    offset,
  };
  const list = useQuery({
    queryKey: [...INBOX_KEY, "mine", query],
    queryFn: () => api<MyCaseList>("/inbox/mine", { query }),
    placeholderData: keepPreviousData,
  });
  const own: OwnControl[] = [
    { key: "stage", kind: "select", label: T.inbox.stage, options: stages, placeholder: T.inbox.anyStage, first: true },
  ];
  const weekOn = params.next === "n7" && !params.next_from && !params.next_to;
  const columns: Column<MyCase>[] = [
    {
      key: "case",
      header: T.inbox.case,
      primary: true,
      sort: { key: "case_no", type: "caseNo", label: T.list.sortNames.caseNo },
      cell: (r) => <CaseCell c={r.case} marks={[closureMark(r.case)]} />,
    },
    { key: "reason", header: T.inbox.reasonCol, cell: (r) => <ReasonBadges reasons={r.reasons} /> },
    { key: "stage", header: T.inbox.stage, cell: (r) => <StageCell stage={r.stage} /> },
    {
      key: "next",
      header: T.inbox.nextHearingCol,
      sort: { key: "next_hearing", type: "date", firstDir: "asc" },
      cell: (r) => <HearingDate next={r.case.next_hearing} status={r.case.status} />,
    },
    {
      key: "action",
      header: T.files.action,
      // the caller's own due date, the only one the row shows (design list-search, decision 36)
      sort: { key: "due", type: "date", firstDir: "asc", label: T.list.sortNames.due },
      cell: (r) => {
        const mine = r.custody?.with_me ? r.custody : null;
        return <ActionDueCell action={custodyAction(mine)} due={briefDue(mine)} />;
      },
    },
    { key: "open", header: <span className="visually-hidden">{T.inbox.actions}</span>, hideOnPhone: true, width: "var(--s6)", cell: () => <Chevron /> },
  ];
  return (
    <section className="stack" aria-label={T.tabs.inbox.mine}>
      <div className={s.switchRow}>
        <ClosureSwitch value={closure} onChange={(v) => setFilters({ closure: v === "closed" ? "closed" : undefined })} />
        <ChipGroup label={T.inbox.quick}>
          <Chip on={weekOn} onClick={() => setFilters({ next: weekOn ? undefined : "n7", next_from: undefined, next_to: undefined })}>
            {T.inbox.hearingWeek}
          </Chip>
        </ChipGroup>
      </div>
      <FilterBar
        list="mine"
        layout="card"
        hero="q"
        more={MINE_MORE}
        params={params}
        own={own}
        wordsLabel={T.filters.wordsShort}
        wordsHint={T.filters.wordsHint}
        countLine={
          list.data ? (
            <CountLine
              total={list.data.total}
              of={closure === "closed" ? counts?.all_closed : counts?.all_open}
              filtered={isFiltered(params, MINE_KEYS)}
            />
          ) : null
        }
      />
      <ErrorBanner error={list.error} onRetry={() => list.refetch()} />
      {list.isPending ? <Loading /> : null}
      {list.data ? (
        <Updating active={isUpdating(list)} className="stack">
          {list.data.items.length > 0 ? (
            <ListOrder
              columns={columns}
              sorting={sorting}
              defaultLabel={closure === "closed" ? T.list.defaults.newestClosure : T.list.defaults.mine}
            />
          ) : null}
          <DataTable
            caption={T.tabs.inbox.mine}
            columns={columns}
            sort={sorting.sort}
            onSort={sorting.setSort}
            onStackedChange={sorting.setStacked}
            rows={list.data.items}
            rowKey={(r) => r.case.id}
            onRowClick={(r) => router.push(casePath(r.case.ref_no))}
            rowLabel={(r) => T.inbox.openCase(r.case.case_no_text || r.case.ref_no)}
            empty={
              isFiltered(params, MINE_KEYS) ? (
                <NoCaseMatches params={params} list="mine" />
              ) : (
                <EmptyState title={T.inbox.nothingWaiting}>
                  {closure === "closed" ? T.inbox.emptyViews.mineClosed : T.inbox.emptyViews.mine}
                </EmptyState>
              )
            }
          />
          <Pagination offset={offset} limit={PAGE} total={list.data.total} onChange={(o) => setFilters({ offset: String(o) })} />
        </Updating>
      ) : null}
    </section>
  );
}
