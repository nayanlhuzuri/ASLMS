"use client";

/**
 * A precedent note's own page, `/assistant/precedent-notes/[id]` with `?version=n` (design precedent-notes-portal,
 * decisions 9 to 17). The officer's own note only: the server answers 404 to anyone else, drawn as "not one of yours".
 * The issue appears here and on the list card only, never in the address, the tab's title, a toast or storage.
 *
 * - The version shown (the server's default: the latest finished, else the latest) in words: waiting with its queue
 *   place, finding the orders, "Reading n of m Orders" on the kit's progress bar, the written note, nothing found, or
 *   could not be written with its reason. While it is in progress the page reads it again every 5 s (only while the
 *   page is visible); the entries appear together when it ends.
 * - A newer version being written (Write Again) is announced above the note with its progress, read by `?version=` every
 *   5 s; when it ends the default is read again and a toast says it is ready.
 * - The head (label strip, facts, filters, count line, notices, contents), the groups by year then outcome, the
 *   entries with their citations and source dialog, Read and Left Out.
 * - The actions: Copy to Note (the page's one primary, a written version and a case reader), Write Again (once every
 *   version has ended; the primary on a failed page), Versions (n). Write Again reads the Assistant status when its
 *   dialog opens, never on the page's load, so opening a note never starts the model loading.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { STATUS_KEY, useAssistantStatus } from "@/components/assistant/Assistant";
import { LabelStrip } from "@/components/summaries/SummaryBlock";
import { Button, ConfirmDialog, EmptyState, ErrorBanner, Loading, Notice, PageHeader, ProgressBar, useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { useMe } from "@/lib/api/hooks";
import type { PrecedentCitation, PrecedentEntry as Entry, PrecedentNoteView, PrecedentRequest } from "@/lib/api/types";
import { can, canAny } from "@/lib/can";
import { T } from "@/lib/messages";
import {
  anyInProgress,
  ended,
  failedWords,
  inProgress,
  newerInProgress,
  NOTE_POLL_MS,
  notePollInterval,
  PRECEDENT_REFUSALS,
  progressWords,
  yearAnchor,
} from "@/lib/precedent";
import { CASE_READERS, showsAssistant } from "@/lib/routes";

import { CopyToCase } from "./CopyToCase";
import { LeftOut } from "./LeftOut";
import s from "./precedent.module.css";
import { PrecedentEntry } from "./PrecedentEntry";
import { PrecedentHead } from "./PrecedentHead";
import { orderLinks, PrecedentSource } from "./PrecedentSource";
import { NoteVersions } from "./NoteVersions";
import { PRECEDENT_LIST_KEY } from "./WriteNoteDialog";

const P = T.precedent;
export const BACK_HREF = "/assistant?tab=court-orders";

export function noteKey(id: string, version: string | null) {
  return ["assistant", "precedent-note", id, version ?? "default"] as const;
}

function readNote(id: string, version: string | null) {
  return api<PrecedentNoteView>(`/assistant/precedent-notes/${encodeURIComponent(id)}`, {
    query: version !== null ? { version } : undefined,
  });
}

/** The version shown while it is in progress (decision 9's first three rows). */
function InProgress({ view }: { view: PrecedentNoteView }) {
  const v = view.version;
  const strip = <LabelStrip label={view.label} line={P.stripLine} />;
  if (v.state === "queued") {
    return (
      <>
        {strip}
        <Notice>{P.queuedNotice(v.position)}</Notice>
        <p className={s.hint}>{P.leaveNote}</p>
      </>
    );
  }
  if (v.state === "searching" || !v.progress.planned) {
    return (
      <>
        {strip}
        <Notice>{P.searchingNotice}</Notice>
        <Loading lines={1} />
      </>
    );
  }
  const planned = v.progress.planned;
  const done = Math.min(v.progress.done, planned);
  return (
    <>
      {strip}
      <div className={s.progress}>
        <ProgressBar
          label={P.progressLabel}
          max={planned}
          segments={[
            { tone: "done", value: done },
            { tone: "active", value: planned - done > 0 ? 1 : 0 },
            { tone: "waiting", value: Math.max(0, planned - done - 1) },
          ]}
          text={P.progress(done, planned)}
        />
        <p className={s.hint}>{P.leaveNote}</p>
      </div>
    </>
  );
}

function Groups({
  view,
  documents,
  onOpen,
}: {
  view: PrecedentNoteView;
  documents: boolean;
  onOpen: (c: PrecedentCitation, e: Entry) => void;
}) {
  return (
    <>
      {view.groups.map((g) => {
        const anchor = yearAnchor(g.year);
        return (
          <section key={anchor} id={anchor} className={s.year} aria-labelledby={`${anchor}-h`}>
            <h2 id={`${anchor}-h`}>{g.year ?? P.dateNotKnown}</h2>
            {g.outcomes.map((o) => (
              <section key={o.outcome ?? "none"} className={s.outcome} aria-label={`${g.year ?? P.dateNotKnown}: ${o.label}`}>
                <h3>
                  {o.label} <span className={s.readByRule}>{P.readByRule}</span>
                </h3>
                {o.entries.map((e) => (
                  <PrecedentEntry
                    key={e.seq}
                    entry={e}
                    citations={view.citations}
                    links={orderLinks(e, view.version, documents, 1)}
                    onOpen={onOpen}
                  />
                ))}
              </section>
            ))}
          </section>
        );
      })}
    </>
  );
}

