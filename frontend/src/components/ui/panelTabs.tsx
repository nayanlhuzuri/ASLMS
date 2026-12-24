"use client";

/**
 * In-page tabs (design system-health-tabs, decision 17): a `tablist` of buttons with arrow keys and `aria-controls`;
 * only the active panel is drawn, so state that must survive a switch lives above. Each tab may carry a count, shown
 * short ("5/5") with its words for a screen reader ("5 of 5 Working"), and an attention mark. Extracted from the
 * request console's private `ModalTabs`, which keeps its DOM ids (`<prefix>-tab-<key>`, `<prefix>-panel-<key>`).
 */
import type { KeyboardEvent, ReactNode } from "react";

import { TabMarkDot, type TabMark } from "./layout";
import s from "./panelTabs.module.css";

export interface PanelTab<K extends string = string> {
  key: K;
  label: string;
  /** The short count drawn after the label ("5/5"); hidden from a screen reader, which reads `countLabel`. */
  count?: string | null;
  countLabel?: string | null;
  mark?: TabMark | null;
}

export function PanelTabs<K extends string>({
  tabs,
  active,
  onSelect,
  label,
  idPrefix,
  children,
}: {
  tabs: readonly PanelTab<K>[];
  active: K;
  onSelect: (tab: K) => void;
  label: string;
  idPrefix: string;
  children: ReactNode;
}) {
  function onKey(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const delta = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    const edge = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
    if (!delta && edge === null) return;
    e.preventDefault();
    const next = tabs[edge ?? (index + delta + tabs.length) % tabs.length]!.key;
    onSelect(next);
    document.getElementById(`${idPrefix}-tab-${next}`)?.focus();
  }
  return (
    <div>
      <div role="tablist" aria-label={label} className={s.tablist}>
        {tabs.map((t, i) => (
          <button
            key={t.key}
            id={`${idPrefix}-tab-${t.key}`}
            type="button"
            role="tab"
            className={s.tab}
            aria-selected={active === t.key}
            aria-controls={`${idPrefix}-panel-${t.key}`}
            tabIndex={active === t.key ? 0 : -1}
            onClick={() => onSelect(t.key)}
            onKeyDown={(e) => onKey(e, i)}
          >
            {t.label}
            {t.count ? (
              <span className={s.count} aria-hidden="true">
                {t.count}
              </span>
            ) : null}
            {t.countLabel ? <span className="visually-hidden"> ({t.countLabel})</span> : null}
            <TabMarkDot mark={t.mark} />
          </button>
        ))}
      </div>
      <div id={`${idPrefix}-panel-${active}`} role="tabpanel" aria-labelledby={`${idPrefix}-tab-${active}`} className="stack">
        {children}
      </div>
    </div>
  );
}
