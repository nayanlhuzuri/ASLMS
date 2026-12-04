"use client";

/**
 * One general request (`/requests/[ref]`, design general-requests, decisions 8, 14 to 17, 25 and 27), shared by the
 * requester, the handlers and the alerted Head of Department: the summary, what was asked, the whole track as a vertical
 * timeline (each step with who, when in IST, the remark and its documents), the documents, and the actions the server
 * allows this reader (`actions`), each a dialog on the Action dialog template with the notice that the requester sees
 * every remark. The Head of Department's read-only view (decision 27) has no action and a line saying why they see it.
 * A handler holding `users.create` gets Open New User Form on a New User request (decision 14), which fills the existing
 * form; the handler still marks the request resolved. `[ref]` accepts the `-` form of the alert e-mails.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Fragment, useState, type ReactNode } from "react";

import { useDesignations } from "@/components/admin/Users";
import {
  Button,
  buttonClass,
  Card,
  CharCounter,
  ConfirmDialog,
  DataTable,
  EmptyState,
  ErrorBanner,
  Loading,
  Notice,
  OfficeName,
  PageHeader,
  RadioGroup,
  TextArea,
  useToast,
} from "@/components/ui";
import { api, ApiError } from "@/lib/api/client";
import { REQUESTS_KEY, useMe } from "@/lib/api/hooks";
import type { GeneralRequestAttachment, GeneralRequestDetail, GeneralRequestStep } from "@/lib/api/types";
import { can } from "@/lib/can";
import { labelFor, serverLabel } from "@/lib/displayLabels";
import { canViewInline } from "@/lib/documents";
import { formatBytes, formatDate, formatDateTime, formatNumber } from "@/lib/format";
import { REQUEST_ERRORS, T, UPLOAD_ERRORS } from "@/lib/messages";
import { casePath } from "@/lib/refs";
import {
  ACTION_RULES,
  ACTIONS,
  apiRequestPath,
  newUserFormHref,
  primaryAction,
  REMARK_MAX,
  REMARK_MIN,
  waitingWords,
  type RequestAction,
} from "@/lib/requests";
import { useAction } from "@/lib/useAction";

import { DocumentsField, documentsProblem, RequestStatus, useRequestRefresh } from "./common";
import s from "./requests.module.css";

export function requestKey(ref: string) {
  return [...REQUESTS_KEY, "one", ref] as const;
}

/** The address of a request's document through the request (decision 16; the download is audited). */
export function attachmentUrl(ref: string, doc: string, disposition: "inline" | "attachment"): string {
  return `/api/backend${apiRequestPath(ref, `attachments/${encodeURIComponent(doc.replaceAll("/", "-"))}/file`)}?disposition=${disposition}`;
}

/** Who took a step: the name, designation and office, or ASLMS for a system step. */
function Who({ actor }: { actor: GeneralRequestStep["actor"] }) {
  if (actor.system) return <span className={s.stepWho}>{T.requests.systemActor}</span>;
  return (
    <span className={s.stepWho}>
      {actor.name ?? "—"}
      {actor.designation ? `, ${actor.designation}` : ""}
      {actor.office_code ? (
        <>
          {" · "}
          <OfficeName code={actor.office_code} />
        </>
      ) : null}
    </span>
  );
}

function DocLinks({ refNo, docs }: { refNo: string; docs: GeneralRequestAttachment[] }) {
  return (
    <ul className={s.docList} aria-label={T.requests.stepDocuments}>
      {docs.map((d, i) => (
        <li key={d.ref_no ?? i} className={s.docItem}>
          <span className={s.docName}>{d.filename ?? d.ref_no ?? "—"}</span>
          <span className="muted">{formatBytes(d.size_bytes)}</span>
          {d.ref_no && canViewInline(d.mime) ? (
            <a href={attachmentUrl(refNo, d.ref_no, "inline")} target="_blank" rel="noreferrer">
              {T.requests.view}
            </a>
          ) : null}
          {d.ref_no ? <a href={attachmentUrl(refNo, d.ref_no, "attachment")}>{T.requests.download}</a> : null}
        </li>
      ))}
    </ul>
  );
}

