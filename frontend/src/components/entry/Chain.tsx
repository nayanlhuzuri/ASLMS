"use client";

/**
 * The Case Chain panel at the top of the Linked Cases tab (design manual-case-entry, decisions 45 to 47 and 55): the
 * earlier stages (lower courts) above this case and the later stages (higher courts) below it, each with its court,
 * relation, who linked it and when; a stage the reader cannot open is plain text. Link Another Stage (a case found
 * among those the reader can open, its position and relation, a note) and End Link (a reason; the link is kept on
 * record as ended) by `cases.enter` and the holder rule as the page can see it (the API checks the exact rule). The
 * court's lower-court details are offered as suggestions: Link when ASLMS holds the case, Enter This Case (the Enter a
 * Case form with the court and number filled in) when it does not.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import {
  Badge,
  Button,
  buttonClass,
  CaseLink,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Loading,
  RadioGroup,
  SelectField,
  TextArea,
  TextField,
  useToast,
} from "@/components/ui";
import { api } from "@/lib/api/client";
import { caseKey, useCase, useCaseChain, useMe } from "@/lib/api/hooks";
import type { CaseDetail, CaseSearchList, ChainItem, ChainRelation, ChainSuggestions } from "@/lib/api/types";
import { can } from "@/lib/can";
import { holderLike } from "@/lib/caseEntry";
import { formatDate } from "@/lib/format";
import { labelFor } from "@/lib/displayLabels";
import { ENTRY_ERRORS, T } from "@/lib/messages";
import { queryString } from "@/lib/params";
import { apiCasePath } from "@/lib/refs";
import { useAction } from "@/lib/useAction";

import { actingOffice } from "./CaseEntry";
import s from "./entry.module.css";

const H = T.chain;
const RELATIONS: readonly ChainRelation[] = ["appeal", "revision", "review", "writ", "transfer", "execution", "other"];

/** The court and relation line of a stage. */
export function stageLine(item: Pick<ChainItem, "court" | "link">): string {
  const court = item.court ? item.court.name : null;
  const relation = item.link ? labelFor(H.relations, item.link.relation) : null;
  return [court, relation].filter(Boolean).join(" · ");
}

/** The Enter a Case address of a suggestion the reader may enter (decision 46). */
export function enterHref(enter: { court_id: string; number_as_printed: string | null }): string {
  return `/case-entries/new${queryString({ court: enter.court_id, printed: enter.number_as_printed ?? undefined })}`;
}

function Stage({ item, canEnd, onEnd }: { item: ChainItem; canEnd: boolean; onEnd: (item: ChainItem) => void }) {
  const parties =
    item.petitioner_summary || item.respondent_summary ? `${item.petitioner_summary ?? "—"} ${T.vs} ${item.respondent_summary ?? "—"}` : null;
  return (
    <li className={s.stage}>
      <span className={s.case}>
        <CaseLink value={{ ref_no: item.ref_no, case_no_text: item.case_no_text }} visible={item.visible} />
        {item.visible ? null : <span className="muted">{H.hiddenNote}</span>}
      </span>
      <span className={s.meta}>{stageLine(item)}</span>
      {parties ? <span className={s.parties}>{parties}</span> : null}
      {item.link ? (
        <span className="muted">
          {item.link.source === "suggestion" ? `${H.fromSuggestion} · ` : null}
          {H.linkedBy(item.link.linked_by ?? T.entry.systemBy, formatDate(item.link.linked_at))}
        </span>
      ) : null}
      {item.link?.note ? <span>{item.link.note}</span> : null}
      {canEnd && item.link ? (
        <span className={s.stageActions}>
          <Button variant="ghost" size="sm" onClick={() => onEnd(item)}>
            {H.endButton}
          </Button>
        </span>
      ) : null}
    </li>
  );
}

