"use client";

/**
 * The "updating" state of the UI kit (design filter-loading, decision 1): an area whose data is being fetched again
 * after a filter, tab, sort, search word, date or page change, with the earlier content still on screen. A thin bar
 * sweeps along the top edge of the area in the orange marker tone, the earlier content is dimmed and `inert` (neither
 * the pointer nor the keyboard reaches it; the filters outside the area stay usable), the area carries `aria-busy` and a
 * visually hidden polite status beside it, outside the busy element so it is not held back, says "Updating…" once per
 * update. Focus inside the content when it turns inert waits on the area and goes back when the update ends.
 *
 * It is driven by React Query's state (`isUpdating`: fetching with placeholder data, that is the earlier key's data),
 * never by a timer of its own: the timers here only keep a fast answer from flickering (shown after about 150 ms, then
 * for at least about 300 ms). It ends on success and on error alike, because both end the fetch. Under
 * `prefers-reduced-motion: reduce` the bar stands still and the dimming has no transition. The `Loading` skeleton
 * stays for the first load only, when nothing is on screen yet.
 */
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

import { T } from "@/lib/messages";

import { cx } from "./controls";
import { usePrefersReducedMotion } from "./motion";
import s from "./updating.module.css";

/** A fetch quicker than this never shows the updating state. */
export const UPDATING_DELAY_MS = 150;
/** Once shown, the updating state stays at least this long, so it never flickers. */
export const UPDATING_MIN_MS = 300;

/** The part of a React Query result the updating state reads. */
export interface FetchState {
  isFetching: boolean;
  isPlaceholderData: boolean;
}

/** True while any of the queries fetches for a changed key with the earlier key's data on screen. */
export function isUpdating(...queries: (FetchState | null | undefined)[]): boolean {
  return queries.some((q) => !!q && q.isFetching && q.isPlaceholderData);
}

/**
 * `keepPreviousData` within one subject: the earlier data stays on screen only when the earlier query key starts with
 * the same first `parts` parts as this one (the same case, the same name), so another subject's rows are never shown
 * as if they were this one's. For `placeholderData`.
 */
export function keepPreviousWithin(key: readonly unknown[], parts: number) {
  const subject = JSON.stringify(key.slice(0, parts));
  return <D,>(previous: D | undefined, previousQuery?: { queryKey: readonly unknown[] }): D | undefined =>
    previousQuery && JSON.stringify(previousQuery.queryKey.slice(0, parts)) === subject ? previous : undefined;
}

/** Whether to show the updating state for `active`: after `UPDATING_DELAY_MS`, then for at least `UPDATING_MIN_MS`. */
export function useUpdating(active: boolean): boolean {
  const [shown, setShown] = useState(false);
  const shownAt = useRef(0);
  useEffect(() => {
    if (active === shown) return;
    if (active) {
      const timer = setTimeout(() => {
        shownAt.current = Date.now();
        setShown(true);
      }, UPDATING_DELAY_MS);
      return () => clearTimeout(timer);
    }
    // the fetch ended (with data or with an error): keep the state for the rest of its minimum, then clear it
    const left = Math.max(0, UPDATING_MIN_MS - (Date.now() - shownAt.current));
    const timer = setTimeout(() => setShown(false), left);
    return () => clearTimeout(timer);
  }, [active, shown]);
  return shown;
}

/**
 * Wraps the content of a filtered list, figure set or chart. `active` is `isUpdating(query)` (or, on Insights, also
 * the debounce before the request). `className` goes on the content box (for example `stack`). `interactive` keeps the
 * dimmed content clickable, for content that is itself a filter (the Insights figures and charts).
 */
export function Updating({
  active,
  children,
  className,
  interactive = false,
  label,
}: {
  active: boolean;
  children: ReactNode;
  className?: string;
  interactive?: boolean;
  /** The area's accessible name, when it has one. */
  label?: string;
}) {
  const shown = useUpdating(active);
  const still = usePrefersReducedMotion();
  const stale = shown && !interactive;
  const areaRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLDivElement>(null);
  const parked = useRef<HTMLElement | null>(null);
  // `inert` is set here, not as a prop, so focus inside the content (a page or sort button just pressed) is moved to the
  // area before the content turns inert (the browser would drop it to the page), and given back when the update ends
  // if nothing else took it meanwhile
  useLayoutEffect(() => {
    const area = areaRef.current;
    const content = contentRef.current;
    if (!area || !content) return;
    if (stale) {
      const focused = document.activeElement;
      if (focused instanceof HTMLElement && content.contains(focused)) {
        parked.current = focused;
        area.setAttribute("tabindex", "-1");
        area.focus({ preventScroll: true });
      }
      content.setAttribute("inert", "");
      return;
    }
    content.removeAttribute("inert");
    const back = parked.current;
    parked.current = null;
    if (back && back.isConnected && document.activeElement === area) back.focus({ preventScroll: true });
    // focus left on the area (its element gone with the new rows) stays there rather than dropping to the page
    if (document.activeElement !== area) area.removeAttribute("tabindex");
  }, [stale]);
  return (
    <div className={s.root}>
      <div
        ref={areaRef}
        className={s.area}
        aria-busy={shown ? true : undefined}
        aria-label={label}
        data-updating={shown ? "" : undefined}
      >
        {shown ? (
          <span className={s.bar} data-still={still ? "" : undefined} data-updating-bar="" aria-hidden="true">
            <i className={s.sweep} />
          </span>
        ) : null}
        <div ref={contentRef} className={cx(s.content, className)} data-stale={shown ? (interactive ? "interactive" : "") : undefined}>
          {children}
        </div>
      </div>
      {/* as the kit's Loading: the status comes with its words, once per update, and goes with the state; it sits beside
          the busy element, never inside it, because assistive technology may hold back changes inside a busy region */}
      {shown ? (
        <span className="visually-hidden" role="status" aria-live="polite">
          {T.updating}
        </span>
      ) : null}
    </div>
  );
}
