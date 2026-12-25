"use client";

/**
 * Department (design portal-ui-redesign, decision 5; case-inbox-simplify, decisions 9, 10 and 13; API A3): the
 * department's claimed cases for the readers the server reads whole (`whole_department` on `/inbox/counts`:
 * `cases.claim` or `cases.allot` in the membership, or a State-wide reader). Active and court-disposed cases together,
 * disposed after active (`case_state=all`, the API's order), with no status switch; a disposed row reads "Disposed" in
 * the Next Hearing column. Quick Filters: Overdue (`action=overdue`) and With Another Office (`holder=elsewhere`), the
 * same keys as the selects under More Filters. The full filter bar of the mock-up: Search, Responsible Unit, Dealing Officer (with "Not Assigned Yet", sent as `unallotted=true`), Stage, Next
 * hearing (Any date / This week / Next 30 days / Choose dates…); "More filters": Case type, Year, Court, File is with,
 * Action; removable chips, "Clear all" and "n of m cases". Rows: the case, unit · officer, stage, next hearing and who
 * holds the file; a row opens the case page. Allot stays on the case page (its ownership actions).
 * Open / Closed (design close-case, decision 17): Open (the default) sends `closure=open`; Closed (`closure=closed`)
 * lists the closed cases, newest closure first, hides the Overdue and With Another Office chips and drops their keys
 * (a closed case does not move); m is `claimed_open` or `claimed_closed`. `case_status=disposed` (the dashboard's
 * Ready to Close link) narrows Open to the cases ready to close.
 */
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";

