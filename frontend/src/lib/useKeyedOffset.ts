"use client";

/**
 * A list's page offset that goes back to the first page whenever `key` changes (a new search or a new order; design
 * list-search, decision 5), without an effect: the offset is kept with the key it was set under.
 */
import { useState } from "react";

export function useKeyedOffset(key: string): [number, (offset: number) => void] {
  const [page, setPage] = useState({ key, offset: 0 });
  const offset = page.key === key ? page.offset : 0;
  return [offset, (next: number) => setPage({ key, offset: next })];
}
