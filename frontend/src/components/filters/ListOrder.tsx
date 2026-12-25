"use client";

/**
 * A filter-form case list's order line (design list-search, round 2: decisions 33 and 35): "Order: Next Hearing
 * First" in the list's default, or "Sorted by Case Number, In Number Order" with Default Order; the Sort By select
 * beside it while the table is drawn as cards. The sort lives in the address (`useUrlSort`), so the headers, this line
 * and the select drive one state, and Clear All keeps it.
 */
import { type Column, ListSort, ListToolbar, OrderLine, type SortOption, sortOptionsOf } from "@/components/ui";
import { T } from "@/lib/messages";
import type { UrlSortState } from "@/lib/useListState";

export function ListOrder<Row>({
  columns,
  options: given,
  sorting,
  defaultLabel,
}: {
  /** A table's columns: the sortable ones are the options, and Sort By shows only while it is drawn as cards. */
  columns?: Column<Row>[];
  /** A list that is not a table: its options, and Sort By always shows (decision 33). */
  options?: SortOption[];
  sorting: UrlSortState;
  /** The list's default order in words ("Next Hearing First"). */
  defaultLabel: string;
}) {
  const options = given ?? sortOptionsOf(columns ?? []);
  if (options.length === 0) return null;
  const select = given !== undefined || sorting.stacked;
  return (
    <ListToolbar
      label={T.list.orderGroup}
      sort={select ? <ListSort options={options} sort={sorting.sort} onSort={sorting.setSort} defaultLabel={defaultLabel} /> : null}
      order={<OrderLine options={options} sort={sorting.sort} defaultLabel={defaultLabel} onReset={sorting.resetSort} />}
    />
  );
}

/** The sort keys of a table's sortable columns (for `useUrlSort`). */
export function sortKeysOf<Row>(columns: Column<Row>[]): string[] {
  return sortOptionsOf(columns).map((o) => o.key);
}