/** The track (decision 25): every step in order, oldest first, on a vertical line. */
export function Track({ request }: { request: GeneralRequestDetail }) {
  return (
    <ol className={s.track} aria-label={T.requests.trackHeading}>
      {request.steps.map((step) => (
        <li key={step.seq} className={s.step} data-system={step.actor.system ? "" : undefined} data-step={step.kind}>
          <div className={s.stepHead}>
            <strong>{serverLabel(step.kind_label)}</strong>
            {step.outcome ? <span>{labelFor(T.requests.outcomeLabels, step.outcome)}</span> : null}
            <span className={s.stepWhen}>{formatDateTime(step.at)}</span>
          </div>
          <Who actor={step.actor} />
          {step.note ? <p className={s.note}>{step.note}</p> : null}
          {step.remark ? <p className={s.remark}>{step.remark}</p> : null}
          {step.attachments.length > 0 ? <DocLinks refNo={request.ref_no} docs={step.attachments} /> : null}
        </li>
      ))}
    </ol>
  );
}

const STALE = new Set(["request_changed", "bad_transition"]);

/** One action's dialog (decision 25), with the remark notice of decision 17 under the remark box. */
export function ActionDialog({
  request,
  action,
  onClose,
  onDone,
  onStale,
}: {
  request: GeneralRequestDetail;
  action: RequestAction | null;
  onClose: () => void;
  onDone: (out: GeneralRequestDetail, action: RequestAction) => void;
  /** The request moved on (409 `request_changed` or `bad_transition`): the page reads it again. */
  onStale: () => void;
}) {
  const [remark, setRemark] = useState("");
  const [outcome, setOutcome] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [tried, setTried] = useState(false);
  const run = useAction();
  const rule = action ? ACTION_RULES[action] : null;
  const text = remark.trim();
  const remarkBad = rule ? (rule.remarkRequired ? text.length < REMARK_MIN : text.length > 0 && text.length < REMARK_MIN) || text.length > REMARK_MAX : false;
  const outcomeBad = !!rule?.outcome && !outcome;
  const filesBad = rule?.multipart ? documentsProblem(files) !== null : false;

  function close() {
    setRemark("");
    setOutcome("");
    setFiles([]);
    setTried(false);
    run.reset();
    onClose();
  }

  async function confirm() {
    if (!action || !rule) return;
    setTried(true);
    if (remarkBad || outcomeBad || filesBad) return;
    const path = apiRequestPath(request.ref_no, rule.path);
    let body: FormData | Record<string, unknown>;
    if (rule.multipart) {
      const form = new FormData();
      form.append("expected_seq", String(request.expected_seq));
      if (text) form.append("remark", text);
      if (rule.outcome) form.append("outcome", outcome);
      for (const f of files) form.append("files", f);
      body = form;
    } else {
      body = { expected_seq: request.expected_seq, remark: text || null };
    }
    const out = await run.run(async () => {
      try {
        return await api<GeneralRequestDetail>(path, { method: "POST", body });
      } catch (err) {
        // the request moved on, or the step no longer fits: read the page again so the reader sees where it is
        if (err instanceof ApiError && STALE.has(err.code)) onStale();
        throw err;
      }
    });
    if (out.ok) {
      setRemark("");
      setOutcome("");
      setFiles([]);
      setTried(false);
      onDone(out.value, action);
    }
  }

  return (
    <ConfirmDialog
      open={!!action}
      title={action ? (labelFor(T.requests.actionLabels, action)) : ""}
      subtitle={request.ref_no}
      onClose={close}
      onConfirm={() => void confirm()}
      busy={run.busy}
      error={run.error}
      messages={{ ...UPLOAD_ERRORS, ...REQUEST_ERRORS }}
      confirmLabel={action ? (labelFor(T.requests.actionLabels, action)) : ""}
      danger={rule?.danger}
    >
      {action ? <p>{T.requests.actionHelp[action]}</p> : null}
      {rule?.outcome ? (
        <RadioGroup
          legend={T.requests.outcomeField}
          name="outcome"
          value={outcome}
          onChange={setOutcome}
          error={tried && outcomeBad ? T.requests.outcomeError : undefined}
          options={["done", "not_possible"].map((o) => ({ value: o, label: labelFor(T.requests.outcomeLabels, o) }))}
        />
      ) : null}
      <div className="stack">
        <TextArea
          label={rule?.remarkRequired ? T.requests.remarkField : T.requests.remarkOptionalField}
          hint={T.requests.remarkVisibleNotice}
          aria-required={rule?.remarkRequired || undefined}
          rows={4}
          value={remark}
          error={tried && remarkBad ? T.requests.remarkError : undefined}
          onChange={(e) => setRemark(e.target.value)}
        />
        <CharCounter value={remark} max={REMARK_MAX} min={rule?.remarkRequired ? REMARK_MIN : undefined} />
      </div>
      {rule?.multipart ? <DocumentsField files={files} onChange={setFiles} /> : null}
    </ConfirmDialog>
  );
}

