"use client";

/**
 * Write a Precedent Note (design precedent-notes-portal, decisions 6 and 7): the kit `Modal` on All Court Orders. The
 * officer writes the issue (3 to 300 characters, counted on the collapsed text as the server does) and chooses Cases At
 * Most (1 to `status.precedent.cases_max`, default the most). The tab's Search Filters apply, shown read-only with the
 * note's three differences (substantive always, the default order kinds, no chosen cases). The limits come from the
 * status: the notes left today, the queue, the note in progress. "Write the Note" sends `POST
 * /assistant/precedent-notes`; on 202 the status and the list are read again and the page goes to the note with the
 * flash toast, which never holds the issue's words. Every refusal in words (`PRECEDENT_REFUSALS`); the issue stays in
 * the box (the page holds it, never storage).
 */
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { FilterChips } from "@/components/filters/FilterChips";
import { Button, CharCounter, ErrorBanner, Modal, Notice, SelectField, TextArea } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import type { AssistantStatus, PrecedentRequest } from "@/lib/api/types";
import { setFlash } from "@/lib/flash";
import { T } from "@/lib/messages";
import { PRECEDENT_REFUSALS } from "@/lib/precedent";
import { checkFilters, collapse, hasErrors, precedentChips, precedentFiltersBody, type ResearchFilters } from "@/lib/research";

import s from "./precedent.module.css";

const P = T.precedent;
export const ISSUE_MIN = 3;
export const ISSUE_MAX = 300;
export const PRECEDENT_LIST_KEY = ["assistant", "precedent-notes"] as const;

/** Decision 6: the body the route takes; `cases` only when lower than the most allowed. */
export function requestBody(issue: string, filters: ResearchFilters, cases: number, casesMax: number) {
  return {
    issue: collapse(issue),
    filters: precedentFiltersBody(filters),
    cases: cases > 0 && cases < casesMax ? cases : undefined,
  };
}

export function WriteNoteDialog({
  open,
  onClose,
  status,
  statusKey,
  filters,
  actLabels,
  issue,
  onIssue,
  onOpenMine,
  onActRefused,
}: {
  open: boolean;
  onClose: () => void;
  status: AssistantStatus | undefined;
  /** the Assistant status's query key, read again after 202 and after the refusals that change it */
  statusKey: readonly unknown[];
  filters: ResearchFilters;
  actLabels?: ReadonlyMap<string, string>;
  /** the page's last issue typed (kept while the page is open, never in storage) */
  issue: string;
  onIssue: (value: string) => void;
  /** "Open My Precedent Notes": the list card on the same tab */
  onOpenMine: () => void;
  /** `bad_filter` with an act: the act field's own line (row 275) */
  onActRefused?: () => void;
}) {
  const queryClient = useQueryClient();
  const router = useRouter();
  const p = status?.precedent;
  const casesMax = Math.max(1, p?.cases_max ?? 1);
  const [cases, setCases] = useState<number | null>(null);
  const chosen = cases !== null && cases <= casesMax ? cases : casesMax;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const inProgress = !!p?.mine?.in_progress;
  const left = p?.mine?.left_today ?? 0;
  const atLimit = !!p && left <= 0;
  const queue = p?.queue ?? 0;
  const text = collapse(issue);
  const { chips, notes } = precedentChips(filters, actLabels);
  const canSend = !busy && !inProgress && !atLimit && text.length >= ISSUE_MIN && text.length <= ISSUE_MAX && !hasErrors(checkFilters(filters));

  function close() {
    setError(null);
    onClose();
  }

  async function send() {
    if (!canSend) return;
    setBusy(true);
    setError(null);
    const body = requestBody(issue, filters, chosen, casesMax);
    try {
      const out = await api<PrecedentRequest>("/assistant/precedent-notes", { method: "POST", body });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: statusKey }),
        queryClient.invalidateQueries({ queryKey: PRECEDENT_LIST_KEY }),
      ]);
      onIssue("");
      // decision 6: the flash holds no words of the issue
      setFlash(P.queuedFlash);
      onClose();
      router.push(`/assistant/precedent-notes/${encodeURIComponent(out.note.id)}`);
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && (err.code === "precedent_in_progress" || err.code === "precedent_off" || err.code === "precedent_limit")) {
        void queryClient.invalidateQueries({ queryKey: statusKey });
      }
      if (err instanceof ApiError && err.code === "bad_filter" && body.filters?.act) onActRefused?.();
    } finally {
      setBusy(false);
    }
  }

  const footer = (
    <>
      <Button variant="secondary" onClick={close}>
        {P.cancel}
      </Button>
      <Button busy={busy} disabled={!canSend} onClick={() => void send()}>
        {P.writeButton}
      </Button>
    </>
  );

  return (
    <Modal open={open} title={P.write} onClose={close} footer={footer}>
      <div className={s.dialogBody} data-ui="write-precedent-note">
        <p className={s.line}>{P.dialogLead}</p>
        <TextArea
          label={P.issueField}
          hint={P.issueHint}
          value={issue}
          rows={3}
          onChange={(e) => onIssue(e.target.value)}
        />
        <p className={s.hint}>
          <CharCounter value={text} max={ISSUE_MAX} min={ISSUE_MIN} />
        </p>
        <SelectField
          label={P.casesField}
          hint={P.casesHint}
          value={String(chosen)}
          options={Array.from({ length: casesMax }, (_v, i) => ({ value: String(i + 1), label: String(i + 1) }))}
          onChange={(e) => setCases(Number(e.target.value))}
        />
        <div className={s.chipLine}>
          <p className={s.line}>{P.filtersLine}</p>
          <FilterChips chips={chips} label={P.filtersChips} />
          <ul className={s.notes}>
            {notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
        {p ? (
          <ul className={s.limits} data-ui="precedent-limits">
            {!atLimit ? <li>{P.leftToday(left)}</li> : null}
            {queue > 0 ? <li>{P.queueLine(queue)}</li> : null}
          </ul>
        ) : null}
        {inProgress ? (
          <div className={s.older}>
            <Notice>{P.inProgressNotice}</Notice>
            <Button
              variant="link"
              onClick={() => {
                close();
                onOpenMine();
              }}
            >
              {P.openMine}
            </Button>
          </div>
        ) : null}
        {atLimit ? <Notice tone="warning">{P.limitNotice}</Notice> : null}
        <ErrorBanner error={error} messages={PRECEDENT_REFUSALS} />
      </div>
    </Modal>
  );
}
