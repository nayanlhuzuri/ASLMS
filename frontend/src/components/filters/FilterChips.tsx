"use client";

/**
 * The applied filters as chips (design portal-filters, decision 9): one per filter, each with a remove button named
 * "Remove filter <label>", and "Clear all". Removing applies at once.
 *
 * Design similar-and-summaries-portal: without `onRemove` the chips are read-only (no remove buttons and no Clear All,
 * the filters in view inside Find Cases Like This, decision 16); a chip with a `list` (the chosen cases' numbers,
 * decisions 19 and 20) names it behind a toggle that shows the list under the chips.
 */
import { useId, useState } from "react";

import { Button } from "@/components/ui";
import type { Chip } from "@/lib/filters";
import { T } from "@/lib/messages";

import s from "./filters.module.css";

type ListedChip = Chip & { list?: string[] };

export function FilterChips({
  chips,
  onRemove,
  onClearAll,
  label = T.filters.applied,
}: {
  chips: ListedChip[];
  /** left out: read-only chips */
  onRemove?: (keys: string[]) => void;
  onClearAll?: () => void;
  label?: string;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const listId = useId();
  if (chips.length === 0) return null;
  const listed = chips.find((c) => c.keys.join(",") === open && c.list?.length);
  return (
    <div className={s.actions}>
      <ul className={s.chips} aria-label={label}>
        {chips.map((c) => (
          <li key={c.keys.join(",")} className={s.chip}>
            {c.list?.length ? (
              <button
                type="button"
                className={s.chipToggle}
                aria-expanded={open === c.keys.join(",")}
                aria-controls={listId}
                onClick={() => setOpen((o) => (o === c.keys.join(",") ? null : c.keys.join(",")))}
              >
                {c.label}
              </button>
            ) : (
              <span>{c.label}</span>
            )}
            {onRemove ? (
              <button
                type="button"
                className={s.chipRemove}
                aria-label={T.filters.remove(c.label)}
                title={T.filters.remove(c.label)}
                onClick={() => onRemove(c.keys)}
              >
                ×
              </button>
            ) : null}
          </li>
        ))}
      </ul>
      {onClearAll ? (
        <Button variant="link" onClick={onClearAll}>
          {T.filters.clearAll}
        </Button>
      ) : null}
      {listed ? (
        <ul id={listId} className={s.chipList} aria-label={listed.label} data-ui="chip-list">
          {listed.list!.map((item, i) => (
            <li key={`${item}-${i}`} className="cno">
              {item}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