export function RequestPage({ requestRef }: { requestRef: string }) {
  const me = useMe();
  const toast = useToast();
  const refresh = useRequestRefresh();
  const queryClient = useQueryClient();
  const designations = useDesignations();
  const [action, setAction] = useState<RequestAction | null>(null);
  const key = requestKey(requestRef);
  const query = useQuery({
    queryKey: key,
    queryFn: () => api<GeneralRequestDetail>(apiRequestPath(requestRef)),
  });

  if (query.isPending) return <Loading />;
  if (query.error || !query.data) {
    return (
      <div className="stack">
        <PageHeader title={T.requests.crumbOne} />
        <ErrorBanner error={query.error} messages={REQUEST_ERRORS} onRetry={() => query.refetch()} />
      </div>
    );
  }
  const r = query.data;
  const allowed = ACTIONS.filter((a) => r.actions.includes(a));
  const primary = primaryAction(allowed);
  const others = allowed.filter((a) => a !== primary);
  const details = (r.details ?? null) as Record<string, unknown> | null;
  const designationName =
    typeof details?.designation_id === "string" ? designations.data?.find((d) => d.id === details.designation_id)?.name : undefined;
  const offerNewUser = r.kind === "new_user" && r.actions.includes("resolve") && can(me.data, "users.create");
  const reopenUntil = r.reopen_until ? formatDate(r.reopen_until) : null;

  function done(out: GeneralRequestDetail, act: RequestAction) {
    queryClient.setQueryData(key, out);
    setAction(null);
    toast(labelFor(T.requests.doneToast, act));
    void refresh();
  }

  const facts: [string, ReactNode][] = [
    [T.requests.kindLabel, serverLabel(r.kind_label)],
    [T.requests.statusLabel, <RequestStatus key="status" item={r} />],
    [T.requests.departmentLabel, r.department ? (r.department.name || r.department.code) : T.requests.noDepartment],
    [
      T.requests.raisedByLabel,
      <span key="by">
        {r.requester.name ?? "—"}
        {r.requester.designation ? `, ${r.requester.designation}` : ""}
        {r.requester.office_code ? (
          <>
            {" · "}
            <OfficeName code={r.requester.office_code} />
          </>
        ) : null}
      </span>,
    ],
    [T.requests.raisedLabel, formatDateTime(r.created_at)],
  ];
  if (r.status === "open") facts.push([T.requests.waitingLabel, waitingWords(r.waiting_days) ?? "—"]);
  if (reopenUntil) facts.push([T.requests.reopenUntilLabel, reopenUntil]);
  if (r.send_back_count > 0) facts.push([T.requests.sentBackLabel, T.requests.sentBackTimes(r.send_back_count)]);
  if (r.reopen_count > 0) facts.push([T.requests.reopenedLabel, formatNumber(r.reopen_count)]);
  if (r.case) {
    facts.push([
      T.requests.caseLabel,
      r.case.hidden || !r.case.ref_no ? (
        <span key="case">{T.requests.caseHidden}</span>
      ) : (
        <span key="case">
          <Link href={casePath(r.case.ref_no)} className="mono">
            {r.case.case_no_text || r.case.ref_no}
          </Link>
          {r.case.title ? <span className="muted"> · {r.case.title}</span> : null}
        </span>
      ),
    ]);
  }

  const personRows: [string, string][] = details
    ? (
        [
          [T.requests.fullNameField, details.full_name],
          [T.requests.emailField, details.email],
          [T.requests.mobileField, details.mobile],
          [T.requests.personOfficeField, details.office],
          [T.requests.designationField, designationName ?? (details.designation_id ? "—" : undefined)],
        ] as [string, unknown][]
      ).filter((row): row is [string, string] => typeof row[1] === "string" && row[1].length > 0)
    : [];

  return (
    <div className="stack">
      <PageHeader
        title={r.subject}
        subtitle={<span className={s.ref}>{r.ref_no}</span>}
        primary={primary ? <Button onClick={() => setAction(primary)}>{T.requests.actionLabels[primary]}</Button> : null}
      />
      {r.head_view ? (
        <Notice tone="warning">
          <strong>{T.requests.headViewNotice}</strong> {T.requests.headViewHelp}
        </Notice>
      ) : null}
      {r.status === "resolved" && reopenUntil && allowed.includes("close") ? <Notice>{T.requests.resolvedNote(reopenUntil)}</Notice> : null}
      {others.length > 0 || offerNewUser ? (
        <section className="card stack" aria-label={T.requests.actionsHeading}>
          <div className={s.actions}>
            {others.map((a) => (
              <Button key={a} variant={ACTION_RULES[a].danger ? "danger" : "secondary"} onClick={() => setAction(a)}>
                {T.requests.actionLabels[a]}
              </Button>
            ))}
            {offerNewUser ? (
              <Link href={newUserFormHref(r.ref_no, details, designationName)} className={buttonClass("secondary")} title={T.requests.openNewUserHelp}>
                {T.requests.openNewUserForm}
              </Link>
            ) : null}
          </div>
        </section>
      ) : null}
      <Card title={T.requests.summaryHeading}>
        <dl className="facts">
          {facts.map(([label, value]) => (
            <Fragment key={label}>
              <dt>{label}</dt>
              <dd>{value}</dd>
            </Fragment>
          ))}
        </dl>
      </Card>
      <Card title={T.requests.descriptionHeading}>
        <div className="stack">
          <p className={s.description}>{r.description}</p>
          {personRows.length > 0 ? (
            <>
              <h4>{T.requests.detailsHeading}</h4>
              <dl className="facts">
                {personRows.map(([label, value]) => (
                  <Fragment key={label}>
                    <dt>{label}</dt>
                    <dd>{label === T.requests.personOfficeField ? <OfficeName code={value} /> : value}</dd>
                  </Fragment>
                ))}
              </dl>
            </>
          ) : null}
        </div>
      </Card>
      <Card title={T.requests.trackHeading}>
        <div className="stack">
          <p className="muted">{T.requests.trackNote}</p>
          <Track request={r} />
        </div>
      </Card>
      <Card title={T.requests.documentsHeading}>
        <DataTable
          caption={T.requests.documentsHeading}
          rows={r.attachments}
          rowKey={(d) => d.ref_no ?? `${d.filename}-${d.at}`}
          empty={<EmptyState compact>{T.requests.noDocumentsText}</EmptyState>}
          columns={[
            { key: "doc", header: T.requests.documentCol, primary: true, cell: (d) => <span className={s.docName}>{d.filename ?? d.ref_no ?? "—"}</span> },
            {
              key: "step",
              header: T.requests.stepCol,
              cell: (d) => {
                const step = r.steps.find((st) => st.seq === d.step_seq);
                return step ? serverLabel(step.kind_label) : null;
              },
            },
            { key: "by", header: T.requests.byCol, cell: (d) => d.uploaded_by ?? null },
            { key: "size", header: T.requests.sizeCol, align: "right", cell: (d) => formatBytes(d.size_bytes) },
            {
              key: "open",
              header: <span className="visually-hidden">{T.requests.download}</span>,
              label: T.requests.download,
              actions: true,
              cell: (d) =>
                d.ref_no ? (
                  <div className="actions">
                    {canViewInline(d.mime) ? (
                      <a href={attachmentUrl(r.ref_no, d.ref_no, "inline")} target="_blank" rel="noreferrer">
                        {T.requests.view}
                      </a>
                    ) : null}
                    <a href={attachmentUrl(r.ref_no, d.ref_no, "attachment")}>{T.requests.download}</a>
                  </div>
                ) : null,
            },
          ]}
        />
      </Card>
      <ActionDialog
        request={r}
        action={action}
        onClose={() => setAction(null)}
        onDone={done}
        onStale={() => void queryClient.invalidateQueries({ queryKey: key })}
      />
    </div>
  );
}
