"use client";

/**
 * The case page's Similar Cases tab (`/cases/[ref]/similar`, under More after Linked Cases; design
 * similar-and-summaries-portal, decisions 11 to 14): shown by the Assistant's rule. `GET /cases/{ref}/similar` gives the
 * state and up to ten cases in the server's order; the tab draws the state in words (switched off, still being
 * prepared, nothing to compare yet, none found) or the table, with "Show the Passage" per case. "Ask About Similar
 * Cases" (secondary; the tab has no primary) keeps the cases' numbers in the browser tab and opens All Court Orders
 * with their ids in `cases`, at most 10 in the list's order and never the focus case, in a new conversation.
 */
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button, EmptyState, ErrorBanner, ListCount, Loading, Notice } from "@/components/ui";
import { api } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { SimilarCase, SimilarCases } from "@/lib/api/types";
import { can } from "@/lib/can";
import { CASES_MAX, chosenCasesHref, rememberChosen } from "@/lib/chosenCases";
import { T } from "@/lib/messages";
import { apiCasePath } from "@/lib/refs";
import { showsAssistant } from "@/lib/routes";

import { SimilarPassage } from "./SimilarPassage";
import { SimilarTable } from "./SimilarTable";
import s from "./similar.module.css";

const M = T.similar;

export function similarKey(caseRef: string) {
  return ["similar", apiCasePath(caseRef)] as const;
}

/** Decision 14: the address of All Court Orders for these cases (the first 10), with their numbers remembered. */
export function askAboutSimilar(items: readonly SimilarCase[]): string {
  const chosen = items.slice(0, CASES_MAX);
  rememberChosen(chosen);
  return chosenCasesHref(chosen.map((c) => c.case_id));
}

export function SimilarTab({ caseRef }: { caseRef: string }) {
  const me = useMe();
  const router = useRouter();
  const allowed = showsAssistant(me.data);
  const query = useQuery({
    queryKey: similarKey(caseRef),
    queryFn: () => api<SimilarCases>(`${apiCasePath(caseRef)}/similar`),
    enabled: allowed,
    retry: false,
  });
  const [row, setRow] = useState<SimilarCase | null>(null);
  const [open, setOpen] = useState(false);
  const documents = can(me.data, "documents.view");
  if (me.isPending) return <Loading />;
  if (!allowed) return <EmptyState>{T.assistant.off}</EmptyState>;
  if (query.isPending) return <Loading />;
  if (query.error || !query.data) return <ErrorBanner error={query.error} onRetry={() => void query.refetch()} />;
  const { state, items } = query.data;
  let body;
  if (state === "off") body = <EmptyState title={M.offTitle}>{M.offText}</EmptyState>;
  else if (state === "building") body = <Notice>{M.building}</Notice>;
  else if (state === "no_vector") body = <EmptyState title={M.noVectorTitle}>{M.noVectorText}</EmptyState>;
  else if (items.length === 0) body = <EmptyState title={M.noneTitle} />;
  else {
    body = (
      <>
        <div className={s.head}>
          <div className={s.headText}>
            <ListCount shown={items.length} noun={M.casesNoun} nounOne={M.caseNoun} searching={false} />
            <p className={s.line}>{M.line}</p>
            <p className={s.hint}>
              {M.cols.closeness}: {M.closenessHint}
            </p>
          </div>
          <Button variant="secondary" onClick={() => router.push(askAboutSimilar(items))}>
            {M.askAbout}
          </Button>
        </div>
        <SimilarTable
          rows={items}
          mode="tab"
          documents={documents}
          onShow={(r) => {
            setRow(r);
            setOpen(true);
          }}
        />
      </>
    );
  }
  return (
    <section className="stack" aria-label={M.tabTitle} data-ui="similar-tab">
      {body}
      <SimilarPassage open={open} onClose={() => setOpen(false)} caseRef={caseRef} row={row} documents={documents} />
    </section>
  );
}
