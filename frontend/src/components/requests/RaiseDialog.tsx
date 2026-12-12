"use client";

/**
 * Raise a Request (design general-requests, decisions 3, 4, 5, 13 to 16 and 25): a dialog on the Action dialog template
 * with the kind, the office when the requester works in several, the subject and description, the kind's own fields
 * (New User's person, Correct Case Data's linked case), documents, and a line saying where the request will go, read
 * from `GET /requests/routing` for the chosen office. The server checks every field again and routes the request.
 */
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useDesignations } from "@/components/admin/Users";
import { CharCounter, ConfirmDialog, OfficePicker, SelectField, TextArea, TextField } from "@/components/ui";
import { api } from "@/lib/api/client";
import { REQUESTS_KEY, useMe, useOfficeNames } from "@/lib/api/hooks";
import type { GeneralRequestDetail, GeneralRequestKinds, GeneralRequestRouting, Me, OfficeChoice, OfficeNameMap } from "@/lib/api/types";
import { serverLabel } from "@/lib/displayLabels";
import { setFlash } from "@/lib/flash";
import { REQUEST_ERRORS, T, UPLOAD_ERRORS } from "@/lib/messages";
import {
  cleanDetails,
  DESCRIPTION_MAX,
  DESCRIPTION_MIN,
  requestPath,
  routingLine,
  SUBJECT_MAX,
  SUBJECT_MIN,
} from "@/lib/requests";
import { useAction } from "@/lib/useAction";

import { DocumentsField, documentsProblem, useRequestRefresh } from "./common";
import s from "./requests.module.css";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

/** The login's active memberships, the offices a request may be raised from (decision 4). */
export function raisingOffices(me: Me | undefined) {
  return (me?.memberships ?? []).filter((m) => m.is_active !== false);
}

/** The active offices of `/reference/offices` as Office Picker choices (the New User kind's office). */
export function officeOptions(map: OfficeNameMap | undefined): OfficeChoice[] {
  if (!map) return [];
  const out: OfficeChoice[] = [];
  for (const o of map.values()) {
    if (!o.is_active) continue;
    const parent = o.tier === "directorate" ? o.department_code : null;
    out.push({
      code: o.code,
      name: o.name,
      kind: o.kind,
      tier: o.tier,
      depth: o.tier === "state" ? 0 : o.tier === "department" ? 1 : 2,
      parent_code: parent,
      ancestors: parent ? [map.get(parent)?.name ?? parent] : [],
      is_active: true,
    });
  }
  return out;
}

/**
 * `initial` fills the kind, subject and description (design manual-case-entry, decision 17: "Missing Case Type? Ask
 * for It" on Enter a Case opens the kind Add a Case Type with the forum named); `stay` keeps the reader on their page
 * after sending and tells `onRaised` the request's number instead of opening the request.
 */