/** Decision 9: the newer version's progress, read by `?version=` every 5 s; once it ends, the default is read again. */
function useNewer(id: string, view: PrecedentNoteView | undefined) {
  const queryClient = useQueryClient();
  const toast = useToast();
  const newer = view ? newerInProgress(view) : null;
  const key = newer ? String(newer.version) : null;
  // never the default's key: a disabled query under it would hand back the version on screen
  const q = useQuery({
    queryKey: [...noteKey(id, key ?? "none"), "newer"],
    queryFn: () => readNote(id, key),
    enabled: !!key,
    refetchInterval: (query) => (query.state.data && inProgress(query.state.data.version.state) ? NOTE_POLL_MS : false),
    refetchIntervalInBackground: false,
    retry: false,
    staleTime: 0,
  });
  const told = useRef<number | null>(null);
  const done = key && q.data && String(q.data.version.version) === key && ended(q.data.version.state) ? q.data.version.version : null;
  useEffect(() => {
    if (done === null || told.current === done) return;
    told.current = done;
    void queryClient.invalidateQueries({ queryKey: ["assistant", "precedent-note", id] });
    void queryClient.invalidateQueries({ queryKey: PRECEDENT_LIST_KEY });
    void queryClient.invalidateQueries({ queryKey: STATUS_KEY });
    toast(P.readyToast(done));
  }, [done, id, queryClient, toast]);
  if (!newer) return null;
  const v = q.data?.version.version === newer.version ? q.data.version : { state: newer.state, position: null, progress: { done: 0, planned: null } };
  return { version: newer.version, words: progressWords(v) };
}

/** Write Again (decision 16): the confirmation with the limits, read from the status when it opens. */
function WriteAgain({ open, onClose, id }: { open: boolean; onClose: () => void; id: string }) {
  const queryClient = useQueryClient();
  const status = useAssistantStatus(open);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const p = status.data?.precedent;
  const left = p?.mine?.left_today ?? 0;
  const blocked = !!p && (p.mine?.in_progress || left <= 0 || p.state === "off");
  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api<PrecedentRequest>(`/assistant/precedent-notes/${encodeURIComponent(id)}/versions`, { method: "POST" });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["assistant", "precedent-note", id] }),
        queryClient.invalidateQueries({ queryKey: PRECEDENT_LIST_KEY }),
        queryClient.invalidateQueries({ queryKey: STATUS_KEY }),
      ]);
      onClose();
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && ["precedent_in_progress", "precedent_off", "precedent_limit"].includes(err.code)) {
        void queryClient.invalidateQueries({ queryKey: STATUS_KEY });
      }
    } finally {
      setBusy(false);
    }
  }
  return (
    <ConfirmDialog
      open={open}
      title={P.writeAgainTitle}
      onClose={() => {
        setError(null);
        onClose();
      }}
      onConfirm={() => void confirm()}
      busy={busy}
      error={error}
      messages={PRECEDENT_REFUSALS}
      confirmLabel={P.writeAgain}
      cancelLabel={P.cancel}
      confirmDisabled={blocked || status.isPending}
    >
      <p>{P.writeAgainText}</p>
      {status.isPending ? <Loading lines={1} /> : null}
      <ErrorBanner error={status.error} onRetry={() => void status.refetch()} />
      {p ? (
        <ul className={s.limits}>
          {left > 0 ? <li>{P.leftToday(left)}</li> : null}
          {p.queue > 0 ? <li>{P.queueLine(p.queue)}</li> : null}
        </ul>
      ) : null}
      {p?.mine?.in_progress ? <Notice>{P.inProgressNotice}</Notice> : null}
      {p && left <= 0 ? <Notice tone="warning">{P.limitNotice}</Notice> : null}
    </ConfirmDialog>
  );
}