import { FilterBar, type OwnControl } from "@/components/filters/FilterBar";
import { ListOrder } from "@/components/filters/ListOrder";
import {
  Chip,
  ChipGroup,
  type Column,
  DataTable,
  EmptyState,
  ErrorBanner,
  HearingDate,
  isUpdating,
  Loading,
  OfficeName,
  Pagination,
  Updating,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { INBOX_KEY, useDepartmentPeople } from "@/lib/api/hooks";
import type { InboxCounts, Ownership, OwnershipList } from "@/lib/api/types";
import { FIELD_KEYS, LIST_FILTERS, toApiQuery, type SharedField } from "@/lib/filters";
import { T } from "@/lib/messages";
import { offsetOf, PAGE, type Params } from "@/lib/params";
import { casePath } from "@/lib/refs";
import { nameOptions } from "@/lib/officeNames";
import { useUrlSort } from "@/lib/useListState";

import { useFilters } from "./common";
import { isFiltered, useStageOptions } from "./MyCases";
import s from "./inbox.module.css";
import { CaseCell, Chevron, closureMark, ClosureSwitch, CountLine, HolderCell, StageCell } from "./rows";
import { NoCaseMatches } from "@/components/filters/NoCaseMatches";

/** Layout B's More Filters on Department cases (design portal-ui-polish-2, decision 23); Case Type is on the right. */
const DEPARTMENT_MORE: readonly SharedField[] = ["year", "court_no"];

/** `officer=none` in the URL is "Not Assigned Yet" (no dealing officer; sent as `unallotted=true`). */
export const NOT_ALLOTTED = "none";

/** The server's sorts of `/inbox/claimed` shown as columns (design list-search, round 2). */
const DEPARTMENT_SORTS = ["case_no", "next_hearing"] as const;

const DEPARTMENT_KEYS = [
  ...LIST_FILTERS.department.fields.flatMap((f) => FIELD_KEYS[f]),
  "unit",
  "officer",
  "stage",
  "holder",
  "action",
];

/** The `/inbox/claimed` query of the page's own controls. */
export function departmentQuery(params: Params): Record<string, string | undefined> {
  const officer = params.officer || undefined;
  return {
    unit: params.unit ? params.unit.toUpperCase() : undefined,
    officer_user_id: officer && officer !== NOT_ALLOTTED ? officer : undefined,
    unallotted: officer === NOT_ALLOTTED ? "true" : undefined,
    stage: params.stage || undefined,
    holder: params.holder || undefined,
    action: params.action || undefined,
  };
}

function AllotmentCell({ row }: { row: Ownership }) {
  if (!row.unit && !row.officer) return <span className="muted">{T.inbox.notAssigned}</span>;
  return (
    <span>
      {row.unit ? <OfficeName code={row.unit.code} name={row.unit.name} /> : null}
      {row.unit && row.officer ? " · " : null}
      {row.officer ? row.officer.full_name : null}
    </span>
  );
}

/**
 * The Quick Filters of the Department tab (design case-inbox-simplify, decisions 9 to 11): Overdue toggles
 * `action=overdue`; With Another Office toggles `holder=elsewhere` (left out of the tracker's list, which has no such
 * filter).
 */
export function DepartmentChips({ params, elsewhere = true }: { params: Params; elsewhere?: boolean }) {
  const setFilters = useFilters(params);
  const overdueOn = params.action === "overdue";
  const elsewhereOn = params.holder === "elsewhere";
  return (
    <ChipGroup label={T.inbox.quick}>
      <Chip on={overdueOn} onClick={() => setFilters({ action: overdueOn ? undefined : "overdue" })}>
        {T.inbox.overdueChip}
      </Chip>
      {elsewhere ? (
        <Chip on={elsewhereOn} hint={T.inbox.withAnotherOfficeHint} onClick={() => setFilters({ holder: elsewhereOn ? undefined : "elsewhere" })}>
          {T.inbox.withAnotherOffice}
        </Chip>
      ) : null}
    </ChipGroup>
  );
}

export function DepartmentCases({ params, department, block }: { params: Params; department: string; block: InboxCounts }) {
  const router = useRouter();
  const setFilters = useFilters(params);
  const people = useDepartmentPeople(department);
  const stages = useStageOptions();
  const offset = offsetOf(params);
  const closure = params.closure === "closed" ? "closed" : "open";
  const moving = closure === "closed" ? { holder: undefined, action: undefined } : {};
  const sorting = useUrlSort(params, DEPARTMENT_SORTS);
  // an incoming `case_state` (an old link) is ignored: the tab always reads both, active first
  const query = {
    office: department,
    case_state: "all",
    closure,
    ...departmentQuery(params),
    ...moving,
    ...toApiQuery(params, "department"),
    ...sorting.query,
    limit: PAGE,
    offset,
  };
  const list = useQuery({
    queryKey: [...INBOX_KEY, "claimed", query],
    queryFn: () => api<OwnershipList>("/inbox/claimed", { query }),
    placeholderData: keepPreviousData,
  });
  const officers = new Map<string, string>();
  for (const p of people.data?.items ?? []) if (!officers.has(p.user_id)) officers.set(p.user_id, p.full_name);
  const units = people.data?.units ?? [];
  const own: OwnControl[] = [
    units.length > 0
      ? {
          key: "unit",
          kind: "select",
          label: T.inbox.unitSelect,
          options: nameOptions(units),
          placeholder: T.inbox.anyUnit,
          first: true,
        }
      : { key: "unit", kind: "text", label: T.inbox.unitSelect, first: true },
    {
      key: "officer",
      kind: "select",
      label: T.inbox.officer,
      options: [{ value: NOT_ALLOTTED, label: T.inbox.notAssignedYet }, ...[...officers.entries()].map(([value, label]) => ({ value, label }))],
      placeholder: T.inbox.anyOfficer,
      first: true,
    },
    { key: "stage", kind: "select", label: T.inbox.stage, options: stages, placeholder: T.inbox.anyStage, first: true },
    {
      key: "holder",
      kind: "select",
      label: T.inbox.holder,
      options: ["department", "elsewhere"].map((v) => ({ value: v, label: T.inbox.holders[v]! })),
      placeholder: T.inbox.holders[""],
      more: true,
    },
    {
      key: "action",
      kind: "select",
      label: T.inbox.action,
      options: ["overdue", "due_week"].map((v) => ({ value: v, label: T.inbox.actionOptions[v]! })),
      placeholder: T.inbox.actionOptions[""],
      more: true,
    },
  ];
  const columns: Column<Ownership>[] = [
    // design portal-screen-fixes-work, decision 4: Ready to Close and Closed are marks of the case, under its number
    {
      key: "case",
      header: T.inbox.case,
      primary: true,
      sort: { key: "case_no", type: "caseNo", label: T.list.sortNames.caseNo },
      cell: (r) => <CaseCell c={r.case} marks={[closureMark(r.case)]} />,
    },
    { key: "allot", header: T.inbox.unitOfficer, cell: (r) => <AllotmentCell row={r} /> },
    { key: "stage", header: T.inbox.stage, cell: (r) => <StageCell stage={r.stage} /> },
    {
      key: "next",
      header: T.inbox.nextHearingCol,
      sort: { key: "next_hearing", type: "date", firstDir: "asc" },
      cell: (r) => <HearingDate next={r.case.next_hearing} status={r.case.status} />,
    },
    { key: "holder", header: T.inbox.fileWith, cell: (r) => <HolderCell custody={r.custody} /> },
    { key: "open", header: <span className="visually-hidden">{T.inbox.actions}</span>, hideOnPhone: true, width: "var(--s6)", cell: () => <Chevron /> },
  ];
  const unfiltered = closure === "closed" ? (block.claimed_closed ?? null) : (block.claimed_open ?? null);
  return (
    <section className="stack" aria-label={T.tabs.inbox.department}>
      <div className={s.switchRow}>
        <ClosureSwitch
          value={closure}
          onChange={(v) =>
            setFilters(v === "closed" ? { closure: "closed", action: undefined, holder: undefined } : { closure: undefined })
          }
        />
        {closure === "closed" ? null : <DepartmentChips params={params} />}
      </div>
      {/* design portal-ui-polish-2, decision 23: Layout B with Words as the hero; Unit, Officer, Stage, Next Hearing and
          Case Type on the right; Year, Court, File Is With and Action under More Filters */}
      <FilterBar
        list="department"
        layout="card"
        hero="q"
        more={DEPARTMENT_MORE}
        params={params}
        own={closure === "closed" ? own.filter((o) => o.key !== "holder" && o.key !== "action") : own}
        wordsLabel={T.filters.wordsShort}
        wordsHint={T.filters.wordsHint}
        countLine={
          list.data ? <CountLine total={list.data.total} of={unfiltered} filtered={isFiltered(params, DEPARTMENT_KEYS)} /> : null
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
              defaultLabel={closure === "closed" ? T.list.defaults.newestClosure : T.list.defaults.department}
            />
          ) : null}
          <DataTable
            caption={T.tabs.inbox.department}
            columns={columns}
            sort={sorting.sort}
            onSort={sorting.setSort}
            onStackedChange={sorting.setStacked}
            rows={list.data.items}
            rowKey={(r) => r.id}
            onRowClick={(r) => router.push(casePath(r.case.ref_no))}
            rowLabel={(r) => T.inbox.openCase(r.case.case_no_text || r.case.ref_no)}
            empty={
              isFiltered(params, DEPARTMENT_KEYS) ? (
                <NoCaseMatches params={params} list="department" />
              ) : (
                <EmptyState title={T.inbox.nothingWaiting}>
                  {closure === "closed" ? T.inbox.emptyViews.departmentClosed : T.inbox.emptyViews.department}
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
