"use client";

/**
 * Pieces the general-request screens share (design general-requests, decisions 16, 22 and 25): the status badge in
 * words, the request's name cell, the documents chooser with the pre-check, and the refresh after a step.
 */
import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { Badge, Button, FileField } from "@/components/ui";
import { problemText } from "@/components/workflow/Upload";
import { REQUESTS_KEY } from "@/lib/api/hooks";
import type { GeneralRequestItem } from "@/lib/api/types";
import { serverLabel } from "@/lib/displayLabels";
import { formatBytes } from "@/lib/format";
import { T } from "@/lib/messages";
import { MAX_FILES_PER_STEP, REQUEST_UPLOAD, requestPath, statusTone } from "@/lib/requests";
import { acceptOf, checkFile } from "@/lib/workflow";

import s from "./requests.module.css";

/** The status in the server's words ("With Department Administrator", "Resolved: Done"), toned by meaning. */
export function RequestStatus({ item }: { item: Pick<GeneralRequestItem, "status" | "outcome" | "status_label"> }) {
  return <Badge tone={statusTone(item.status, item.outcome)}>{serverLabel(item.status_label)}</Badge>;
}

/** A request in a list: its subject as the link, the kind and number under it. */
export function RequestCell({ item }: { item: Pick<GeneralRequestItem, "ref_no" | "subject" | "kind_label"> }) {
  return (
    <span className={s.cell}>
      <Link href={requestPath(item.ref_no)} className={s.subject}>
        {item.subject}
      </Link>
      <span className={s.sub}>{serverLabel(item.kind_label)}</span>
      <span className={s.ref}>{item.ref_no}</span>
    </span>
  );
}

/** After a step or a new request: every request list, count and page, and the alerts and dashboard figures. */
export function useRequestRefresh() {
  const queryClient = useQueryClient();
  return async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: REQUESTS_KEY }),
      queryClient.invalidateQueries({ queryKey: ["alerts"] }),
      queryClient.invalidateQueries({ queryKey: ["dashboard"] }),
    ]);
  };
}

/** The first problem of the chosen documents (type, size, empty, more than 5), or null. */
export function documentsProblem(files: readonly File[]): string | null {
  if (files.length > MAX_FILES_PER_STEP) return T.requests.tooManyDocuments;
  for (const f of files) {
    const problem = checkFile(f, REQUEST_UPLOAD);
    if (problem) return `${f.name}: ${problemText(problem)}`;
  }
  return null;
}

/**
 * The documents of one step (decision 16): several at once, each listed with its size and a Remove button; the
 * pre-check's problem under the field. The server checks the content, the size and the scan again.
 */
export function DocumentsField({ files, onChange }: { files: File[]; onChange: (files: File[]) => void }) {
  const problem = documentsProblem(files);
  return (
    <div className="stack">
      <FileField
        label={T.requests.documentsField}
        hint={T.requests.documentsHint}
        multiple
        accept={acceptOf(REQUEST_UPLOAD)}
        error={problem ?? undefined}
        onFiles={(chosen) => onChange([...files, ...chosen])}
      />
      {files.length > 0 ? (
        <ul className={s.docList} aria-label={T.requests.chosenDocuments}>
          {files.map((f, i) => (
            <li key={`${f.name}-${i}`} className={s.docItem}>
              <span className={s.docName}>{f.name}</span>
              <span className="muted">{formatBytes(f.size)}</span>
              <Button variant="link" onClick={() => onChange(files.filter((_, j) => j !== i))}>
                {T.requests.removeDocument(f.name)}
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
