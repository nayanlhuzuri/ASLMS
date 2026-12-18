"use client";

/**
 * The head of a precedent note (design precedent-notes-portal, decisions 10 and 11): the AI label strip first (the
 * server's `label` with the note's own line), the facts line, the filters it searched with as read-only chips (the fixed
 * "Substantive Orders Only" chip and the default order kinds, decision 7), the count line composed from the entries'
 * states with the words-only hint, the stopped-early and text-changed notices, and the contents line of the years.
 *
 * The portal composes these from the view's own fields rather than printing `heading_lines`, so each fact has its form
 * (dates by `formatDate`, filters as chips, notices by tone); the server's lines stay the start of the copy text.
 */
import { FilterChips } from "@/components/filters/FilterChips";
import { LabelStrip } from "@/components/summaries/SummaryBlock";
import { Notice } from "@/components/ui";
import type { AssistantFilters, PrecedentNoteView } from "@/lib/api/types";
import { formatDateTime } from "@/lib/format";
import { T } from "@/lib/messages";
import { contents, countLine, countParts, ended, stopWords } from "@/lib/precedent";
import { NO_FILTERS, precedentChips, storedFilters } from "@/lib/research";

import s from "./precedent.module.css";

const P = T.precedent;

/** Decision 10: the stored filters' chips and lines (no chosen cases: the route never stores any). */
export function noteChips(filters: Record<string, unknown> | null | undefined) {
  const f = storedFilters(filters as AssistantFilters | null) ?? NO_FILTERS;
  return precedentChips({ ...f, cases: [] });
}

export function PrecedentHead({ view, badge, extra }: { view: PrecedentNoteView; badge?: React.ReactNode; extra?: React.ReactNode }) {
  const v = view.version;
  const done = ended(v.state);
  const { chips, notes } = noteChips(view.note.filters);
  const parts = countParts(view);
  const line = done ? countLine(parts) : null;
  const retrieval = (v.retrieval ?? {}) as Record<string, unknown>;
  return (
    <div className={s.head} data-ui="precedent-head">
      <LabelStrip label={view.label} line={P.stripLine} badge={badge} extra={extra} />
      <p className={s.facts}>
        {done && v.finished_at ? (
          <>
            <span>{P.writtenFact(formatDateTime(v.finished_at))}</span>
            <span aria-hidden="true">·</span>
          </>
        ) : (
          <>
            <span>{P.askedFact(formatDateTime(v.queued_at))}</span>
            <span aria-hidden="true">·</span>
          </>
        )}
        <span>{P.versionOf(v.version, view.note.last_version)}</span>
        {v.model ? (
          <>
            <span aria-hidden="true">·</span>
            <span>
              {P.modelWord} <code className="mono">{v.model}</code>
            </span>
          </>
        ) : null}
      </p>
      <div className={s.searched}>
        <p className={s.searchedLabel}>{P.searchedLabel}</p>
        <FilterChips chips={chips} label={P.filtersChips} />
        <ul className={s.notes}>
          {notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      </div>
      {line ? <p className={s.line} data-ui="precedent-count">{line}</p> : null}
      {done && line && retrieval.kind === "words_only" ? <p className={s.hint}>{T.assistant.research.wordsOnly}</p> : null}
      {done && v.cut_short ? (
        <Notice tone="warning">{P.stoppedNotice(v.progress.done, v.progress.planned ?? v.progress.done, stopWords(v.stop_reason))}</Notice>
      ) : null}
      {view.text_changed ? <Notice tone="warning">{P.textChangedNotice}</Notice> : null}
      {view.groups.length > 0 ? (
        <nav aria-label={P.contentsLabel}>
          <ul className={s.contents}>
            {contents(view).map((c) => (
              <li key={c.anchor}>
                <a href={`#${c.anchor}`}>{P.contentsItem(c.label, c.count)}</a>
              </li>
            ))}
          </ul>
        </nav>
      ) : null}
    </div>
  );
}