export function RaiseDialog({
  open,
  onClose,
  initial,
  stay = false,
  onRaised,
}: {
  open: boolean;
  onClose: () => void;
  initial?: { kind?: string; subject?: string; description?: string };
  stay?: boolean;
  onRaised?: (ref: string) => void;
}) {
  const router = useRouter();
  const me = useMe();
  const refresh = useRequestRefresh();
  const offices = raisingOffices(me.data);
  const several = offices.length > 1;
  const [kind, setKind] = useState(initial?.kind ?? "");
  const [membership, setMembership] = useState("");
  const [subject, setSubject] = useState(initial?.subject ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [person, setPerson] = useState({ full_name: "", email: "", mobile: "", office: "", designation_id: "" });
  const [caseRef, setCaseRef] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [tried, setTried] = useState(false);
  const save = useAction();

  const kinds = useQuery({
    queryKey: [...REQUESTS_KEY, "kinds"],
    queryFn: () => api<GeneralRequestKinds>("/requests/kinds"),
    staleTime: 10 * 60_000,
    enabled: open,
  });
  const chosen = kinds.data?.items.find((k) => k.code === kind);
  const newUser = kind === "new_user";
  const routeReady = open && !!me.data && (!several || !!membership);
  const routing = useQuery({
    queryKey: [...REQUESTS_KEY, "routing", membership || null],
    queryFn: () => api<GeneralRequestRouting>("/requests/routing", { query: { membership_id: membership || undefined } }),
    enabled: routeReady,
  });
  const names = useOfficeNames();
  const designations = useDesignations();
  const choices = officeOptions(names.data);

  const subjectBad = subject.trim().length < SUBJECT_MIN || subject.trim().length > SUBJECT_MAX;
  const descriptionBad = description.trim().length < DESCRIPTION_MIN || description.trim().length > DESCRIPTION_MAX;
  const emailBad = newUser && !!person.email.trim() && !EMAIL_RE.test(person.email.trim());
  const filesBad = documentsProblem(files) !== null;
  const ready = !!kind && (!several || !!membership) && !subjectBad && !descriptionBad && !emailBad && !filesBad;

  function reset() {
    setKind(initial?.kind ?? "");
    setMembership("");
    setSubject(initial?.subject ?? "");
    setDescription(initial?.description ?? "");
    setPerson({ full_name: "", email: "", mobile: "", office: "", designation_id: "" });
    setCaseRef("");
    setFiles([]);
    setTried(false);
    save.reset();
  }

  function close() {
    reset();
    onClose();
  }

  async function send() {
    setTried(true);
    if (!ready) return;
    const request: Record<string, unknown> = { kind, subject: subject.trim(), description: description.trim() };
    if (several) request.membership_id = membership;
    if (newUser) {
      const details = cleanDetails(person);
      if (details) request.details = details;
    }
    if (chosen?.links_case && caseRef.trim()) request.case_ref = caseRef.trim();
    const form = new FormData();
    form.append("request", JSON.stringify(request));
    for (const f of files) form.append("files", f);
    const out = await save.run(() => api<GeneralRequestDetail>("/requests", { method: "POST", body: form }));
    if (out.ok) {
      await refresh();
      reset();
      onClose();
      if (stay) {
        onRaised?.(out.value.ref_no);
        return;
      }
      setFlash(T.requests.raisedToast(out.value.ref_no));
      router.push(requestPath(out.value.ref_no));
    }
  }

  const line = routingLine(routing.data);

  return (
    <ConfirmDialog
      open={open}
      title={T.requests.raiseTitle}
      onClose={close}
      onConfirm={() => void send()}
      busy={save.busy}
      error={save.error}
      messages={{ ...UPLOAD_ERRORS, ...REQUEST_ERRORS }}
      confirmLabel={T.requests.sendButton}
      confirmDisabled={save.busy}
      wide
    >
      <SelectField
        label={T.requests.kindField}
        aria-required
        value={kind}
        placeholder=""
        options={(kinds.data?.items ?? []).map((k) => ({ value: k.code, label: serverLabel(k.label) }))}
        hint={chosen?.description ?? undefined}
        error={tried && !kind ? T.requests.kindError : undefined}
        onChange={(e) => setKind(e.target.value)}
      />
      {several ? (
        <SelectField
          label={T.requests.officeField}
          hint={T.requests.officeHint}
          aria-required
          value={membership}
          placeholder=""
          options={offices.map((m) => ({
            value: m.id,
            label: m.designation ? `${m.office.name} · ${m.designation}` : m.office.name,
          }))}
          onChange={(e) => setMembership(e.target.value)}
        />
      ) : null}
      <div className="stack">
        <TextField
          label={T.requests.subjectField}
          aria-required
          maxLength={SUBJECT_MAX}
          value={subject}
          error={tried && subjectBad ? T.requests.subjectError : undefined}
          onChange={(e) => setSubject(e.target.value)}
        />
        <CharCounter value={subject} max={SUBJECT_MAX} min={SUBJECT_MIN} />
      </div>
      <div className="stack">
        <TextArea
          label={T.requests.descriptionField}
          hint={T.requests.descriptionHint}
          aria-required
          rows={5}
          value={description}
          error={tried && descriptionBad ? T.requests.descriptionError : undefined}
          onChange={(e) => setDescription(e.target.value)}
        />
        <CharCounter value={description} max={DESCRIPTION_MAX} min={DESCRIPTION_MIN} />
      </div>
      {newUser ? (
        <fieldset className={s.fieldset}>
          <legend className={s.legend}>{T.requests.newUserSection}</legend>
          <p className="muted">{T.requests.newUserHint}</p>
          <div className={s.grid}>
            <TextField
              label={T.requests.fullNameField}
              maxLength={200}
              value={person.full_name}
              onChange={(e) => setPerson({ ...person, full_name: e.target.value })}
            />
            <TextField
              label={T.requests.emailField}
              type="email"
              maxLength={254}
              value={person.email}
              error={emailBad ? T.requests.emailError : undefined}
              onChange={(e) => setPerson({ ...person, email: e.target.value })}
            />
            <TextField
              label={T.requests.mobileField}
              type="tel"
              maxLength={20}
              value={person.mobile}
              onChange={(e) => setPerson({ ...person, mobile: e.target.value })}
            />
            <SelectField
              label={T.requests.designationField}
              value={person.designation_id}
              placeholder=""
              options={(designations.data ?? []).map((d) => ({ value: d.id, label: d.name }))}
              onChange={(e) => setPerson({ ...person, designation_id: e.target.value })}
            />
          </div>
          {choices.length > 0 ? (
            <OfficePicker
              label={T.requests.personOfficeField}
              options={choices}
              value={person.office || null}
              onChange={(code) => setPerson({ ...person, office: code ?? "" })}
            />
          ) : (
            <TextField
              label={T.requests.personOfficeCodeField}
              maxLength={40}
              value={person.office}
              onChange={(e) => setPerson({ ...person, office: e.target.value.toUpperCase() })}
            />
          )}
        </fieldset>
      ) : null}
      {chosen?.links_case ? (
        <TextField label={T.requests.caseField} hint={T.requests.caseHint} value={caseRef} onChange={(e) => setCaseRef(e.target.value)} />
      ) : null}
      <DocumentsField files={files} onChange={setFiles} />
      <section className="stack" aria-label={T.requests.routeHeading}>
        <h3>{T.requests.routeHeading}</h3>
        <p className={s.route} aria-live="polite">
          {!routeReady ? T.requests.chooseOfficeFirst : routing.isPending ? T.requests.routeLoadingNote : (line ?? "—")}
        </p>
      </section>
    </ConfirmDialog>
  );
}