function NoteBody({ id, version }: { id: string; version: string | null }) {
  const me = useMe();
  const router = useRouter();
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: noteKey(id, version),
    queryFn: () => readNote(id, version),
    retry: false,
    staleTime: 0,
    refetchInterval: (q) => notePollInterval(q.state.data),
    refetchIntervalInBackground: false,
  });
  const view = query.data;
  const newer = useNewer(id, view);
  const [source, setSource] = useState<{ citation: PrecedentCitation; entry: Entry } | null>(null);
  const [sourceOpen, setSourceOpen] = useState(false);
  const [versionsOpen, setVersionsOpen] = useState(false);
  const [againOpen, setAgainOpen] = useState(false);
  const [copyOpen, setCopyOpen] = useState(false);

  // the version shown ending: the list and the status are read again (decision 9)
  const shownState = view?.version.state ?? null;
  const was = useRef<string | null>(null);
  useEffect(() => {
    if (was.current && inProgress(was.current) && shownState && ended(shownState)) {
      void queryClient.invalidateQueries({ queryKey: PRECEDENT_LIST_KEY });
      void queryClient.invalidateQueries({ queryKey: STATUS_KEY });
    }
    was.current = shownState;
  }, [shownState, queryClient]);

  const back = (
    <Link className={s.backLink} href={BACK_HREF}>
      {P.backToList}
    </Link>
  );
  const status = query.error instanceof ApiError ? query.error.status : null;
  if (query.isPending) return <Loading />;
  if (query.error || !view) {
    if (version !== null && (status === 404 || status === 422)) {
      return (
        <div className={s.note}>
          <PageHeader title={P.title} />
          <div className={s.older}>
            <Notice>{P.unknownVersion}</Notice>
            <Link href={`/assistant/precedent-notes/${encodeURIComponent(id)}`}>{P.backToLatest}</Link>
          </div>
        </div>
      );
    }
    if (status === 404 || status === 422) {
      return (
        <div className={s.note}>
          <PageHeader title={P.title} />
          <EmptyState>{P.notYours}</EmptyState>
          {back}
        </div>
      );
    }
    return (
      <div className={s.note}>
        <PageHeader title={P.title} />
        <ErrorBanner error={query.error} onRetry={() => void query.refetch()} retrySize="md" />
      </div>
    );
  }

  const v = view.version;
  const documents = can(me.data, "documents.view");
  const busyNote = anyInProgress(view);
  const copyShown = v.state === "written" && canAny(me.data, CASE_READERS);
  const againShown = ended(v.state) && !busyNote;
  const againPrimary = v.state === "failed";
  const latest = view.versions[0]?.version ?? v.version;
  const older = version !== null && v.version < latest;

  const actions = (
    <>
      {view.versions.length > 1 ? (
        <Button variant="secondary" onClick={() => setVersionsOpen(true)}>
          {P.versionsButton(view.versions.length)}
        </Button>
      ) : null}
      {againShown && !againPrimary ? (
        <Button variant="secondary" onClick={() => setAgainOpen(true)}>
          {P.writeAgain}
        </Button>
      ) : null}
    </>
  );
  const primary = copyShown ? (
    <Button onClick={() => setCopyOpen(true)}>{P.copyToNote}</Button>
  ) : againShown && againPrimary ? (
    <Button onClick={() => setAgainOpen(true)}>{P.writeAgain}</Button>
  ) : null;

  return (
    <div className={s.note} data-ui="precedent-note" data-state={v.state}>
      <PageHeader title={P.title} subtitle={view.note.issue} actions={actions} primary={primary} />
      {back}
      {older ? (
        <div className={s.older}>
          <Notice>{P.olderNotice(v.version, latest)}</Notice>
          <Link href={`/assistant/precedent-notes/${encodeURIComponent(id)}`}>{P.backToLatest}</Link>
        </div>
      ) : null}
      {newer ? <Notice>{P.newerNotice(newer.version, newer.words)}</Notice> : null}
      {inProgress(v.state) ? (
        <InProgress view={view} />
      ) : v.state === "failed" ? (
        <>
          <LabelStrip label={view.label} line={P.stripLine} />
          <Notice tone="warning">{failedWords(v.error_family)}</Notice>
        </>
      ) : (
        <>
          <PrecedentHead view={view} />
          {v.state === "no_match" ? (
            <EmptyState title={P.noMatchTitle}>{P.noMatchText}</EmptyState>
          ) : (
            <Groups
              view={view}
              documents={documents}
              onOpen={(citation, entry) => {
                setSource({ citation, entry });
                setSourceOpen(true);
              }}
            />
          )}
          <LeftOut items={view.left_out} open={v.state === "no_match"} />
        </>
      )}
      <p className={s.lockline}>{P.lockline}</p>
      <PrecedentSource open={sourceOpen} onClose={() => setSourceOpen(false)} noteId={id} version={v} source={source} />
      <NoteVersions
        open={versionsOpen}
        onClose={() => setVersionsOpen(false)}
        versions={view.versions}
        shown={v.version}
        onRead={(n) => router.push(`/assistant/precedent-notes/${encodeURIComponent(id)}?version=${n}`)}
      />
      <WriteAgain open={againOpen} onClose={() => setAgainOpen(false)} id={id} />
      {copyShown ? <CopyToCase open={copyOpen} onClose={() => setCopyOpen(false)} view={view} /> : null}
    </div>
  );
}

/** The page: the Assistant's rule first (decision 3), then the note. */
export function PrecedentNotePage({ id, version = null }: { id: string; version?: string | null }) {
  const me = useMe();
  if (me.isPending) return <Loading />;
  if (!showsAssistant(me.data)) {
    return (
      <div className="stack">
        <PageHeader title={P.title} />
        <EmptyState>{T.assistant.off}</EmptyState>
      </div>
    );
  }
  return <NoteBody key={`${id}:${version ?? ""}`} id={id} version={version} />;
}
