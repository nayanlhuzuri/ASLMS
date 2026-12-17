"use client";

/**
 * Find Cases Like This (design similar-and-summaries-portal, decisions 15 to 17): the kit `Modal` on All Court Orders.
 * The officer describes the issue in the court's terms (10 to 2,000 characters); the words go to the local search
 * model only, and ASLMS records that a search was made, not the words. The tab's Search Filters apply and show as
 * read-only chips; the chosen cases are never sent (finding cases like a description inside ten chosen cases is not
 * what the officer means). "Find Cases" is the dialog's primary until there are results; then "Ask About These Cases"
 * is, with "Search Again" beside it, the earlier results kept under the kit's updating state while the new search runs.
 * The results' links open in new tabs, so the dialog and its results stay; the last results stay while the page is
 * open (`last` is the page's), never across a reload. Every refusal in words (`SIMILAR_ERRORS`).
 */
import { useQueryClient } from "@tanstack/react-query";

import { FilterChips } from "@/components/filters/FilterChips";
import { Button, CharCounter, EmptyState, ErrorBanner, ListCount, Modal, TextArea, Updating } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { AssistantStatus, SimilarCase, SimilarSearch } from "@/lib/api/types";
import { questionsLeft } from "@/lib/assistant";
import { can } from "@/lib/can";
import { SIMILAR_ERRORS, T } from "@/lib/messages";
import { filterChips, filtersBody, type ResearchFilters } from "@/lib/research";

import { SimilarTable } from "./SimilarTable";
import s from "./similar.module.css";

const M = T.similar;
export const DESCRIPTION_MIN = 10;
export const DESCRIPTION_MAX = 2000;

export interface LastSearch {
  description: string;
  out: SimilarSearch | null;
  error: unknown;
  busy: boolean;
}

export const NO_SEARCH: LastSearch = { description: "", out: null, error: null, busy: false };

/** Decision 16: the body `POST /assistant/similar-cases` takes: the description and the filters in view without `cases`. */
export function searchBody(description: string, filters: ResearchFilters) {
  return { description: description.trim(), filters: filtersBody({ ...filters, cases: [] }) };
}

export function FindCasesDialog({
  open,
  onClose,
  status,
  statusKey,
  filters,
  actLabels,
  last,
  onLast,
  onAsk,
}: {
  open: boolean;
  onClose: () => void;
  status: AssistantStatus | undefined;
  /** the Assistant status's query key, read again after `similar_unavailable` or `filters_unavailable` */
  statusKey: readonly unknown[];
  filters: ResearchFilters;
  actLabels?: ReadonlyMap<string, string>;
  /** the page's last search (kept while the page is open) */
  last: LastSearch;
  onLast: (next: LastSearch | ((old: LastSearch) => LastSearch)) => void;
  /** decision 17: ask about these cases */
  onAsk: (items: SimilarCase[]) => void;
}) {
  const queryClient = useQueryClient();
  const me = useMe();
  const documents = can(me.data, "documents.view");
  const description = last.description;
  const left = questionsLeft(status);
  const chips = filterChips({ ...filters, cases: [] }, actLabels);
  const length = description.trim().length;
  const canSend = !last.busy && length >= DESCRIPTION_MIN && description.length <= DESCRIPTION_MAX;
  const items = last.out?.items ?? [];

  async function search() {
    if (!canSend) return;
    onLast((old) => ({ ...old, busy: true, error: null }));
    try {
      const out = await api<SimilarSearch>("/assistant/similar-cases", { method: "POST", body: searchBody(description, filters) });
      onLast((old) => ({ ...old, out, busy: false }));
      void queryClient.invalidateQueries({ queryKey: statusKey });
    } catch (err) {
      onLast((old) => ({ ...old, error: err, busy: false }));
      if (err instanceof ApiError && (err.code === "similar_unavailable" || err.code === "filters_unavailable")) {
        void queryClient.invalidateQueries({ queryKey: statusKey });
      }
    }
  }

  const footer = (
    <>
      <Button variant="secondary" onClick={onClose}>
        {M.cancel}
      </Button>
      {last.out ? (
        <>
          <Button variant="secondary" busy={last.busy} disabled={!canSend} onClick={() => void search()}>
            {M.searchAgain}
          </Button>
          {items.length > 0 ? <Button onClick={() => onAsk(items)}>{M.askAboutThese}</Button> : null}
        </>
      ) : (
        <Button busy={last.busy} disabled={!canSend} onClick={() => void search()}>
          {M.findCases}
        </Button>
      )}
    </>
  );

  return (
    <Modal open={open} title={M.find} onClose={onClose} footer={footer}>
      <div className={s.dialogBody} data-ui="find-cases">
        <TextArea
          label={M.describe}
          hint={M.describeHint}
          value={description}
          rows={4}
          maxLength={DESCRIPTION_MAX}
          onChange={(e) => onLast((old) => ({ ...old, description: e.target.value }))}
        />
        <p className={s.hint}>
          <CharCounter value={description} max={DESCRIPTION_MAX} min={DESCRIPTION_MIN} />
          {left !== null ? <> · {M.questionsLeft(left)}</> : null}
        </p>
        {chips.length > 0 || filters.cases.length > 0 ? (
          <div className={s.chipLine}>
            {chips.length > 0 ? (
              <>
                <p className={s.line}>{M.filtersApply}</p>
                <FilterChips chips={chips} label={T.assistant.filters.panel} />
              </>
            ) : null}
            {filters.cases.length > 0 ? <p className={s.hint}>{M.casesNotUsed}</p> : null}
          </div>
        ) : null}
        <ErrorBanner error={last.error} messages={SIMILAR_ERRORS} />
        {last.out ? (
          <Updating active={last.busy} className={s.results} label={M.lastSearch}>
            <h3 className="h3">{M.lastSearch}</h3>
            {last.out.retrieval.kind === "words_only" ? <p className={s.hint}>{T.assistant.research.wordsOnly}</p> : null}
            {items.length === 0 ? (
              <EmptyState compact title={M.noneTitle}>
                {M.noneText}
              </EmptyState>
            ) : (
              <>
                <ListCount shown={items.length} noun={M.casesNoun} nounOne={M.caseNoun} searching={false} />
                <SimilarTable rows={items} mode="search" searchId={last.out.search_id} documents={documents} />
              </>
            )}
          </Updating>
        ) : null}
      </div>
    </Modal>
  );
}
