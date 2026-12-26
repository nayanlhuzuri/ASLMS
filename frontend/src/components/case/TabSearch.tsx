"use client";

/**
 * The case page's list toolbar (design list-search, round 4, decision 25): a tab's server search (`q`, 300 ms, Enter at
 * once, at least 2 letters), its order (the Sort By select and the order line) and its count ("1 of 12 notes"), on the
 * tab's one toolbar line beside its own controls (Show Former, Hide Corrected Notes, Show Archived, the kind select).
 * The search box shows above 10 rows or with a search set (decision 8); Sort By shows always for a list that is not a
 * table and, for a table, while it is drawn as cards (decision 33). The state is local to the tab (decision 5): each new
 * search or order goes back to the first page.
 */
import type { ReactNode } from "react";

import { ListCount, ListSearch, ListSort, ListToolbar, OrderLine, type SortOption } from "@/components/ui";
import { searchShown } from "@/lib/listSearch";
import type { ListState } from "@/lib/useListState";

export interface TabWords {
  searchLabel: string;
  placeholder: string;
  noun: string;
  nounOne: string;
  defaultOrder?: string;
}

export function TabToolbar({
  state,
  words,
  options,
  total,
  totalAll,
  sortAlways = false,
  busy,
  label,
  children,
}: {
  state: ListState;
  words: TabWords;
  /** The list's sorts; none for a list read in one order (the timeline). */
  options?: SortOption[];
  /** The answer's `total` (after the search) and `total_all` (before it, null without a search). */
  total: number | null | undefined;
  totalAll: number | null | undefined;
  /** A list that is not a table: Sort By at every width. */
  sortAlways?: boolean;
  busy?: boolean;
  /** The line's name when it holds no search box. */
  label: string;
  children?: ReactNode;
}) {
  const before = totalAll ?? total;
  const searching = state.applied !== "";
  const showSearch = searchShown(before, state.q);
  // an empty list with no search set has nothing to order or count: only the tab's own controls stay
  const empty = (before ?? 0) === 0 && !searching && state.q === "";
  const ordered = !empty && options && options.length > 0 && words.defaultOrder;
  if (!showSearch && !ordered && !children) return null;
  return (
    <ListToolbar
      label={showSearch ? undefined : label}
      search={
        showSearch ? (
          <ListSearch
            label={words.searchLabel}
            placeholder={words.placeholder}
            value={state.q}
            onChange={state.setQ}
            onEnter={state.apply}
            onClear={state.clear}
            minChars={2}
            busy={busy && searching}
          />
        ) : undefined
      }
      sort={
        ordered && (sortAlways || state.stacked) ? (
          <ListSort options={options} sort={state.sort} onSort={state.setSort} defaultLabel={words.defaultOrder!} />
        ) : undefined
      }
      order={ordered ? <OrderLine options={options} sort={state.sort} defaultLabel={words.defaultOrder!} onReset={state.resetSort} /> : undefined}
      count={showSearch ? <ListCount shown={total} total={before} noun={words.noun} nounOne={words.nounOne} searching={searching} /> : undefined}
    >
      {children}
    </ListToolbar>
  );
}

/** The `q`, `sort` and `dir` a tab sends (the default order sends neither). */
export function tabQuery(state: ListState, { dirOnly = false }: { dirOnly?: boolean } = {}): { q?: string; sort?: string; dir?: "asc" | "desc" } {
  const out: { q?: string; sort?: string; dir?: "asc" | "desc" } = {};
  if (state.applied) out.q = state.applied;
  if (state.sort) {
    if (!dirOnly) out.sort = state.sort.key;
    out.dir = state.sort.dir;
  }
  return out;
}
