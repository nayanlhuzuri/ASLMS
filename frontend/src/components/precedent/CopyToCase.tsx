"use client";

/**
 * Copy to Note (design precedent-notes-portal, decision 17; parent decision 24): first the dialog "Copy This Note to a
 * Case", which finds a case the reader can open (`GET /cases/search?visible_only=true&limit=10`, at least 3
 * characters, the pattern of the Case Chain dialog), then "Continue" reads the case's `workflow.note_mode`; then the
 * existing note dialog for that case with the copy text (the full copy within the note limit, else the brief copy with
 * its warning). The officer edits it, chooses its visibility as on every note (nothing is preset: the copy holds court
 * information and AI text only) and saves an ordinary case note. Nothing links the case note back to the precedent note.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";

import { Button, Dialog, EmptyState, ErrorBanner, Notice, RadioGroup, TextField, useToast } from "@/components/ui";
import type { NoteMode } from "@/components/workflow/NoteComposer";
import { NoteDialog } from "@/components/workflow/NoteDialog";
import { api } from "@/lib/api/client";
import { caseKey, useWorkflowCodes } from "@/lib/api/hooks";
import type { CaseDetail, CaseSearchList, PrecedentNoteView } from "@/lib/api/types";
import { T } from "@/lib/messages";
import { copyChoice } from "@/lib/precedent";
import { apiCasePath } from "@/lib/refs";

import s from "./precedent.module.css";

const P = T.precedent;
export const FIND_MIN = 3;

export function CopyToCase({
  open,
  onClose,
  view,
}: {
  open: boolean;
  onClose: () => void;
  /** the version shown: its own copy texts */
  view: Pick<PrecedentNoteView, "copy_text" | "copy_text_brief">;
}) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const codes = useWorkflowCodes(open);
  const hintId = useId();
  const [q, setQ] = useState("");
  const [words, setWords] = useState("");
  const [chosen, setChosen] = useState("");
  const [reading, setReading] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [noNote, setNoNote] = useState(false);
  const [target, setTarget] = useState<{ ref: string; mode: NoteMode } | null>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  const found = useQuery({
    queryKey: ["cases", "search", "precedent-copy", words],
    queryFn: () => api<CaseSearchList>("/cases/search", { query: { q: words, visible_only: true, limit: 10 } }),
    enabled: open && words.length >= FIND_MIN,
  });
  const results = found.data?.items ?? [];
  const max = codes.data?.limits?.note_max_chars ?? 20000;
  const copy = copyChoice(view, max);

  function reset() {
    setQ("");
    setWords("");
    setChosen("");
    setError(null);
    setNoNote(false);
  }

  function close() {
    reset();
    onClose();
  }

  function search() {
    const w = q.trim();
    if (w.length >= FIND_MIN) {
      setWords(w);
      setChosen("");
      setNoNote(false);
    }
  }

  async function next() {
    if (!chosen) return;
    setReading(true);
    setError(null);
    setNoNote(false);
    try {
      const c = await queryClient.fetchQuery({
        queryKey: [...caseKey(chosen), "overview"],
        queryFn: () => api<CaseDetail>(apiCasePath(chosen)),
      });
      const mode = (c.workflow?.note_mode ?? null) as NoteMode | null;
      if (!mode) {
        setNoNote(true);
        return;
      }
      setTarget({ ref: chosen, mode });
      setNoteOpen(true);
      reset();
      onClose();
    } catch (err) {
      setError(err);
    } finally {
      setReading(false);
    }
  }

  return (
    <>
      <Dialog
        open={open}
        title={P.copyTitle}
        onClose={close}
        footer={
          <>
            <Button variant="secondary" onClick={close}>
              {P.cancel}
            </Button>
            <Button busy={reading} disabled={!chosen || codes.isPending} onClick={() => void next()}>
              {P.continueButton}
            </Button>
          </>
        }
      >
        <div className={s.dialogBody} data-ui="precedent-copy">
          <div className={s.search} role="search" aria-label={P.findCaseRegion}>
            {/* the hint sits under the row, so the Search button lines up with the field's box */}
            <TextField
              label={P.findCaseField}
              aria-describedby={hintId}
              maxLength={200}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                e.preventDefault();
                search();
              }}
            />
            <Button variant="secondary" disabled={q.trim().length < FIND_MIN} busy={found.isFetching} onClick={search}>
              {P.search}
            </Button>
          </div>
          <p id={hintId} className={s.hint}>
            {P.findCaseHint}
          </p>
          <ErrorBanner error={found.error} onRetry={() => void found.refetch()} />
          {found.data ? (
            results.length === 0 ? (
              <EmptyState compact>{P.noCasesText}</EmptyState>
            ) : (
              <RadioGroup
                legend={P.resultsLegend}
                name="precedent-copy-case"
                value={chosen}
                onChange={(v) => {
                  setChosen(v);
                  setNoNote(false);
                }}
                options={results.map((x) => ({
                  value: x.case.ref_no,
                  label: x.case.case_no_text ?? x.case.ref_no,
                  hint:
                    x.case.petitioner_summary || x.case.respondent_summary
                      ? `${x.case.petitioner_summary ?? "—"} ${T.vs} ${x.case.respondent_summary ?? "—"}`
                      : undefined,
                }))}
              />
            )
          ) : null}
          {noNote ? <Notice tone="warning">{P.noNoteHere}</Notice> : null}
          <ErrorBanner error={error} />
        </div>
      </Dialog>
      {target ? (
        <NoteDialog
          open={noteOpen}
          caseRef={target.ref}
          mode={target.mode}
          initialBody={copy.text}
          warning={copy.warning ?? undefined}
          onClose={() => setNoteOpen(false)}
          onDone={(text) => toast(text)}
        />
      ) : null}
    </>
  );
}