export function CaseChain({ caseRef }: { caseRef: string }) {
  const me = useMe();
  const overview = useCase(caseRef);
  const chain = useCaseChain(caseRef);
  const toast = useToast();
  const queryClient = useQueryClient();
  const [linking, setLinking] = useState<{ caseId?: string; caseText?: string; lowerRow?: string } | null>(null);
  const [ending, setEnding] = useState<ChainItem | null>(null);
  const c = overview.data;
  const may = !!c && can(me.data, "cases.enter") && holderLike(me.data, c);
  const suggestions = useQuery({
    queryKey: [...caseKey(caseRef), "chain", "suggestions"],
    queryFn: () => api<ChainSuggestions>(apiCasePath(caseRef, "chain/suggestions")),
    enabled: !!chain.data,
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: [...caseKey(caseRef), "chain"] });
  const offered = (suggestions.data?.items ?? []).filter((x) => x.action !== "none");
  return (
    <section className="card stack" aria-labelledby="case-chain">
      <div className={s.recordHead}>
        <h2 id="case-chain">{H.title}</h2>
        {may ? (
          <Button variant="secondary" onClick={() => setLinking({})}>
            {H.linkButton}
          </Button>
        ) : null}
      </div>
      <p className="muted">{H.intro}</p>
      {chain.isPending ? <Loading lines={2} /> : null}
      <ErrorBanner error={chain.error} onRetry={() => void chain.refetch()} />
      {chain.data ? (
        chain.data.earlier.length === 0 && chain.data.later.length === 0 ? (
          <EmptyState compact>{H.noneText}</EmptyState>
        ) : (
          <ol className={s.chain} aria-label={H.title}>
            {chain.data.earlier.map((item) => (
              <Stage key={item.link?.id ?? item.ref_no} item={item} canEnd={may} onEnd={setEnding} />
            ))}
            <li className={s.stage} data-current="true" aria-current="true">
              <span className={s.case}>
                <CaseLink value={{ ref_no: chain.data.case.ref_no, case_no_text: chain.data.case.case_no_text }} visible={false} />
                <Badge tone="info">{H.thisCase}</Badge>
              </span>
              {chain.data.case.court ? <span className={s.meta}>{chain.data.case.court.name}</span> : null}
            </li>
            {chain.data.later.map((item) => (
              <Stage key={item.link?.id ?? item.ref_no} item={item} canEnd={may} onEnd={setEnding} />
            ))}
          </ol>
        )
      ) : null}
      {offered.length > 0 ? (
        <section className="stack" aria-labelledby="chain-suggestions">
          <h3 id="chain-suggestions">{H.suggestionsTitle}</h3>
          <ul className={s.list}>
            {offered.map((x) => (
              <li key={x.lower_court_row_id} className={s.listRow}>
                <span className={s.case}>
                  <span className="cno">{x.case_no_text ?? "—"}</span>
                  <span className={s.meta}>
                    {[x.court_name, H.levels[x.level] ?? null, x.decision_date ? H.decidedOn(formatDate(x.decision_date)) : null]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </span>
                {x.action === "link" && x.case && may ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setLinking({
                        caseId: x.case!.case_id ?? undefined,
                        caseText: x.case!.case_no_text ?? x.case!.ref_no,
                        lowerRow: x.lower_court_row_id,
                      })
                    }
                  >
                    {H.suggestionLinkButton}
                  </Button>
                ) : x.action === "enter" && x.enter && can(me.data, "cases.enter") ? (
                  <Link href={enterHref(x.enter)} className={buttonClass("secondary", "sm")}>
                    {H.suggestionEnterButton}
                  </Link>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {linking && c ? (
        <LinkStage
          c={c}
          caseRef={caseRef}
          preset={linking}
          onClose={() => setLinking(null)}
          onDone={() => {
            setLinking(null);
            toast(H.linkedToast);
            void refresh();
          }}
        />
      ) : null}
      {ending && c ? (
        <EndLink
          c={c}
          caseRef={caseRef}
          item={ending}
          onClose={() => setEnding(null)}
          onDone={() => {
            setEnding(null);
            toast(H.endedToast);
            void refresh();
          }}
        />
      ) : null}
    </section>
  );
}

function LinkStage({
  c,
  caseRef,
  preset,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  preset: { caseId?: string; caseText?: string; lowerRow?: string };
  onClose: () => void;
  onDone: () => void;
}) {
  const me = useMe();
  const [q, setQ] = useState("");
  const [words, setWords] = useState("");
  const [other, setOther] = useState(preset.caseId ?? "");
  // a suggestion is a lower court's case: an earlier stage
  const [position, setPosition] = useState<"earlier" | "later" | "">(preset.lowerRow ? "earlier" : "");
  const [relation, setRelation] = useState<ChainRelation | "">("");
  const [note, setNote] = useState("");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const found = useQuery({
    queryKey: ["cases", "search", "chain", words],
    queryFn: () => api<CaseSearchList>("/cases/search", { query: { q: words, visible_only: true, limit: 10 } }),
    enabled: words.length >= 3,
  });
  const results = (found.data?.items ?? []).filter((x) => x.case.id !== c.id);

  async function save() {
    setTried(true);
    if (!other || !position || !relation) return;
    const out = await action.run(() =>
      api(apiCasePath(caseRef, "chain"), {
        method: "POST",
        body: {
          other_case: other,
          relation,
          position,
          note: note.trim() || null,
          lower_court_row_id: preset.lowerRow ?? null,
          office_code: actingOffice(me.data, c),
        },
      }),
    );
    if (out.ok) onDone();
  }

  return (
    <ConfirmDialog
      open
      wide
      title={H.linkTitle}
      subtitle={c.identity.case_no_text ?? c.ref_no}
      confirmLabel={H.linkSaveButton}
      busy={action.busy}
      error={action.error}
      messages={ENTRY_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      {preset.caseId ? (
        <p>
          <span className="cno">{preset.caseText}</span>
        </p>
      ) : (
        <>
          {/* inside the dialog's form: Enter in the field searches, never links */}
          <div className="row" role="search" aria-label={H.findField}>
            <TextField
              label={H.findField}
              hint={H.findHint}
              maxLength={200}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key !== "Enter") return;
                e.preventDefault();
                if (q.trim().length >= 3) setWords(q.trim());
              }}
            />
            <Button variant="secondary" disabled={q.trim().length < 3} busy={found.isFetching} onClick={() => setWords(q.trim())}>
              {T.kit.search}
            </Button>
          </div>
          <ErrorBanner error={found.error} />
          {found.data ? (
            results.length === 0 ? (
              <EmptyState compact>{H.noResultsText}</EmptyState>
            ) : (
              <RadioGroup
                legend={H.resultsLegend}
                name="chain-other"
                value={other}
                onChange={setOther}
                error={tried && !other ? T.entry.required : undefined}
                options={results.map((x) => ({
                  value: x.case.id,
                  label: x.case.case_no_text ?? x.case.ref_no,
                  hint:
                    x.case.petitioner_summary || x.case.respondent_summary
                      ? `${x.case.petitioner_summary ?? "—"} ${T.vs} ${x.case.respondent_summary ?? "—"}`
                      : undefined,
                }))}
              />
            )
          ) : tried && !other ? (
            <p className={s.differs}>{T.entry.required}</p>
          ) : null}
        </>
      )}
      <RadioGroup
        legend={H.positionField}
        name="chain-position"
        value={position}
        onChange={(v) => setPosition(v as "earlier" | "later")}
        error={tried && !position ? T.entry.required : undefined}
        options={(["earlier", "later"] as const).map((p) => ({ value: p, label: H.positions[p]! }))}
      />
      <SelectField
        label={H.relationField}
        required
        placeholder={H.relationPlaceholder}
        value={relation}
        error={tried && !relation ? T.entry.required : undefined}
        options={RELATIONS.map((r) => ({ value: r, label: H.relations[r]! }))}
        onChange={(e) => setRelation(e.target.value as ChainRelation)}
      />
      <TextArea label={H.noteField} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
    </ConfirmDialog>
  );
}

function EndLink({
  c,
  caseRef,
  item,
  onClose,
  onDone,
}: {
  c: CaseDetail;
  caseRef: string;
  item: ChainItem;
  onClose: () => void;
  onDone: () => void;
}) {
  const me = useMe();
  const [reason, setReason] = useState("");
  const [tried, setTried] = useState(false);
  const action = useAction();
  const bad = !reason.trim() || reason.trim().length > 300;
  async function save() {
    setTried(true);
    if (bad || !item.link) return;
    const out = await action.run(() =>
      api(`${apiCasePath(caseRef, "chain")}/${item.link!.id}/end`, {
        method: "POST",
        body: { reason: reason.trim(), office_code: actingOffice(me.data, c) },
      }),
    );
    if (out.ok) onDone();
  }
  return (
    <ConfirmDialog
      open
      title={H.endTitle}
      subtitle={item.case_no_text ?? item.ref_no}
      confirmLabel={H.endButton}
      danger
      busy={action.busy}
      error={action.error}
      messages={ENTRY_ERRORS}
      onConfirm={() => void save()}
      onClose={onClose}
    >
      <p>{H.endIntro}</p>
      <TextArea
        label={H.endReasonField}
        hint={H.endReasonHint}
        required
        maxLength={300}
        value={reason}
        error={tried && bad ? H.endReasonHint : undefined}
        onChange={(e) => setReason(e.target.value)}
      />
    </ConfirmDialog>
  );
}
