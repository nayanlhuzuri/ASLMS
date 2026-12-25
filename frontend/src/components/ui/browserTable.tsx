"use client";

/**
 * A table the API answers whole, searched and sorted in the browser (design list-search, decisions 3, 7, 8, 27, 33 and
 * 35; round 3): the kit's search above more than 10 rows (or with a search set), the sortable headers with the Sort By
 * select while the table is drawn as cards, the order line, the count "12 of 340 rows" and the no-match state. The
 * search matches the texts each row shows (`texts`); a row that `pinLast` names (the State dashboard's "Not Claimed")
 * stays the last row under any sort. A filter or a sort only acts on the rows the API returned.
 */
import type { ReactNode } from "react";

import { matchesWords, searchShown } from "@/lib/listSearch";
import type { SortState } from "@/lib/sort";
import { useListState } from "@/lib/useListState";

import { type Column, DataTable, sortByColumn, sortKeyOf, sortOptionsOf } from "./data";
import { ListCount, ListSearch, ListSort, ListToolbar, NoMatches, OrderLine } from "./listSearch";

export function BrowserTable<Row>({
  rows,
  columns,
  rowKey,
  caption,
  showCaption,
  texts,
  searchLabel,
  placeholder,
  noun,
  nounOne,
  defaultLabel,
  defaultSort,
  pinLast,
  empty,
  rowLabel,
  onRowClick,
  toolbar,
}: {
  rows: Row[];
  columns: Column<Row>[];
  rowKey: (row: Row) => string;
  caption?: ReactNode;
  showCaption?: boolean;
  /** The texts a row shows, as the search reads them (dates in the portal's format). */
  texts: (row: Row) => (string | number | null | undefined)[];
  searchLabel: string;
  placeholder?: string;
  /** The count's noun ("rows", "departments") and its singular. */
  noun: string;
  nounOne?: string;
  /** The list's default order in words ("Department Order"). */
  defaultLabel: string;
  /** The default order when it is one of the columns. */
  defaultSort?: SortState | null;
  /** A row kept last under any sort. */
  pinLast?: (row: Row) => boolean;
  empty?: ReactNode;
  rowLabel?: (row: Row) => string;
  onRowClick?: (row: Row) => void;
  /** The list's own controls on the toolbar line. */
  toolbar?: ReactNode;
}) {
  const options = sortOptionsOf(columns);
  const state = useListState({ mode: "local", search: "browser", sortKeys: columns.filter((c) => c.sort).map(sortKeyOf) });
  const searching = state.applied !== "";
  const counted = pinLast ? rows.filter((r) => !pinLast(r)) : rows;
  const matched = rows.filter((r) => matchesWords(state.applied, ...texts(r)));
  const pinned = pinLast ? matched.filter(pinLast) : [];
  const ordered = [...sortByColumn(pinLast ? matched.filter((r) => !pinLast(r)) : matched, columns, state.sort), ...pinned];
  const withSearch = searchShown(counted.length, state.q);
  const shown = pinLast ? ordered.filter((r) => !pinLast(r)).length : ordered.length;
  const line =
    withSearch || options.length > 0 || toolbar ? (
      <ListToolbar
        label={withSearch ? undefined : searchLabel}
        search={
          withSearch ? (
            <ListSearch label={searchLabel} placeholder={placeholder} value={state.q} onChange={state.setQ} onEnter={state.apply} />
          ) : null
        }
        sort={
          state.stacked && options.length > 0 ? (
            <ListSort options={options} sort={state.sort} onSort={state.setSort} defaultLabel={defaultLabel} />
          ) : null
        }
        order={options.length > 0 ? <OrderLine options={options} sort={state.sort} defaultLabel={defaultLabel} onReset={state.resetSort} /> : null}
        count={
          withSearch ? (
            <ListCount shown={shown} total={counted.length} noun={noun} nounOne={nounOne} searching={searching} />
          ) : null
        }
      >
        {toolbar}
      </ListToolbar>
    ) : null;
  return (
    <div className="stack">
      {rows.length > 0 ? line : null}
      {searching && ordered.length === 0 ? (
        <NoMatches q={state.applied} onClear={state.clear} />
      ) : (
        <DataTable
          caption={caption}
          showCaption={showCaption}
          rows={ordered}
          rowKey={rowKey}
          columns={columns}
          empty={empty}
          rowLabel={rowLabel}
          onRowClick={onRowClick}
          sort={state.sort}
          onSort={options.length > 0 ? state.setSort : undefined}
          defaultSort={defaultSort}
          onStackedChange={state.setStacked}
        />
      )}
    </div>
  );
}
